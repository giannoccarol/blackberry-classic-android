# -*- coding: utf-8 -*-
"""
tmrprobe.py - can the Krait timer block be read from the kernel's privileged mode?
Read-only.

    on -u 100:132 -A io,allow,nonroot -A interrupt,allow,nonroot -A mem_lock,allow,nonroot \\
        -A mem_phys,allow,nonroot -e PYTHONHOME=/usr /base/usr/bin/python3.2 tmrprobe.py

From a user process the timer block reads 0 everywhere, through its banked view
(0x0200A000) and through core 0's view (0x0208A000), counters included (cpuprobe.py). Yet
QNX's 1 kHz clock comes from it, and the MSM8960 kernel reads its clock source from core
0's view. This attaches, for 0.2 s, a handler on the clock interrupt (SVC mode, like
isrprobe.py) that reads the GPT and DGT counters through both views and stores them, and
prints what the handler saw next to what the process sees.

Handler (ARM, assembled with ntoarmv7-as): for i in 0..3: ldr r2, [r0, #4*i];
ldr r2, [r2]; str r2, [r0, #16 + 4*i]; then increments a call counter at r0 + 32 and
returns 0.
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
CLOCK_VECTOR = 18
HANDLER = binascii.unhexlify(
    b"002090e5002092e5102080e5042090e5002092e5142080e5082090e5002092e5182080e5"
    b"0c2090e5002092e51c2080e5202090e5012082e2202080e50000a0e31eff2fe1")
# (name, block, offset): GPT count is regbase 0x04 + 0x04, DGT count regbase 0x24 + 0x04
COUNTERS = (("banked GPT", 0x0200A000, 0x08), ("banked DGT", 0x0200A000, 0x28),
            ("core 0 GPT", 0x0208A000, 0x08), ("core 0 DGT", 0x0208A000, 0x28))

libc = ctypes.CDLL("libc.so.3", use_errno=True)
libc.mmap.restype = ctypes.c_void_p
libc.mmap.argtypes = [ctypes.c_void_p, ctypes.c_size_t, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_long]
libc.mmap_device_memory.restype = ctypes.c_void_p
libc.mmap_device_memory.argtypes = [ctypes.c_void_p, ctypes.c_size_t, ctypes.c_int, ctypes.c_int, ctypes.c_uint64]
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
    blocks = {}
    for _, pa, _ in COUNTERS:
        if pa not in blocks:
            blocks[pa] = libc.mmap_device_memory(None, 4096, PROT_READ | PROT_NOCACHE, 0, pa)
    page = libc.mmap(None, 4096, PROT_READ | PROT_WRITE | PROT_EXEC, MAP_PRIVATE | MAP_ANON, -1, 0)
    ctypes.memset(page, 0, 4096)
    ctypes.memmove(page, HANDLER, len(HANDLER))
    if ctypes.string_at(page, len(HANDLER)) != HANDLER or libc.msync(page, 4096, MS_SYNC | MS_INVALIDATE_ICACHE):
        print("handler copy or cache sync failed")
        return 1
    libc.mlockall(MCL_CURRENT | MCL_FUTURE)
    area = page + 0x800
    for i, (_, pa, off) in enumerate(COUNTERS):
        ctypes.c_uint32.from_address(area + 4 * i).value = blocks[pa] + off
    user = [ctypes.c_uint32.from_address(blocks[pa] + off).value for _, pa, off in COUNTERS]
    iid = libc.InterruptAttach(CLOCK_VECTOR, page, area, 64, _NTO_INTR_FLAGS_END)
    if iid == -1:
        print("InterruptAttach failed:", err())
        return 1
    time.sleep(0.2)
    first = [ctypes.c_uint32.from_address(area + 16 + 4 * i).value for i in range(4)]
    time.sleep(0.1)
    libc.InterruptDetach(iid)
    second = [ctypes.c_uint32.from_address(area + 16 + 4 * i).value for i in range(4)]
    calls = ctypes.c_uint32.from_address(area + 32).value
    print("handler calls: %d" % calls)
    for i, (name, pa, off) in enumerate(COUNTERS):
        print("%-11s %#010x: from the process %#x; in the handler %#x, 0.1 s later %#x"
              % (name, pa + off, user[i], first[i], second[i]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
