# -*- coding: utf-8 -*-
"""
clkdiag.py - WRITES clock enable bits. Do our writes to the multimedia clock controller
stick, and does MDP answer once its clocks are on?

    tools/phase1/screen-on-run.sh tools/phase1/clkdiag.py

Background: kicktest.py turned on MDP's clocks (MMSS_CC AHB_EN bits 9, 10, 15, 18, MAXI_EN
bit 23, MDP_CC 0x25) and MDP still read 0x4000; when it undid its writes AHB_EN held a value
never seen before. Here, five times, with the display quiet (MDP register clock off):
set AHB_EN bit 10 (mdp_p_clk) and MDP_CC bits 0x25 (mdp_clk on), read both back at once,
read MDP's version register, read AHB_EN again 1 ms later. Then clear only the bits this
script added, if they are still set. Nothing else is written.

Result, 2026-12-06: the writes reach the register and MDP answers (version 0x04030303) once
mdp_p_clk and mdp_clk are on; but BB10 rewrote AHB_EN whole within microseconds once, and
at the same second BB10's clock driver logged "Unable to turn ON clock: cc_mdp_clk" and its
display driver "MMPM_Request FAILED": clearing "our" bits can clear bits BB10 set in the
meantime. Do not run it while BB10 runs.
"""

import ctypes
import os
import sys
import time

PROT_READ, PROT_WRITE, PROT_NOCACHE = 0x100, 0x200, 0x800
MMSS_CC, MDP = 0x04000000, 0x05100000
AHB_EN, MDP_CC, MDP_GFS = 0x008, 0x0C0, 0x190

libc = ctypes.CDLL("libc.so.3", use_errno=True)
libc.mmap_device_memory.restype = ctypes.c_void_p
libc.mmap_device_memory.argtypes = [ctypes.c_void_p, ctypes.c_size_t, ctypes.c_int, ctypes.c_int, ctypes.c_uint64]
libc.munmap.argtypes = [ctypes.c_void_p, ctypes.c_size_t]
libc.ThreadCtl.argtypes = [ctypes.c_int, ctypes.c_void_p]
MAP_FAILED = ctypes.c_void_p(-1).value


def phys_map(addr, length, prot):
    p = libc.mmap_device_memory(None, length, prot, 0, addr)
    if p in (None, MAP_FAILED):
        raise OSError("mmap_device_memory(%#x): %s" % (addr, os.strerror(ctypes.get_errno())))
    return p


def rd(p, off):
    return ctypes.c_uint32.from_address(p + off).value


def wr(p, off, v):
    ctypes.c_uint32.from_address(p + off).value = v


def main():
    libc.ThreadCtl(14, None)            # _NTO_TCTL_IO
    cc = phys_map(MMSS_CC, 4096, PROT_READ | PROT_WRITE | PROT_NOCACHE)
    mdp = phys_map(MDP, 4096, PROT_READ | PROT_NOCACHE)
    print("MDP power switch: %s" % ("on" if (rd(cc, MDP_GFS) >> 8) & 1 else "off"))
    for attempt in range(5):
        t0 = time.time()
        while (rd(cc, AHB_EN) >> 10) & 1:
            if time.time() - t0 > 10:
                print("MDP register clock stays on (BB10 drawing): stopping")
                return 1
        a0, c0 = rd(cc, AHB_EN), rd(cc, MDP_CC)
        add_a, add_c = (1 << 10) & ~a0, 0x25 & ~c0
        wr(cc, AHB_EN, a0 | add_a)
        wr(cc, MDP_CC, c0 | add_c)
        a1, c1 = rd(cc, AHB_EN), rd(cc, MDP_CC)
        ver = rd(mdp, 0)
        time.sleep(0.001)
        a2 = rd(cc, AHB_EN)
        cur_a, cur_c = rd(cc, AHB_EN), rd(cc, MDP_CC)
        if cur_a & add_a:
            wr(cc, AHB_EN, cur_a & ~add_a)
        if cur_c & add_c:
            wr(cc, MDP_CC, cur_c & ~add_c)
        print("%d: AHB_EN %#010x -> wrote %#010x, read %#010x, 1 ms later %#010x | "
              "MDP_CC %#010x -> read %#010x | MDP version %#010x"
              % (attempt + 1, a0, a0 | add_a, a1, a2, c0, c1, ver))
        time.sleep(0.5)
    libc.munmap(cc, 4096)
    libc.munmap(mdp, 4096)
    return 0


if __name__ == "__main__":
    sys.exit(main())
