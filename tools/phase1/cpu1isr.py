# -*- coding: utf-8 -*-
"""
cpu1isr.py - WRITES two GIC distributor registers. Can we run our interrupt handler on
core 1, the core QNX never sends device interrupts to?

    on -u 100:132 -A io,allow,nonroot -A interrupt,allow,nonroot -A mem_lock,allow,nonroot \\
        -A mem_phys,allow,nonroot -e PYTHONHOME=/usr /base/usr/bin/python3.2 /accounts/devuser/cpu1isr.py

All device interrupts (SPIs) target core 0 on BB10 (GICD_ITARGETSR, cpuprobe.py). The
loader has to stop core 1 too, and the Krait power controls are not reachable from QNX.
So: attach the per-core counting handler of cpuprobe.py to GIC interrupt 47
(PM8018_SEC_IRQ_106 on MSM8960; the Classic has no PM8018, BB10 does not enable it), point
that interrupt at core 1 (one byte of GICD_ITARGETSR), make it pending once (GICD_ISPENDR1
bit 15), and see which core counted it. Then the target byte goes back to its old value and
the handler is detached. The handler only counts.
"""

import binascii
import ctypes
import os
import sys
import time

PROT_READ, PROT_WRITE, PROT_EXEC, PROT_NOCACHE = 0x100, 0x200, 0x400, 0x800
MAP_PRIVATE, MAP_ANON = 0x2, 0x80000
MS_SYNC, MS_INVALIDATE_ICACHE = 0x2, 0x1000000
MCL_CURRENT, MCL_FUTURE = 1, 2
_NTO_TCTL_IO, _NTO_INTR_FLAGS_END = 14, 0x1
GICD = 0x02000000
IRQ = 47
HANDLER = binascii.unhexlify(b"b02f10ee032002e2022180e0001092e5011081e2001082e50000a0e31eff2fe1")

libc = ctypes.CDLL("libc.so.3", use_errno=True)
libc.mmap.restype = ctypes.c_void_p
libc.mmap.argtypes = [ctypes.c_void_p, ctypes.c_size_t, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_long]
libc.mmap_device_memory.restype = ctypes.c_void_p
libc.mmap_device_memory.argtypes = [ctypes.c_void_p, ctypes.c_size_t, ctypes.c_int, ctypes.c_int, ctypes.c_uint64]
libc.munmap.argtypes = [ctypes.c_void_p, ctypes.c_size_t]
libc.msync.argtypes = [ctypes.c_void_p, ctypes.c_size_t, ctypes.c_int]
libc.mlockall.argtypes = [ctypes.c_int]
libc.ThreadCtl.argtypes = [ctypes.c_int, ctypes.c_void_p]
libc.InterruptAttach.argtypes = [ctypes.c_int, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_int, ctypes.c_uint]
libc.InterruptDetach.argtypes = [ctypes.c_int]
MAP_FAILED = ctypes.c_void_p(-1).value


def err():
    return os.strerror(ctypes.get_errno())


def main():
    if libc.ThreadCtl(_NTO_TCTL_IO, None) == -1:
        print("ThreadCtl failed:", err())
        return 1
    g = libc.mmap_device_memory(None, 4096, PROT_READ | PROT_WRITE | PROT_NOCACHE, 0, GICD)
    if g in (None, MAP_FAILED):
        print("GICD map failed:", err())
        return 1
    target = ctypes.c_uint8.from_address(g + 0x800 + IRQ)
    reg, bit = 0x100 + 4 * (IRQ // 32), 1 << (IRQ % 32)
    enabled = ctypes.c_uint32.from_address(g + reg).value & bit
    group = ctypes.c_uint32.from_address(g + 0x080 + 4 * (IRQ // 32)).value & bit
    print("IRQ %d before: target %#x, enabled %d, group register bit %d" % (IRQ, target.value, bool(enabled), bool(group)))
    if enabled:
        print("IRQ %d is in use: stopping" % IRQ)
        return 1

    page = libc.mmap(None, 4096, PROT_READ | PROT_WRITE | PROT_EXEC, MAP_PRIVATE | MAP_ANON, -1, 0)
    ctypes.memset(page, 0, 4096)
    ctypes.memmove(page, HANDLER, len(HANDLER))
    if ctypes.string_at(page, len(HANDLER)) != HANDLER or libc.msync(page, 4096, MS_SYNC | MS_INVALIDATE_ICACHE):
        print("handler copy or cache sync failed")
        return 1
    libc.mlockall(MCL_CURRENT | MCL_FUTURE)
    area = page + 0x800
    iid = libc.InterruptAttach(IRQ, page, area, 16, _NTO_INTR_FLAGS_END)
    if iid == -1:
        print("InterruptAttach(%d) failed: %s" % (IRQ, err()))
        return 1
    old = target.value
    try:
        target.value = 0x02
        now = target.value
        print("target written 0x02, reads %#x" % now)
        if now == 0x02:
            ctypes.c_uint32.from_address(g + 0x200 + 4 * (IRQ // 32)).value = bit   # ISPENDR
            time.sleep(0.05)
    finally:
        target.value = old
        libc.InterruptDetach(iid)
    counts = [ctypes.c_uint32.from_address(area + 4 * i).value for i in range(4)]
    print("target restored to %#x; handler calls per core: %s" % (target.value, counts))
    libc.munmap(g, 4096)
    return 0


if __name__ == "__main__":
    sys.exit(main())
