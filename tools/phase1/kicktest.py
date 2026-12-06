# -*- coding: utf-8 -*-
"""
kicktest.py - WRITES to display registers and to the picture in RAM. Tests, from BB10,
the part of the Classic board file that turns the display path back on and sends a frame,
without the SMMU change.

    tools/phase1/screen-on-run.sh tools/phase1/kicktest.py

1. Waits (up to 60 s) for BB10 to have left the display quiet for 1 s: MDP register clock
   and DSI link clock off. Leave the phone alone, screen on.
2. Turns on the clocks the board file turns on (MMSS_CC enable bits), checks MDP answers.
3. Reads pipe RGB1 (buffer, size, stride, format) and finds the buffer's physical pages
   through the MDP SMMU page table, as fbprobe.py does. Stops if they are not contiguous.
4. Starts the DSI PLL with the board file's values if it is off, then the DSI link clocks.
5. Saves the picture, draws four bands (red, green, blue, white, top to bottom) into it,
   and sends overlay 0 (write 0 to MDP + 0x0004), waiting for its done bit.
6. After 8 s puts the saved picture back and sends it again.
7. Puts back every register it changed, unless BB10 changed it in the meantime.

Nothing in MDP is written except the interrupt clear and the overlay 0 start. The SMMU is
only read. If BB10 draws during the test it may overwrite the bands; a redraw by BB10, or a
reboot, brings everything back.

Result, 2026-12-06: stopped at step 2 (MDP read 0x4000), nothing drawn. BB10's clock driver
rewrites AHB_EN whole from its own copy, so the bits set here can vanish within
microseconds (see clkdiag.py). Do not run it while BB10 runs: a later clock test made BB10's
clock driver fail to turn on cc_mdp_clk. The display path can only be tried with QNX
stopped, from the loader.
"""

import ctypes
import os
import sys
import time

PROT_READ, PROT_WRITE, PROT_NOCACHE = 0x100, 0x200, 0x800
RW = PROT_READ | PROT_WRITE | PROT_NOCACHE
MMSS_CC, DSI1, MDP, SMMU_MDP0 = 0x04000000, 0x04700000, 0x05100000, 0x07500000

# MMSS_CC (clock-8960.c)
AHB_EN, MAXI_EN, DSI_CC, MISC_CC = 0x008, 0x018, 0x04C, 0x058
DSI1_BYTE_CC, MDP_CC, DSI1_ESC_CC, DSI_PIX_CC, MDP_GFS = 0x090, 0x0C0, 0x0CC, 0x130, 0x190
# DSI (msm_dss_io_8960.c)
PLL_CTRL0, PLL_STATUS = 0x200, 0x280
PLL_VALUES = (0xd9, 0x71, 0xda, 0x00, 0x40, 0x03, 0x62, 0x41, 0x0f, 0x07,
              0x00, 0x1a, 0x00, 0x00, 0x02, 0x00, 0x20, 0x00, 0x01)   # control 1-19
# MDP (mdp.h, mdp4.h)
OV0_START, INTR_STATUS, INTR_CLEAR, OV0_DONE = 0x0004, 0x0054, 0x0058, 0x1
RGB1 = 0x40000
BANDS = (b"\x00\x00\xff\xff", b"\x00\xff\x00\xff", b"\xff\x00\x00\xff", b"\xff\xff\xff\xff")

libc = ctypes.CDLL("libc.so.3", use_errno=True)
libc.mmap_device_memory.restype = ctypes.c_void_p
libc.mmap_device_memory.argtypes = [ctypes.c_void_p, ctypes.c_size_t, ctypes.c_int, ctypes.c_int, ctypes.c_uint64]
libc.munmap.argtypes = [ctypes.c_void_p, ctypes.c_size_t]
libc.ThreadCtl.argtypes = [ctypes.c_int, ctypes.c_void_p]
MAP_FAILED = ctypes.c_void_p(-1).value


