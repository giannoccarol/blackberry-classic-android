# -*- coding: utf-8 -*-
"""
Tests of plan.py, and of takeover.S against it. On the PC:

    python3 -m unittest tools/loader/test_plan.py
    TAKEOVER_OUT=<build dir> python3 -m unittest tools/loader/test_plan.py   (also checks the build)
"""

import json
import os
import re
import struct
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import plan  # noqa: E402

# carve-outs that must never be given to Linux (docs/hardware/ram-map.md), plus the
# unknown block and the boot loader's shared memory
KEEP_OUT = (
    (0x80000000, 0x80200000, "smem"),
    (0x86433000, 0x88400000, "unknown block"),
    (0x88400000, 0x8EC00000, "modem, modem firmware, audio DSP"),
    (0x8F700000, 0x8F800000, "TrustZone"),
    (0x8FB00000, 0x8FE00000, "modem file system cache"),
    (0xBF1F6000, 0xC0000000, "reset info, preserved memory, log buffers"),
)


def read(path, mode="r"):
    with open(path, mode) as f:
        return f.read()


def parse_atags(blob):
    tags, off = [], 0
    while True:
        size, tag = struct.unpack_from("<2I", blob, off)
        tags.append((tag, blob[off + 8:off + 4 * size]))
        if size == 0:
            return tags
        off += 4 * size


class Offsets(unittest.TestCase):
    def test_param_offsets_match_assembly(self):
        src = read(os.path.join(HERE, "takeover.S"))
        equ = dict((m.group(1), int(m.group(2), 0))
                   for m in re.finditer(r"\.equ\s+P_(\w+),\s*(0x[0-9a-fA-F]+)", src))
        self.assertEqual(equ, plan.P)
        magic = int(re.search(r"\.equ\s+MAGIC,\s*(0x[0-9a-fA-F]+)", src).group(1), 0)
        self.assertEqual(magic, plan.MAGIC)
        self.assertLessEqual(plan.P["END"], plan.PARAM_SIZE)
        self.assertLessEqual(plan.WA_PARAM + plan.PARAM_SIZE, plan.WA_ATAGS)


class Banks(unittest.TestCase):
    def check(self, bs):
        self.assertLessEqual(len(bs), plan.MAX_BANKS)
        for start, size in bs:
            self.assertEqual(start & 0xFFF, 0)
            self.assertEqual(size & 0xFFF, 0)
            self.assertGreaterEqual(start, plan.PHYS_OFFSET)
            self.assertLessEqual(start + size, 1 << 32)
            for k0, k1, name in KEEP_OUT:
                self.assertFalse(plan.overlaps((start, start + size), (k0, k1)),
                                 "bank %#x+%#x overlaps %s" % (start, size, name))

    def test_no_hole(self):
        bs = plan.banks([])
        self.check(bs)
        self.assertEqual(len(bs), 5)

    def test_hole_splits_bank(self):
        wa = (0x84123000, 0x84133000)
        bs = plan.banks([wa])
        self.check(bs)
        self.assertEqual(len(bs), 6)
        for start, size in bs:
            self.assertFalse(plan.overlaps((start, start + size), wa))

    def test_hole_unaligned(self):
        bs = plan.banks([(0x90000010, 0x90001010)])
        self.check(bs)
        for start, size in bs:
            self.assertFalse(plan.overlaps((start, start + size), (0x90000000, 0x90002000)))

    def test_hole_outside_ram_given(self):
        self.assertEqual(plan.banks([(0x88500000, 0x88510000)]), plan.banks([]))


