# -*- coding: utf-8 -*-
"""
Tests of loader.py's build step on the PC, with QNX's allocation and mapping replaced by
fakes that hand out chosen physical addresses:

    python3 -m unittest tools/loader/test_loader.py
"""

import json
import os
import struct
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import loader  # noqa: E402
import plan  # noqa: E402
from test_plan import parse_atags  # noqa: E402


class FakeBuffer(object):
    addresses = []          # physical addresses to hand out, in order
    made = []

    def __init__(self, length, align=0x1000):
        self.length = plan.align_up(length, 0x1000)
        self.pa = plan.align_up(FakeBuffer.addresses.pop(0), align)
        self.va = 0x20000000 + len(FakeBuffer.made) * 0x01000000
        self.data = bytearray(self.length)
        FakeBuffer.made.append(self)

    def range(self):
        return (self.pa, self.pa + self.length)

    def write(self, off, data):
        if off + len(data) > self.length:
            raise loader.LoaderError("write past the buffer")
        self.data[off:off + len(data)] = data


class FakeLibc(object):
    def mmap_device_memory(self, *args):
        return 0x40001000


class Build(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.code = struct.pack("<16I", *range(16)) * 8
        self.files = {}
        for name, data in (("takeover.bin", self.code), ("zImage", b"Z" * 70001), ("initrd", b"I" * 50000)):
            path = os.path.join(self.tmp, name)
            with open(path, "wb") as f:
                f.write(data)
            self.files[name] = path
        self.files["takeover.json"] = os.path.join(self.tmp, "takeover.json")
        with open(self.files["takeover.json"], "w") as f:
            json.dump({"cpu0_entry": 64, "cpu1_entry": 256, "code_size": len(self.code)}, f)
        self.saved = (loader.Buffer, loader.alias, loader.peek, loader.libc)
        loader.Buffer = FakeBuffer
        loader.alias = lambda pa, length: 0x71300000 | (pa & 0xFFFFF)
        loader.peek = lambda va, n: self.code
        loader.libc = FakeLibc()
        FakeBuffer.made = []

    def tearDown(self):
        loader.Buffer, loader.alias, loader.peek, loader.libc = self.saved

    def args(self, initrd=True):
        class A(object):
            pass
        a = A()
        a.code, a.info, a.zimage = self.files["takeover.bin"], self.files["takeover.json"], self.files["zImage"]
        a.image = None
        a.initrd = self.files["initrd"] if initrd else None
        a.cmdline, a.no_crumb, a.reset_at, a.no_test_picture = plan.DEFAULT_CMDLINE, False, 0, False
        return a

    def test_build(self):
        # first try for the work area lands on the kernel's place: must be rejected
        FakeBuffer.addresses = [0x80400000, 0x84501000, 0x85000000, 0x86000000]
        wa, code_va, info = loader.build(self.args())
        self.assertEqual(wa.pa, 0x84504000)                 # 16 KiB aligned
        self.assertEqual(code_va, (0x71300000 | (wa.pa & 0xFFFFF)) + plan.WA_CODE)
        w = lambda off: struct.unpack_from("<I", wa.data, plan.WA_PARAM + off)[0]
        self.assertEqual(w(plan.P["PARAM_PA"]), wa.pa + plan.WA_PARAM)
        self.assertEqual(w(plan.P["TABLE_PA"]), wa.pa)
        self.assertEqual(w(plan.P["CODE_PA"]), wa.pa + plan.WA_CODE)
        self.assertEqual(w(plan.P["CODE_VA"]), code_va)
        self.assertEqual(w(plan.P["GICD_VA"]), 0x40001000)
        self.assertEqual(w(plan.P["GO"]), 0)
        self.assertEqual(w(plan.P["FB"]), plan.FB_PA)
        self.assertEqual(w(plan.P["NRANGE"]), 3)
        zbuf, ibuf = FakeBuffer.made[2], FakeBuffer.made[3]
        ranges = [(w(plan.P["RANGE"] + 8 * i), w(plan.P["RANGE"] + 8 * i + 4)) for i in range(3)]
        self.assertEqual(ranges, [(wa.pa, wa.length), (zbuf.pa, zbuf.length), (ibuf.pa, ibuf.length)])
        copies = [tuple(w(plan.P["COPY"] + 16 * i + 4 * j) for j in range(4)) for i in range(3)]
        self.assertEqual([(c[0], c[1]) for c in copies],
                         [(wa.pa + plan.WA_ATAGS, plan.ATAGS_PA), (zbuf.pa, plan.ZIMAGE_PA),
                          (ibuf.pa, plan.INITRD_PA)])
        self.assertEqual(copies[1][2], plan.align_up(70001, 4))
        self.assertEqual(copies[1][3], plan.sum32(bytes(zbuf.data[:copies[1][2]])))
        self.assertEqual(copies[2][3], plan.sum32(bytes(ibuf.data[:copies[2][2]])))
        # ATAGS: Linux RAM leaves the work area out, initrd size right
        tags = parse_atags(bytes(wa.data[plan.WA_ATAGS:plan.WA_ATAGS + copies[0][2]]))
        for t, d in tags:
            if t == plan.ATAG_MEM:
                size, start = struct.unpack("<2I", d)
                self.assertFalse(plan.overlaps((start, start + size), wa.range()))
            if t == plan.ATAG_INITRD2:
                self.assertEqual(struct.unpack("<2I", d), (plan.INITRD_PA, plan.align_up(50000, 4)))
        self.assertEqual(copies[0][3], plan.sum32(bytes(wa.data[plan.WA_ATAGS:plan.WA_ATAGS + copies[0][2]])))
        # page table: the code's MiB at code_va goes to the code's physical MiB
        entry = struct.unpack_from("<I", wa.data, plan.WA_TABLE + 4 * (code_va >> 20))[0]
        self.assertEqual(entry & 0xFFF00000, (wa.pa + plan.WA_CODE) & 0xFFF00000)
        # the apps watchdog is kicked before the jump
        self.assertEqual((w(plan.P["NWRITE"]), w(plan.P["WRITE"]), w(plan.P["WRITE"] + 4)),
                         (1, plan.WDT0_RST_PA, 1))
        self.assertEqual(bytes(wa.data[plan.WA_CODE:plan.WA_CODE + len(self.code)]), self.code)

    def test_image(self):
        FakeBuffer.addresses = [0x84500000, 0x85000000, 0x86000000]
        a = self.args()
        a.image, a.zimage = self.files["zImage"], None     # any file stands for the Image
        wa, code_va, info = loader.build(a)
        w = lambda off: struct.unpack_from("<I", wa.data, plan.WA_PARAM + off)[0]
        self.assertEqual(w(plan.P["ENTRY"]), plan.KERNEL_RANGE[0])
        self.assertEqual(w(plan.P["COPY"] + 16 + 4), plan.KERNEL_RANGE[0])    # second copy's destination

    def test_no_initrd(self):
        FakeBuffer.addresses = [0x84500000, 0x85000000]
        wa, code_va, info = loader.build(self.args(initrd=False))
        n = struct.unpack_from("<I", wa.data, plan.WA_PARAM + plan.P["NCOPY"])[0]
        self.assertEqual(n, 2)

    def test_staging_on_destination_rejected(self):
        # zImage buffer would sit where the initramfs goes: rejected, next one taken
        FakeBuffer.addresses = [0x84500000, 0x83001000, 0x85000000, 0x86000000]
        loader.build(self.args())
        self.assertEqual(FakeBuffer.made[2].pa, 0x85000000)


if __name__ == "__main__":
    unittest.main()