def phys_map(addr, length, prot=RW):
    p = libc.mmap_device_memory(None, length, prot, 0, addr)
    if p in (None, MAP_FAILED):
        raise OSError("mmap_device_memory(%#x): %s" % (addr, os.strerror(ctypes.get_errno())))
    return p


def rd(p, off):
    return ctypes.c_uint32.from_address(p + off).value


def wr(p, off, v):
    ctypes.c_uint32.from_address(p + off).value = v


class Changes(object):
    """Register writes to undo at the end, newest first."""

    def __init__(self):
        self.log = []

    def write(self, name, p, off, v):
        old = rd(p, off)
        wr(p, off, v)
        self.log.append((name, p, off, old, v))

    def setbits(self, name, p, off, bits):
        old = rd(p, off)
        added = bits & ~old
        if added:
            wr(p, off, old | added)
            self.log.append((name, p, off, None, added))

    def undo(self):
        """Full writes go back only if unchanged since; set bits are cleared, and only those."""
        for name, p, off, old, new in reversed(self.log):
            cur = rd(p, off)
            if old is None:
                if cur & new:
                    wr(p, off, cur & ~new)
            elif cur == new:
                wr(p, off, old)
            else:
                print("  %s: now %#x, not %#x as written: left alone" % (name, cur, new))
        self.log = []


def walk(ttbr0, va):
    """Short-descriptor walk (TTBCR 0); RAM reads only."""
    def ram(addr):
        if not 0x80000000 <= addr <= 0xFFFFFFFC:
            raise ValueError("not RAM: %#x" % addr)
        m = phys_map(addr & ~0xFFF, 4096, PROT_READ | PROT_NOCACHE)
        try:
            return rd(m, addr & 0xFFF)
        finally:
            libc.munmap(m, 4096)
    l1 = ram((ttbr0 & ~0x3FFF) + ((va >> 20) << 2))
    if l1 & 3 == 2:
        return (l1 & 0xFFF00000) | (va & 0xFFFFF) if not l1 & (1 << 18) else (l1 & 0xFF000000) | (va & 0xFFFFFF)
    if l1 & 3 == 1:
        l2 = ram((l1 & ~0x3FF) + (((va >> 12) & 0xFF) << 2))
        if l2 & 2:
            return (l2 & ~0xFFF) | (va & 0xFFF)
        if l2 & 3 == 1:
            return (l2 & 0xFFFF0000) | (va & 0xFFFF)
    return None


def kick(mdp):
    wr(mdp, INTR_CLEAR, OV0_DONE)
    time.sleep(0.005)
    wr(mdp, OV0_START, 0)
    t0 = time.time()
    while time.time() - t0 < 0.5:
        if rd(mdp, INTR_STATUS) & OV0_DONE:
            return "done after %.1f ms" % ((time.time() - t0) * 1000)
    return "NOT done after 500 ms (status %#x)" % rd(mdp, INTR_STATUS)


def quiet(cc):
    return not (rd(cc, AHB_EN) >> 10) & 1 and not rd(cc, DSI1_BYTE_CC) & 1


