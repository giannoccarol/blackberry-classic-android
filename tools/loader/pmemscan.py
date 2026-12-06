# -*- coding: utf-8 -*-
"""
pmemscan.py - which parts of BB10's preserved memory (reset info, preserved memory, log
buffers: 0xbf1f6000-0xbfffffff) hold data and which are all zero, in 64 KiB blocks.
Read-only. Used to place the loader's progress word (plan.CRUMB_PA) where BB10 keeps
nothing.

    on -u 100:132 -A mem_phys,allow,nonroot -e PYTHONHOME=/usr /base/usr/bin/python3.2 pmemscan.py
"""
import ctypes, os
libc = ctypes.CDLL("libc.so.3", use_errno=True)
libc.mmap_device_memory.restype = ctypes.c_void_p
libc.mmap_device_memory.argtypes = [ctypes.c_void_p, ctypes.c_size_t, ctypes.c_int, ctypes.c_int, ctypes.c_uint64]
libc.munmap.argtypes = [ctypes.c_void_p, ctypes.c_size_t]
START, END, BLK = 0xBF1F6000, 0xC0000000, 0x10000
runs = []
cur = None
pa = START
while pa < END:
    n = min(BLK, END - pa)
    p = libc.mmap_device_memory(None, n, 0x900, 0, pa)
    data = ctypes.string_at(p, n)
    libc.munmap(p, n)
    zero = data.count(b"\0") == n
    if cur and cur[2] == zero:
        cur[1] = pa + n
    else:
        cur = [pa, pa + n, zero]
        runs.append(cur)
    pa += n
for a, b, z in runs:
    print("%#010x-%#010x %6d KiB %s" % (a, b, (b - a) // 1024, "zero" if z else "data"))
