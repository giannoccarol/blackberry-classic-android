# -*- coding: utf-8 -*-
"""
crumbs.py - after a reset back into BB10, how far did the last loader run get? Reads the
progress word takeover.S writes at plan.CRUMB_PA (in BB10's preserved memory, kept across
warm resets such as a watchdog reset). Read-only.

    on -u 100:132 -A mem_phys,allow,nonroot -e PYTHONHOME=/usr /base/usr/bin/python3.2 crumbs.py

Before the first loader run it shows what BB10 itself keeps there, if anything.
"""

import ctypes
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import plan  # noqa: E402

PROT_READ, PROT_NOCACHE = 0x100, 0x800
libc = ctypes.CDLL("libc.so.3", use_errno=True)
libc.mmap_device_memory.restype = ctypes.c_void_p
libc.mmap_device_memory.argtypes = [ctypes.c_void_p, ctypes.c_size_t, ctypes.c_int, ctypes.c_int, ctypes.c_uint64]
libc.munmap.argtypes = [ctypes.c_void_p, ctypes.c_size_t]
MAP_FAILED = ctypes.c_void_p(-1).value


def main():
    page = plan.CRUMB_PA & ~0xFFF
    p = libc.mmap_device_memory(None, 0x1000, PROT_READ | PROT_NOCACHE, 0, page)
    if p in (None, MAP_FAILED):
        print("mapping %#x: %s" % (page, os.strerror(ctypes.get_errno())))
        return 1
    off = plan.CRUMB_PA & 0xFFF
    words = [ctypes.c_uint32.from_address(p + off + 4 * i).value for i in range(8)]
    libc.munmap(p, 0x1000)
    v = words[0]
    print("%#010x: %#x  %s" % (plan.CRUMB_PA, v, plan.PROGRESS.get(v, "not a loader progress word")))
    print("next words: %s" % " ".join("%#x" % w for w in words[1:]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
