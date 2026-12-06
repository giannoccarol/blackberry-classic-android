# -*- coding: utf-8 -*-
"""
loader.py - start Linux on the BlackBerry Classic from a running BB10. Runs on the phone
(Python 3.2, as user 100:132 with abilities, like the phase 1 probes):

    on -u 100:132 -A io,allow,nonroot -A interrupt,allow,nonroot -A mem_lock,allow,nonroot \\
        -A mem_phys,allow,nonroot -e PYTHONHOME=/usr /base/usr/bin/python3.2 loader.py \\
        --code takeover.bin --info takeover.json --zimage zImage [--initrd initrd.img] \\
        [--cmdline "..."] [--go [--delay SECONDS]]

Without --go (the default) it is a dry run: it allocates the work area and the buffers
(physically contiguous), maps the code a second time at an address congruent to its
physical one, loads and checks everything, prints the plan and exits. Nothing is attached
and QNX keeps running; the memory goes back to QNX when the process ends.

With --go, after --delay seconds (unplug the USB cable then: an active USB link keeps the
controller writing into RAM that Linux will use) it attaches takeover.S to GIC 47 and to
the clock interrupt, and QNX stops within a millisecond. There is no way back but a reset.
Progress can be read after a reset with crumbs.py.

The plan itself (addresses, ATAGS, page table, parameter block) is plan.py.
"""

import argparse
import ctypes
import json
import os
import struct
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import plan  # noqa: E402

PROT_NONE, PROT_READ, PROT_WRITE, PROT_EXEC, PROT_NOCACHE = 0, 0x100, 0x200, 0x400, 0x800
MAP_SHARED, MAP_PRIVATE, MAP_FIXED, MAP_LAZY = 0x1, 0x2, 0x10, 0x80
MAP_PHYS, MAP_ANON = 0x10000, 0x80000
NOFD = -1
MCL_CURRENT, MCL_FUTURE = 1, 2
_NTO_TCTL_IO, _NTO_INTR_FLAGS_END = 14, 0x1
MIB = 1 << 20

MAP_FAILED = ctypes.c_void_p(-1).value
try:
    libc = ctypes.CDLL("libc.so.3", use_errno=True)
except OSError:                         # not QNX: only test_loader.py imports us there
    libc = None
if libc is not None:
    libc.mmap.restype = ctypes.c_void_p
    libc.mmap.argtypes = [ctypes.c_void_p, ctypes.c_size_t, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_long]
    libc.munmap.argtypes = [ctypes.c_void_p, ctypes.c_size_t]
    libc.mmap_device_memory.restype = ctypes.c_void_p
    libc.mmap_device_memory.argtypes = [ctypes.c_void_p, ctypes.c_size_t, ctypes.c_int, ctypes.c_int,
                                        ctypes.c_uint64]
    libc.mem_offset64.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_size_t,
                                  ctypes.POINTER(ctypes.c_int64), ctypes.POINTER(ctypes.c_size_t)]
    libc.mlockall.argtypes = [ctypes.c_int]
    libc.ThreadCtl.argtypes = [ctypes.c_int, ctypes.c_void_p]
    libc.InterruptAttach.argtypes = [ctypes.c_int, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_int,
                                     ctypes.c_uint]


class LoaderError(Exception):
    pass


def err():
    return os.strerror(ctypes.get_errno())


def physical(va, length):
    off, contig = ctypes.c_int64(), ctypes.c_size_t()
    if libc.mem_offset64(va, NOFD, length, ctypes.byref(off), ctypes.byref(contig)) == -1:
        raise LoaderError("mem_offset64(%#x): %s" % (va, err()))
    if contig.value < length:
        raise LoaderError("%#x: only %#x of %#x bytes contiguous" % (va, contig.value, length))
    return off.value


class Buffer(object):
    """Physically contiguous, non-cached memory from QNX."""

    def __init__(self, length, align=0x1000):
        self.length = plan.align_up(length, 0x1000)
        self.alloc = self.length + align - 0x1000
        va = libc.mmap(None, self.alloc, PROT_READ | PROT_WRITE | PROT_NOCACHE,
                       MAP_PHYS | MAP_ANON | MAP_SHARED, NOFD, 0)
        if va in (None, MAP_FAILED):
            raise LoaderError("allocating %#x contiguous bytes: %s" % (self.alloc, err()))
        pa = physical(va, self.alloc)
        self.pa = plan.align_up(pa, align)
        self.va = va + (self.pa - pa)

    def range(self):
        return (self.pa, self.pa + self.length)

    def write(self, off, data):
        if off + len(data) > self.length:
            raise LoaderError("write past the buffer")
        ctypes.memmove(self.va + off, bytes(data), len(data))
        if ctypes.string_at(self.va + off, len(data)) != bytes(data):
            raise LoaderError("read-back differs at %#x" % (self.pa + off))