class Atags(unittest.TestCase):
    def test_layout(self):
        bs = plan.banks([(0x84000000, 0x84010000)])
        blob = plan.atags(bs, 0x123456, "console=tty0 x")
        tags = parse_atags(blob)
        self.assertEqual(tags[0][0], plan.ATAG_CORE)
        self.assertEqual(tags[-1], (0, b""))
        mems = [struct.unpack("<2I", d) for t, d in tags if t == plan.ATAG_MEM]
        self.assertEqual([(start, size) for size, start in mems], bs)
        initrd = [struct.unpack("<2I", d) for t, d in tags if t == plan.ATAG_INITRD2]
        self.assertEqual(initrd, [(plan.INITRD_PA, 0x123456)])
        cmd = [d for t, d in tags if t == plan.ATAG_CMDLINE][0]
        self.assertEqual(cmd.rstrip(b"\0"), b"console=tty0 x")
        self.assertEqual(len(blob) % 4, 0)

    def test_default_cmdline_fits(self):
        blob = plan.atags(plan.banks([]), 1 << 20, plan.DEFAULT_CMDLINE)
        self.assertLessEqual(len(blob), plan.WA_ATAGS_MAX)


class Table(unittest.TestCase):
    def entry(self, table, va):
        return struct.unpack_from("<I", table, 4 * (va >> 20))[0]

    def test_sections(self):
        code_pa, code_va = 0x845a5000, 0x713a5000
        t = plan.first_level_table(code_va, code_pa, 0x2000)
        self.assertEqual(len(t), 16384)
        ram = self.entry(t, 0x8f000000)
        self.assertEqual(ram & 0xFFF00000, 0x8f000000)
        self.assertEqual(ram & 3, 2)                    # section
        self.assertEqual((ram >> 12) & 7, 1)            # TEX 001
        self.assertEqual((ram >> 2) & 3, 0)             # C = B = 0: non-cacheable
        self.assertEqual((ram >> 16) & 1, 1)            # shareable
        self.assertEqual((ram >> 10) & 3, 3)            # read/write
        self.assertEqual((ram >> 4) & 1, 0)             # executable
        gic = self.entry(t, plan.GICD_PA)
        self.assertEqual(gic & 0xFFF00000, plan.GICD_PA)
        self.assertEqual((gic >> 12) & 7, 0)
        self.assertEqual((gic >> 2) & 3, 1)             # Device
        self.assertEqual((gic >> 4) & 1, 1)             # never executed
        alias = self.entry(t, code_va)
        self.assertEqual(alias & 0xFFF00000, code_pa & 0xFFF00000)
        self.assertEqual(alias & 0xFFFFF, plan.NORMAL_NC)

    def test_alias_across_mib(self):
        t = plan.first_level_table(0x713ff000, 0x845ff000, 0x3000)
        self.assertEqual(self.entry(t, 0x71400000) & 0xFFF00000, 0x84600000)

    def test_bad_alias(self):
        self.assertRaises(plan.PlanError, plan.first_level_table, 0x71300000, 0x84501000, 0x1000)
        self.assertRaises(plan.PlanError, plan.first_level_table, 0x02000000, 0x84000000, 0x1000)


class Layout(unittest.TestCase):
    copies = [("atags", plan.ATAGS_PA, 0x200), ("zimage", plan.ZIMAGE_PA, 0x4b0000),
              ("initrd", plan.INITRD_PA, 0x300000)]

    def test_good(self):
        plan.check_layout((0x84500000, 0x84506000),
                          {"zimage": (0x85000000, 0x854b0000), "initrd": (0x86000000, 0x86300000)},
                          self.copies)

    def test_work_area_on_kernel(self):
        self.assertRaises(plan.PlanError, plan.check_layout, (0x80400000, 0x80406000), {}, self.copies)

    def test_work_area_on_destination(self):
        self.assertRaises(plan.PlanError, plan.check_layout, (0x82100000, 0x82106000), {}, self.copies)

    def test_staging_on_destination(self):
        self.assertRaises(plan.PlanError, plan.check_layout, (0x84500000, 0x84506000),
                          {"initrd": (0x82400000, 0x82700000)}, self.copies)

    def test_initrd_too_big(self):
        big = [("initrd", plan.INITRD_PA, 0x4000000)]
        self.assertRaises(plan.PlanError, plan.check_layout, (0x90000000, 0x90006000), {}, big)


