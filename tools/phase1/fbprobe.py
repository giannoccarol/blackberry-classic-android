# -*- coding: utf-8 -*-
"""
fbprobe.py - where BB10 keeps the picture it shows: MDP4 pipes, overlay, DMA_P and the DSI
controller. Read-only.

    on -u 100:132 -A io,allow,nonroot -A mem_phys,allow,nonroot -e PYTHONHOME=/usr \\
        /base/usr/bin/python3.2 /accounts/devuser/fbprobe.py

MDP and DSI are only read while their clocks and power are on. A first version read MDP
blindly with the screen on and got 0x00004000 from every register: BB10 switches the block
off between frames. So this script watches the multimedia clock controller (MMSS_CC, always
on) for up to 120 s, and reads MDP in the moment its AHB clock, core clock and power switch
are all on, then checks they were still on afterwards. Same for the DSI controller and its
AHB clocks. tools/phase1/fbprobe.sh also checks in the system log that the screen is on.

Addresses: BB10's own HWIO table (libhwio_asic_8960.so: MMSS_CC 0x04000000, MIPI_DSI_1
0x04700000, MDP 0x05100000). Register offsets and bits: the MSM8960 kernel
(arch/arm/mach-msm/clock-8960.c, footswitch-8x60.c, drivers/video/msm/mdp4*.c,
mipi_dsi_host.c, arch/arm/mach-msm/include/mach/iommu_hw-8xxx.h).

MDP fetches through its own SMMU (SMMU_MDP4_0/1 at 0x07500000/0x07600000), so pipe buffer
addresses are I/O virtual addresses. The script reads each context's SCTLR, TTBR0 and TTBCR
and walks the page tables in RAM (short-descriptor format) to find the physical pages of
the visible buffer, and whether they are contiguous. Only RAM (0x80000000 and up) is read
while walking; nothing is written.
"""

import binascii
import ctypes
import os
import sys
import time

PROT_READ, PROT_NOCACHE = 0x100, 0x800
MMSS_CC, DSI1, MDP = 0x04000000, 0x04700000, 0x05100000

CC = (("ahb_en", 0x008), ("maxi_en", 0x018), ("misc_cc", 0x058), ("dsi1_byte_cc", 0x090),
      ("mdp_cc", 0x0C0), ("dsi1_esc_cc", 0x0CC), ("mdp_ns", 0x0D0), ("mdp_gfs", 0x190),
      ("dbg_b", 0x1CC), ("dbg_c", 0x1D0), ("dbg_e", 0x1D8), ("dbg_f", 0x1DC))
MDP_PAGES = {"top": 0x00000, "ov0": 0x10000, "vg1": 0x20000, "vg2": 0x30000,
             "rgb1": 0x40000, "rgb2": 0x50000, "dma_p": 0x90000, "dsi_video": 0xE0000}
PIPE_REGS = (0x00, 0x04, 0x08, 0x0C, 0x10, 0x40, 0x50, 0x54)
SMMUS = (("SMMU_MDP4_0", 0x07500000), ("SMMU_MDP4_1", 0x07600000))
SCTLR, TTBR0, TTBCR = 0x000, 0x010, 0x018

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


def rd(p, off):
    return ctypes.c_uint32.from_address(p + off).value


def bit(v, n):
    return (v >> n) & 1


def clocks(cc):
    return dict((name, rd(cc, off)) for name, off in CC)


def mdp_on(c):
    # mdp_p_clk (AHB_EN bit 10), mdp_clk (MDP_CC bit 0), MDP power switch (GFS_CTL bit 8)
    return bit(c["ahb_en"], 10) and bit(c["mdp_cc"], 0) and bit(c["mdp_gfs"], 8)


def dsi_on(c):
    # dsi1_m_p_clk and dsi1_s_p_clk (AHB_EN bits 9 and 18)
    return bit(c["ahb_en"], 9) and bit(c["ahb_en"], 18)


def smmu_on(c):
    # smmu_p_clk (AHB_EN bit 15) and mdp_axi_clk (MAXI_EN bit 23)
    return bit(c["ahb_en"], 15) and bit(c["maxi_en"], 23)