def allocate(length, align, forbidden, tries=6):
    """A Buffer that overlaps none of the forbidden [start, end) ranges. Rejected buffers
    are kept until the end, so QNX does not hand them back."""
    rejected = []
    for _ in range(tries):
        b = Buffer(length, align)
        if not any(plan.overlaps(b.range(), f) for f in forbidden):
            return b
        rejected.append(b)
    raise LoaderError("no buffer of %#x bytes outside %s after %d tries" % (
        length, ", ".join("%#x-%#x" % f for f in forbidden), tries))


def alias(pa, length):
    """Map [pa, pa + length) again, readable and executable, at a virtual address with the
    same offset inside its MiB (plan.first_level_table maps that MiB to the same place)."""
    span = plan.align_up(length, 0x1000) + 2 * MIB
    probe = libc.mmap(None, span, PROT_NONE, MAP_PRIVATE | MAP_ANON | MAP_LAZY, NOFD, 0)
    if probe in (None, MAP_FAILED):
        raise LoaderError("reserving address space: %s" % err())
    libc.munmap(probe, span)
    va = (plan.align_up(probe, MIB)) + (pa & (MIB - 1))
    got = libc.mmap(va, length, PROT_READ | PROT_EXEC, MAP_FIXED | MAP_SHARED | MAP_PHYS, NOFD, pa)
    if got in (None, MAP_FAILED) or got != va:
        raise LoaderError("mapping the code at %#x: %s" % (va, err()))
    return va


def peek(va, length):
    return ctypes.string_at(va, length)


def load(path):
    with open(path, "rb") as f:
        return plan.pad4(f.read())


def build(args):
    code = load(args.code)
    with open(args.info) as f:
        info = json.load(f)
    if len(code) != plan.align_up(info["code_size"], 4):
        raise LoaderError("takeover.bin and takeover.json do not match")
    # the kernel: a zImage, copied to ZIMAGE_PA and decompressing itself to 0x80208000, or
    # (--image) the uncompressed Image, copied straight to 0x80208000 and entered there
    if args.image:
        kname, kernel, kdest = "Image", load(args.image), plan.KERNEL_RANGE[0]
        if kdest + len(kernel) > plan.KERNEL_RANGE[1]:
            raise LoaderError("Image too large for %#x-%#x" % plan.KERNEL_RANGE)
        kslack = 0
    else:
        kname, kernel, kdest = "zImage", load(args.zimage), plan.ZIMAGE_PA
        kslack = MIB                    # the decompressor's stack and heap follow it
    initrd = load(args.initrd) if args.initrd else b""
    if len(initrd) > plan.LINUX_RAM[0][1] - plan.INITRD_PA:
        raise LoaderError("initramfs too large: %d bytes" % len(initrd))

    fixed = [plan.KERNEL_RANGE, (plan.FB_PA, plan.FB_PA + plan.FB_SIZE),
             (plan.ATAGS_PA & ~0xFFF, (plan.ATAGS_PA & ~0xFFF) + 0x1000),
             (kdest, kdest + len(kernel) + kslack),
             (plan.INITRD_PA, plan.INITRD_PA + max(len(initrd), 0x1000))]
    wa = allocate(plan.WA_CODE + len(code), 0x4000, fixed)
    zbuf = allocate(len(kernel), 0x1000, fixed)
    ibuf = allocate(len(initrd), 0x1000, fixed) if initrd else None

    code_va = alias(wa.pa, wa.length) + plan.WA_CODE
    code_pa = wa.pa + plan.WA_CODE
    gicd_va = libc.mmap_device_memory(None, 0x1000, PROT_READ | PROT_WRITE | PROT_NOCACHE, 0, plan.GICD_PA)
    if gicd_va in (None, MAP_FAILED):
        raise LoaderError("mapping the GIC distributor: %s" % err())

    mem = plan.banks([wa.range()])
    tags = plan.pad4(plan.atags(mem, len(initrd), args.cmdline))
    copies = [(wa.pa + plan.WA_ATAGS, plan.ATAGS_PA, tags), (zbuf.pa, kdest, kernel)]
    staging = {kname: zbuf.range()}
    if initrd:
        copies.append((ibuf.pa, plan.INITRD_PA, initrd))
        staging["initramfs"] = ibuf.range()
    plan.check_layout(wa.range(), staging,
                      [("ATAGS", plan.ATAGS_PA, len(tags)), (kname, kdest, len(kernel))]
                      + ([("initramfs", plan.INITRD_PA, len(initrd))] if initrd else []))
    ranges = [(wa.pa, wa.length), (zbuf.pa, zbuf.length)] + ([(ibuf.pa, ibuf.length)] if initrd else [])
    # kick the apps watchdog right before the jump: the kernel starts with 55 s
    param = plan.param_block(wa.pa, code_va, gicd_va, ranges, copies, [(plan.WDT0_RST_PA, 1)],
                             0 if args.no_crumb else plan.CRUMB_PA, args.reset_at, entry=kdest,
                             fb=0 if args.no_test_picture else plan.FB_PA)

    wa.write(plan.WA_TABLE, plan.first_level_table(code_va, code_pa, len(code)))
    wa.write(plan.WA_PARAM, param)
    wa.write(plan.WA_ATAGS, tags)
    wa.write(plan.WA_CODE, code)
    zbuf.write(0, kernel)
    if initrd:
        ibuf.write(0, initrd)
    if peek(code_va, len(code)) != code:
        raise LoaderError("the code mapping at %#x does not show the code" % code_va)

    print("work area   %#010x-%#010x (table, parameters, ATAGS, code); code mapped at %#x"
          % (wa.pa, wa.pa + wa.length, code_va))
    print("%-11s %d bytes, buffer %#010x -> %#010x (entry)" % (kname, len(kernel), zbuf.pa, kdest))
    if initrd:
        print("initramfs   %d bytes, buffer %#010x -> %#010x" % (len(initrd), ibuf.pa, plan.INITRD_PA))
    print("ATAGS       %d bytes -> %#010x" % (len(tags), plan.ATAGS_PA))
    print("Linux RAM   %s" % plan.describe(mem))
    print("cmdline     %s" % args.cmdline)
    if args.reset_at:
        print("reset at    %#x: %s" % (args.reset_at, plan.PROGRESS[args.reset_at]))
    if not args.no_test_picture:
        print("test picture at %#010x before the jump (red, green, blue, white bands)" % plan.FB_PA)
    print("entries     core 0 %#x (GIC %d), core 1 %#x (GIC %d)"
          % (code_va + info["cpu0_entry"], plan.CLOCK_IRQ, code_va + info["cpu1_entry"], plan.PARK_IRQ))
    return wa, code_va, info


