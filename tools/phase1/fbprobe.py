# -*- coding: utf-8 -*-
"""
fbprobe.py - where BB10 keeps the picture it shows: MDP4 pipes, overlay and DMA_P. Read-only.

Only run with the screen ON: on Qualcomm SoCs, reading a block whose clocks are gated can
hang the bus and reset the phone. tools/phase1/fbprobe.sh checks the screen state in the
system log before starting this script.

    on -u 100:132 -A io,allow,nonroot -A mem_phys,allow,nonroot -e PYTHONHOME=/usr \\
        /base/usr/bin/python3.2 /accounts/devuser/fbprobe.py

Register offsets from the MSM8960 kernel (drivers/video/msm/mdp4*.c): MDP at 0x05100000;
pipes VG1 0x20000, VG2 0x30000, RGB1 0x40000, RGB2 0x50000, each with SRC_SIZE +0x00,
SRC_XY +0x04, DST_SIZE +0x08, DST_XY +0x0c, SRCP0 +0x10, SRC_YSTRIDE +0x40, SRC_FORMAT +0x50;
overlay processor 0 at 0x10000; DMA_P at 0x90000 (config, size, buffer, stride, out xy).
For every pipe with a buffer, the first bytes of that buffer (RAM) are printed too.
"""

import binascii
import ctypes
import os
import struct
import sys

PROT_READ, PROT_NOCACHE = 0x100, 0x800
MDP_BASE = 0x05100000
PAGES = {"top": 0x00000, "ov0": 0x10000, "vg1": 0x20000, "vg2": 0x30000,
         "rgb1": 0x40000, "rgb2": 0x50000, "dma_p": 0x90000, "dsi_video": 0xE0000}

libc = ctypes.CDLL("libc.so.3", use_errno=True)
libc.mmap_device_memory.restype = ctypes.c_void_p
libc.mmap_device_memory.argtypes = [ctypes.c_void_p, ctypes.c_size_t, ctypes.c_int, ctypes.c_int, ctypes.c_uint64]
libc.munmap.argtypes = [ctypes.c_void_p, ctypes.c_size_t]
libc.ThreadCtl.argtypes = [ctypes.c_int, ctypes.c_void_p]
MAP_FAILED = ctypes.c_void_p(-1).value


def phys_map(addr, length, prot=PROT_READ | PROT_NOCACHE):
    p = libc.mmap_device_memory(None, length, prot, 0, addr)
    if p in (None, MAP_FAILED):
        raise OSError("mmap_device_memory(%#x): %s" % (addr, os.strerror(ctypes.get_errno())))
    return p


def regs(name, offsets):
    base = MDP_BASE + PAGES[name]
    p = phys_map(base, 4096)
    try:
        return dict((o, ctypes.c_uint32.from_address(p + o).value) for o in offsets)
    finally:
        libc.munmap(p, 4096)


def wh(v):
    return "%dx%d" % (v & 0xFFFF, v >> 16)


def main():
    libc.ThreadCtl(14, None)            # _NTO_TCTL_IO
    top = regs("top", [0x0000, 0x0038])
    print("MDP @%#x: reg0 %#010x, reg0x38 %#010x" % (MDP_BASE, top[0x0000], top[0x0038]))
    ov = regs("ov0", [0x00, 0x04, 0x08, 0x0C, 0x10])
    print("overlay0: cfg %#x size %s dst %#010x stride %d +0x10 %#x"
          % (ov[0x00], wh(ov[0x04]), ov[0x08], ov[0x0C], ov[0x10]))
    for name in ("vg1", "vg2", "rgb1", "rgb2"):
        r = regs(name, [0x00, 0x04, 0x08, 0x0C, 0x10, 0x40, 0x50])
        print("%-5s src %s at %s, dst %s at %s, buf %#010x, stride %d, format %#010x"
              % (name, wh(r[0x00]), wh(r[0x04]), wh(r[0x08]), wh(r[0x0C]), r[0x10], r[0x40] & 0xFFFF, r[0x50]))
        buf = r[0x10]
        if 0x80000000 <= buf < 0x100000000 - 4096:
            p = phys_map(buf & ~0xFFF, 8192, PROT_READ)
            off = buf & 0xFFF
            print("      first bytes: %s" % binascii.hexlify(ctypes.string_at(p + off, 32)).decode())
            libc.munmap(p, 8192)
    d = regs("dma_p", [0x00, 0x04, 0x08, 0x0C, 0x10])
    print("dma_p: cfg %#010x size %s buf %#010x stride %d out %s"
          % (d[0x00], wh(d[0x04]), d[0x08], d[0x0C], wh(d[0x10])))
    v = regs("dsi_video", [0x00, 0x04, 0x08])
    print("dsi video: en %#x hsync %#010x vsync %#010x" % (v[0x00], v[0x04], v[0x08]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