class PhysRAM(object):
    """32-bit reads of physical RAM, one cached mapping per page; refuses non-RAM addresses."""

    def __init__(self):
        self.pages = {}

    def rd(self, addr):
        if not 0x80000000 <= addr <= 0xFFFFFFFC:
            raise ValueError("not RAM: %#x" % addr)
        page = addr & ~0xFFF
        if page not in self.pages:
            self.pages[page] = phys_map(page, 4096, PROT_READ | PROT_NOCACHE)
        return rd(self.pages[page], addr & 0xFFF)

    def close(self):
        for p in self.pages.values():
            libc.munmap(p, 4096)


def walk(ram, ttbr0, ttbcr, va):
    """Short-descriptor translation of va through TTBR0; None if not mapped."""
    n = ttbcr & 7
    if n and va >> (32 - n):
        return None
    l1 = ram.rd((ttbr0 & ~((1 << (14 - n)) - 1)) + ((va >> 20) << 2))
    if l1 & 3 == 2:
        if l1 & (1 << 18):
            return (l1 & 0xFF000000) | (va & 0xFFFFFF)
        return (l1 & 0xFFF00000) | (va & 0xFFFFF)
    if l1 & 3 == 1:
        l2 = ram.rd((l1 & ~0x3FF) + (((va >> 12) & 0xFF) << 2))
        if l2 & 2:
            return (l2 & ~0xFFF) | (va & 0xFFF)
        if l2 & 3 == 1:
            return (l2 & 0xFFFF0000) | (va & 0xFFFF)
    return None


def smmu_report(cc, iova, length):
    print("buffer %#010x, %d bytes: through the MDP SMMUs" % (iova, length))
    ram = PhysRAM()
    try:
        for name, base in SMMUS:
            m = phys_map(base, 0x2000)
            try:
                for ctx in (0, 1):
                    if not smmu_on(clocks(cc)):
                        print("  %s: SMMU clocks off, not read" % name)
                        return
                    o = ctx << 12
                    sctlr, ttbr0, ttbcr = rd(m, o + SCTLR), rd(m, o + TTBR0), rd(m, o + TTBCR)
                    print("  %s ctx%d: SCTLR %#010x TTBR0 %#010x TTBCR %#x" % (name, ctx, sctlr, ttbr0, ttbcr))
                    if not sctlr & 1:
                        continue
                    try:
                        runs = []
                        for off in range(0, length, 4096):
                            pa = walk(ram, ttbr0, ttbcr, iova + off)
                            if pa is None:
                                runs.append(None)
                                break
                            if runs and runs[-1] and runs[-1][0] + runs[-1][1] == pa:
                                runs[-1][1] += 4096
                            else:
                                runs.append([pa, 4096])
                    except ValueError as e:
                        print("    walk stopped: %s" % e)
                        continue
                    if None in runs:
                        print("    not mapped at %#010x" % (iova + 4096 * (len(runs) - 1)))
                        continue
                    print("    %d physical runs: %s%s" % (len(runs), ", ".join(
                        "%#010x+%#x" % (a, l) for a, l in runs[:8]), " ..." if len(runs) > 8 else ""))
            finally:
                libc.munmap(m, 0x2000)
    finally:
        ram.close()


def wh(v):
    return "%dx%d" % (v & 0xFFFF, v >> 16)


def read_mdp(pages):
    r = {"top": dict((o, rd(pages["top"], o)) for o in (0x00, 0x04, 0x08, 0x0C, 0x10, 0x18, 0x38, 0x50, 0x54))}
    r["ov0"] = dict((o, rd(pages["ov0"], o)) for o in (0x00, 0x04, 0x08, 0x0C, 0x10))
    for name in ("vg1", "vg2", "rgb1", "rgb2"):
        r[name] = dict((o, rd(pages[name], o)) for o in PIPE_REGS)
    r["dma_p"] = dict((o, rd(pages["dma_p"], o)) for o in (0x00, 0x04, 0x08, 0x0C, 0x10))
    r["dsi_video"] = dict((o, rd(pages["dsi_video"], o)) for o in (0x00, 0x04, 0x08))
    return r