def go(wa, code_va, info, delay):
    param_va = wa.va + plan.WA_PARAM
    for left in range(delay, 0, -1):
        print("starting in %d s: unplug the USB cable now" % left)
        sys.stdout.flush()
        time.sleep(1)
    if libc.ThreadCtl(_NTO_TCTL_IO, None) == -1:
        raise LoaderError("ThreadCtl(_NTO_TCTL_IO): %s" % err())
    if libc.mlockall(MCL_CURRENT | MCL_FUTURE) != 0:
        raise LoaderError("mlockall: %s" % err())
    if libc.InterruptAttach(plan.PARK_IRQ, code_va + info["cpu1_entry"], param_va, plan.PARAM_SIZE,
                            _NTO_INTR_FLAGS_END) == -1:
        raise LoaderError("InterruptAttach(%d): %s" % (plan.PARK_IRQ, err()))
    ctypes.c_uint32.from_address(param_va + plan.P["GO"]).value = 1
    if libc.InterruptAttach(plan.CLOCK_IRQ, code_va + info["cpu0_entry"], param_va, plan.PARAM_SIZE,
                            _NTO_INTR_FLAGS_END) == -1:
        ctypes.c_uint32.from_address(param_va + plan.P["GO"]).value = 0
        raise LoaderError("InterruptAttach(%d): %s" % (plan.CLOCK_IRQ, err()))
    while True:                         # QNX stops at the next clock tick
        time.sleep(1)


def main():
    ap = argparse.ArgumentParser(description="start Linux from BB10 (dry run unless --go)")
    ap.add_argument("--code", required=True, help="takeover.bin")
    ap.add_argument("--info", required=True, help="takeover.json")
    ap.add_argument("--zimage", help="compressed kernel (arch/arm/boot/zImage)")
    ap.add_argument("--image", help="uncompressed kernel (arch/arm/boot/Image), started without "
                    "the decompressor; takes the place of --zimage")
    ap.add_argument("--initrd")
    ap.add_argument("--cmdline", default=plan.DEFAULT_CMDLINE)
    ap.add_argument("--cmdline-extra", default="", help="appended to the command line")
    ap.add_argument("--reset-at", type=lambda v: int(v, 0), default=0,
                    help="reset the phone (PS_HOLD) when takeover.S reaches this progress value")
    ap.add_argument("--no-crumb", action="store_true", help="do not write the progress word at %#x" % plan.CRUMB_PA)
    ap.add_argument("--no-test-picture", action="store_true",
                    help="do not show the four-band test picture before the jump")
    ap.add_argument("--go", action="store_true", help="really stop QNX and start Linux")
    ap.add_argument("--delay", type=int, default=20, help="seconds before --go acts (default 20)")
    args = ap.parse_args()
    if not (args.zimage or args.image):
        ap.error("--zimage or --image is needed")
    if args.cmdline_extra:
        args.cmdline = args.cmdline + " " + args.cmdline_extra
    try:
        wa, code_va, info = build(args)
        if not args.go:
            print("dry run: nothing attached, QNX untouched")
            return 0
        go(wa, code_va, info, args.delay)
    except (LoaderError, plan.PlanError) as e:
        print("loader: %s" % e)
        return 1


if __name__ == "__main__":
    sys.exit(main())