class Param(unittest.TestCase):
    def test_fields(self):
        data = plan.pad4(b"hello world")
        b = plan.param_block(0x84500000, 0x71300000, 0x40001000, [(0x84500000, 0x6000)],
                             [(0x85000000, plan.ZIMAGE_PA, data)], [(0x12500140, 0)])
        u = lambda name, i=0: struct.unpack_from("<I", b, plan.P[name] + 4 * i)[0]
        self.assertEqual(u("MAGIC"), plan.MAGIC)
        self.assertEqual(u("GO"), 0)
        self.assertEqual(u("PARAM_PA"), 0x84500000 + plan.WA_PARAM)
        self.assertEqual(u("TABLE_PA"), 0x84500000)
        self.assertEqual(u("CODE_PA"), 0x84500000 + plan.WA_CODE)
        self.assertEqual(u("ENTRY"), plan.ZIMAGE_PA)
        self.assertEqual(u("MACH"), 3396)
        self.assertEqual(u("CLOCK_IRQ"), 18)
        self.assertEqual(u("IRQ1"), 47)
        self.assertEqual(u("NCOPY"), 1)
        self.assertEqual([u("COPY", i) for i in range(4)],
                         [0x85000000, plan.ZIMAGE_PA, len(data), plan.sum32(data)])
        self.assertEqual([u("NWRITE"), u("WRITE"), u("WRITE", 1)], [1, 0x12500140, 0])

    def test_test_picture(self):
        b = plan.param_block(0x84500000, 0x71300000, 0x40001000, [], [], [], fb=plan.FB_PA)
        self.assertEqual(struct.unpack_from("<I", b, plan.P["FB"])[0], plan.FB_PA)
        b = plan.param_block(0x84500000, 0x71300000, 0x40001000, [], [], [])
        self.assertEqual(struct.unpack_from("<I", b, plan.P["FB"])[0], 0)

    def test_reset_at(self):
        b = plan.param_block(0x84500000, 0x71300000, 0x40001000, [], [], [], reset_at=0x109)
        u = lambda name: struct.unpack_from("<I", b, plan.P[name])[0]
        self.assertEqual((u("RESET_AT"), u("PSHOLD"), u("WDT0")), (0x109, plan.PSHOLD_PA, plan.WDT0_PA))
        b = plan.param_block(0x84500000, 0x71300000, 0x40001000, [], [], [])
        self.assertEqual(struct.unpack_from("<I", b, plan.P["RESET_AT"])[0], 0)
        self.assertRaises(plan.PlanError, plan.param_block, 0x84500000, 0x71300000, 0x40001000,
                          [], [], [], reset_at=0x123)

    def test_sum32(self):
        data = struct.pack("<3I", 0xFFFFFFFF, 2, 0x80000000)
        self.assertEqual(plan.sum32(data), (0xFFFFFFFF + 2 + 0x80000000) & 0xFFFFFFFF)


@unittest.skipUnless(os.environ.get("TAKEOVER_OUT"), "set TAKEOVER_OUT to a build directory")
class Build(unittest.TestCase):
    def test_build(self):
        out = os.environ["TAKEOVER_OUT"]
        info = json.loads(read(os.path.join(out, "takeover.json")))
        code = read(os.path.join(out, "takeover.bin"), "rb")
        self.assertEqual(len(code), info["code_size"])
        self.assertLessEqual(plan.WA_CODE + len(code), 0x10000)
        for e in ("cpu0_entry", "cpu1_entry"):
            self.assertLess(info[e], len(code))
            self.assertEqual(info[e] % 4, 0)
        # first instruction of both entries reads MPIDR (mrc p15, 0, r2, c0, c0, 5)
        for e in ("cpu0_entry", "cpu1_entry"):
            self.assertEqual(struct.unpack_from("<I", code, info[e])[0], 0xee102fb0)
        # the code runs at two addresses (QNX's mapping, then physical): no absolute address
        relocs = read(os.path.join(out, "takeover.relocs"))
        self.assertNotIn("R_ARM_ABS", relocs)


if __name__ == "__main__":
    unittest.main()