def print_mdp(r):
    t = r["top"]
    print("MDP top: " + " ".join("+%#x=%#010x" % (o, t[o]) for o in sorted(t)))
    sel = t[0x38]
    print("  DISP_INTF_SEL %#x: primary %s" % (sel, "DSI command mode" if sel & 0x80 else
                                              "DSI video mode" if sel & 0x40 else "other (%d)" % (sel & 3)))
    ov = r["ov0"]
    print("overlay0: cfg %#x size %s base %#010x stride %d +0x10 %#x"
          % (ov[0x00], wh(ov[0x04]), ov[0x08], ov[0x0C], ov[0x10]))
    for name in ("vg1", "vg2", "rgb1", "rgb2"):
        p = r[name]
        print("%-5s src %s at %s, dst %s at %s, buf %#010x, stride %d, format %#010x, unpack %#010x"
              % (name, wh(p[0x00]), wh(p[0x04]), wh(p[0x08]), wh(p[0x0C]), p[0x10], p[0x40] & 0xFFFF,
                 p[0x50], p[0x54]))
        buf = p[0x10]
        if 0x80000000 <= buf < 0x100000000 - 8192:
            m = phys_map(buf & ~0xFFF, 8192, PROT_READ)
            print("      first bytes: %s" % binascii.hexlify(ctypes.string_at(m + (buf & 0xFFF), 32)).decode())
            libc.munmap(m, 8192)
    d = r["dma_p"]
    print("dma_p: cfg %#010x size %s buf %#010x stride %d out %s"
          % (d[0x00], wh(d[0x04]), d[0x08], d[0x0C], wh(d[0x10])))
    v = r["dsi_video"]
    print("mdp dsi video: en %#x hsync %#010x vsync %#010x" % (v[0x00], v[0x04], v[0x08]))


def main():
    libc.ThreadCtl(14, None)            # _NTO_TCTL_IO
    cc = phys_map(MMSS_CC, 4096)
    dsi = phys_map(DSI1, 4096)
    pages = dict((n, phys_map(MDP + off, 4096)) for n, off in MDP_PAGES.items())

    first = clocks(cc)
    print("MMSS_CC: " + " ".join("%s=%#010x" % (n, first[n]) for n, _ in CC))
    samples = mdp_seen = dsi_seen = 0
    mdp = dsi_regs = None
    end = time.time() + 120.0
    while time.time() < end and (mdp is None or dsi_regs is None):
        c = clocks(cc)
        samples += 1
        if mdp_on(c):
            mdp_seen += 1
            if mdp is None:
                r = read_mdp(pages)
                if mdp_on(clocks(cc)):
                    mdp = (r, c)
        if dsi_on(c):
            dsi_seen += 1
            if dsi_regs is None:
                r = dict((o, rd(dsi, o)) for o in range(0, 0x48, 4))
                if dsi_on(clocks(cc)):
                    dsi_regs = r
    print("samples %d: MDP on in %d, DSI AHB on in %d" % (samples, mdp_seen, dsi_seen))

    if dsi_regs:
        print("DSI1: " + " ".join("+%#04x=%#010x" % (o, dsi_regs[o]) for o in sorted(dsi_regs)))
        ctrl = dsi_regs[0]
        print("  DSI_CTRL %#x: enabled %d, video mode %d, command mode %d"
              % (ctrl, bit(ctrl, 0), bit(ctrl, 1), bit(ctrl, 2)))
    else:
        print("DSI1: clocks never on, not read")
    if mdp:
        r, c = mdp
        print("MMSS_CC at the MDP read: " + " ".join("%s=%#010x" % (n, c[n]) for n, _ in CC))
        print_mdp(r)
        for name in ("vg1", "vg2", "rgb1", "rgb2"):
            p = r[name]
            buf, h, stride = p[0x10], p[0x00] >> 16, p[0x40] & 0xFFFF
            if 0 < buf < 0x80000000 and h and stride:
                print("%s:" % name)
                smmu_report(cc, buf, stride * h)
    else:
        print("MDP: never on, not read (try again while something moves on the screen)")

    for p in list(pages.values()) + [cc, dsi]:
        libc.munmap(p, 4096)
    return 0


if __name__ == "__main__":
    sys.exit(main())
