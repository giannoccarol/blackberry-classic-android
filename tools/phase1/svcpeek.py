# -*- coding: utf-8 -*-
"""
svcpeek.py - read 32-bit registers in the kernel's privileged mode. Read-only.

    on -u 100:132 -A io,allow,nonroot -A interrupt,allow,nonroot -A mem_lock,allow,nonroot \\
        -A mem_phys,allow,nonroot -e PYTHONHOME=/usr /base/usr/bin/python3.2 svcpeek.py \\
        [ADDRESS[:NAME] ...]

Some Krait blocks (power controls ACC and SAW2, timers and watchdog) read 0 from a user
process but their real values in SVC mode (tmrprobe.py). This maps the pages, attaches
for 0.3 s a handler on the clock interrupt (vector 18, core 0) that reads each address
and stores the value, and prints the last values next to what the process itself reads.
Without arguments it reads the apps watchdog, the core power controls and the timers.

Handler (ARM, ntoarmv7-as): r3 = count; loop: ldr r2, [list], #4; ldr r2, [r2];
str r2, [values], #4; then a call counter at area + 0x7c; returns 0. Up to 30 addresses.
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
    b"003090e5041080e280c080e2013053e20300004a042091e4002092e504208ce4f9ffffea"
    b"7c2090e5012082e27c2080e50000a0e31eff2fe1")
MAX = 30

DEFAULT = (
    (0x0208A040, "WDT0 EN (core 0 timer block)"), (0x0208A044, "WDT0 STS"),
    (0x0208A04C, "WDT0 BARK_TIME"), (0x0208A05C, "WDT0 BITE_TIME"),
    (0x0208A068, "WDT1 EN"), (0x0208A06C, "WDT1 STS"),
    (0x0208A074, "WDT1 BARK_TIME"), (0x0208A084, "WDT1 BITE_TIME"),
    (0x0200A040, "WDT0 EN (banked view)"), (0x0200A044, "WDT0 STS (banked view)"),
    (0x02088004, "ACC core 0 power control"), (0x02098004, "ACC core 1 power control"),
    (0x0208900C, "SAW2 core 0 SPM status"), (0x0209900C, "SAW2 core 1 SPM status"),
    (0x02089008, "SAW2 core 0 CFG"), (0x02099008, "SAW2 core 1 CFG"),
    (0x0200A028, "DGT count (banked)"), (0x0208A028, "DGT count (core 0)"),
)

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


def parse(argv):
    if not argv:
        return list(DEFAULT)
    out = []
    for a in argv:
        addr, _, name = a.partition(":")
        out.append((int(addr, 0), name))
    return out


def main():
    regs = parse(sys.argv[1:])
    if len(regs) > MAX:
        print("at most %d addresses" % MAX)
        return 1
    if libc.ThreadCtl(_NTO_TCTL_IO, None) == -1:
        print("ThreadCtl failed:", err())
        return 1
    pages = {}
    for pa, _ in regs:
        page = pa & ~0xFFF
        if page not in pages:
            p = libc.mmap_device_memory(None, 4096, PROT_READ | PROT_NOCACHE, 0, page)
            if p in (None, MAP_FAILED):
                print("mapping %#x: %s" % (page, err()))
                return 1
            pages[page] = p
    code = libc.mmap(None, 4096, PROT_READ | PROT_WRITE | PROT_EXEC, MAP_PRIVATE | MAP_ANON, -1, 0)
    ctypes.memset(code, 0, 4096)
    ctypes.memmove(code, HANDLER, len(HANDLER))
    if ctypes.string_at(code, len(HANDLER)) != HANDLER or libc.msync(code, 4096, MS_SYNC | MS_INVALIDATE_ICACHE):
        print("handler copy or cache sync failed")
        return 1
    libc.mlockall(MCL_CURRENT | MCL_FUTURE)
    area = code + 0x800
    ctypes.c_uint32.from_address(area).value = len(regs)
    for i, (pa, _) in enumerate(regs):
        ctypes.c_uint32.from_address(area + 4 + 4 * i).value = pages[pa & ~0xFFF] + (pa & 0xFFF)
    user = [ctypes.c_uint32.from_address(pages[pa & ~0xFFF] + (pa & 0xFFF)).value for pa, _ in regs]
    iid = libc.InterruptAttach(CLOCK_VECTOR, code, area, 0x100, _NTO_INTR_FLAGS_END)
    if iid == -1:
        print("InterruptAttach failed:", err())
        return 1
    time.sleep(0.3)
    libc.InterruptDetach(iid)
    calls = ctypes.c_uint32.from_address(area + 0x7c).value
    print("handler calls: %d" % calls)
    for i, (pa, name) in enumerate(regs):
        v = ctypes.c_uint32.from_address(area + 0x80 + 4 * i).value
        print("%#010x  SVC %#010x  user %#010x  %s" % (pa, v, user[i], name))
    return 0


if __name__ == "__main__":
    sys.exit(main())