def main():
    libc.ThreadCtl(14, None)            # _NTO_TCTL_IO
    cc, dsi = phys_map(MMSS_CC, 4096), phys_map(DSI1, 4096)
    mdp = phys_map(MDP, RGB1 + 4096)
    smmu = phys_map(SMMU_MDP0, 4096, PROT_READ | PROT_NOCACHE)

    t0, since = time.time(), None
    while time.time() - t0 < 60:
        if quiet(cc):
            since = since or time.time()
            if time.time() - since >= 1.0:
                break
        else:
            since = None
    else:
        print("BB10 never left the display quiet for 1 s: nothing done")
        return 1
    print("display quiet after %.1f s" % (time.time() - t0))
    if not (rd(cc, MDP_GFS) >> 8) & 1:
        print("MDP power switch off: nothing done")
        return 1

    ch = Changes()
    try:
        ch.setbits("AHB_EN", cc, AHB_EN, (1 << 9) | (1 << 10) | (1 << 15) | (1 << 18))
        ch.setbits("MAXI_EN", cc, MAXI_EN, 1 << 23)
        ch.setbits("MDP_CC", cc, MDP_CC, 0x25)
        ch.setbits("MISC_CC", cc, MISC_CC, 0x40)
        time.sleep(0.001)
        ver = rd(mdp, 0)
        print("MDP clocks on, version register %#x" % ver)
        if ver != 0x04030303:
            print("MDP does not answer as expected: undoing")
            return 1

        buf, size = rd(mdp, RGB1 + 0x10), rd(mdp, RGB1 + 0x00)
        w, h, stride = size & 0xFFFF, size >> 16, rd(mdp, RGB1 + 0x40) & 0xFFFF
        fmt, unpack = rd(mdp, RGB1 + 0x50), rd(mdp, RGB1 + 0x54)
        print("RGB1: buffer %#x, %dx%d, stride %d, format %#x, unpack %#x" % (buf, w, h, stride, fmt, unpack))
        if (w, h, fmt, unpack) != (720, 720, 0x267FF, 0x03020001) or stride < 2880:
            print("not the layout seen before: undoing")
            return 1
        sctlr, ttbr0, ttbcr = rd(smmu, 0x000), rd(smmu, 0x010), rd(smmu, 0x018)
        length = stride * h
        if sctlr & 1:
            if ttbcr & 7:
                print("SMMU TTBCR %#x not handled: undoing" % ttbcr)
                return 1
            pa = walk(ttbr0, buf)
            for off in range(4096, length, 4096):
                if walk(ttbr0, buf + off) != pa + off:
                    print("buffer not contiguous at +%#x: undoing" % off)
                    return 1
        else:
            pa = buf
        print("buffer physical %#x, %d bytes" % (pa, length))
        if not 0x80000000 <= pa < 0x100000000 - length:
            print("not in RAM: undoing")
            return 1

        status = rd(dsi, PLL_STATUS)
        print("DSI PLL control 0 %#x, status %#x" % (rd(dsi, PLL_CTRL0), status))
        if not status & 1:
            for i, v in enumerate(PLL_VALUES):
                ch.write("PLL_CTRL_%d" % (i + 1), dsi, PLL_CTRL0 + 4 * (i + 1), v)
            ch.write("PLL_CTRL_0", dsi, PLL_CTRL0, 1)
            t = time.time()
            while not rd(dsi, PLL_STATUS) & 1 and time.time() - t < 0.05:
                pass
            ok = rd(dsi, PLL_STATUS) & 1
            print("DSI PLL %s after %.2f ms" % ("ready" if ok else "NOT ready", (time.time() - t) * 1000))
            if not ok:
                print("undoing")
                return 1
        ch.setbits("DSI_PIX_CC", cc, DSI_PIX_CC, 0x25)
        ch.setbits("DSI_CC", cc, DSI_CC, 0x05)
        ch.setbits("DSI1_BYTE_CC", cc, DSI1_BYTE_CC, 0x05)
        ch.setbits("DSI1_ESC_CC", cc, DSI1_ESC_CC, 0x05)
        time.sleep(0.001)

        fb = phys_map(pa, length)
        try:
            saved = ctypes.string_at(fb, length)
            pic = bytearray(saved)
            for y in range(h):
                o = y * stride
                pic[o:o + w * 4] = BANDS[y * 4 // h] * w
            ctypes.memmove(fb, bytes(pic), length)
            time.sleep(0.01)
            print("bands drawn, overlay 0: %s" % kick(mdp))
            time.sleep(8)
            ctypes.memmove(fb, saved, length)
            time.sleep(0.01)
            print("picture restored, overlay 0: %s" % kick(mdp))
        finally:
            libc.munmap(fb, length)
        return 0
    finally:
        print("undoing %d register writes" % len(ch.log))
        ch.undo()
        for p, n in ((cc, 4096), (dsi, 4096), (mdp, RGB1 + 4096), (smmu, 4096)):
            libc.munmap(p, n)


if __name__ == "__main__":
    sys.exit(main())
