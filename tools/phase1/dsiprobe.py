# -*- coding: utf-8 -*-
"""
dsiprobe.py - what BB10 keeps on and off in the display path, with the picture still and
while it changes: multimedia clocks, DSI controller, DSI PLL and PHY, MDP interrupt and
panel sync (TE) registers. Read-only.

    tools/phase1/screen-on-run.sh tools/phase1/dsiprobe.py

For up to 120 s the script samples the multimedia clock controller (MMSS_CC, always
readable) and counts its distinct states. The DSI registers are read in the moment DSI's
register clocks are on, once with the DSI link clocks off and once with them on; MDP's
registers once while its clocks and power switch are on (see fbprobe.py for why). Each read
is kept only if the clocks were still on afterwards. Trigger and reset registers are not
read. Leave the picture still for a while, then make it move.

Addresses from BB10's HWIO table; offsets and bits from the MSM8960 kernel
(arch/arm/mach-msm/clock-8960.c, drivers/video/msm/msm_dss_io_8960.c, mipi_dsi_host.c,
mdp4_overlay_dsi_cmd.c, mdp.h, mdp4.h).
"""

import ctypes
import os
import sys
import time

PROT_READ, PROT_NOCACHE = 0x100, 0x800
MMSS_CC, DSI1, MDP = 0x04000000, 0x04700000, 0x05100000

CC = (("ahb_en", 0x008), ("maxi_en", 0x018), ("dsi_cc", 0x04C), ("dsi_md", 0x050),
      ("dsi_ns", 0x054), ("misc_cc", 0x058), ("dsi1_byte_cc", 0x090), ("dsi1_byte_ns", 0x0B0),
      ("mdp_cc", 0x0C0), ("mdp_md0", 0x0C4), ("mdp_md1", 0x0C8), ("dsi1_esc_cc", 0x0CC),
      ("mdp_ns", 0x0D0), ("dsi1_esc_ns", 0x11C), ("dsi_pix_cc", 0x130), ("dsi_pix_md", 0x134),
      ("dsi_pix_ns", 0x138), ("mdp_gfs", 0x190))

DSI_REGS = (list(range(0x000, 0x048, 4)) + [0x080, 0x084, 0x088, 0x0AC, 0x108, 0x10C, 0x118, 0x11C]
            + list(range(0x200, 0x250, 4)) + [0x280]                 # PLL ctrl 0-19, PLL status
            + [0x300, 0x304, 0x400, 0x404, 0x408]                    # lane 0 and clock lane cfg
            + list(range(0x440, 0x48C, 4)) + [0x4B0]                 # timing, ctrl, strength, LDO
            + list(range(0x500, 0x514, 4)) + [0x550])                # regulator, calibration status
MDP_REGS = (0x0000, 0x0008, 0x0018, 0x0038, 0x0050, 0x0054, 0x0128,
            0x0200, 0x0204, 0x0208, 0x020C, 0x0210, 0x0214, 0x0218, 0x021C)
DSI_NAMES = {0x000: "CTRL", 0x080: "TRIG_CTRL", 0x0AC: "DLANE_SWAP", 0x10C: "INTR_CTRL",
         0x118: "CLK_CTRL", 0x200: "PLL_CTRL_0", 0x214: "PLL_CTRL_5", 0x280: "PLL_STATUS",
             0x470: "PHY_CTRL_0", 0x4B0: "LDO_CNTRL", 0x500: "REGULATOR_0", 0x550: "CAL_STATUS"}
MDP_NAMES = {0x038: "DISP_INTF_SEL", 0x050: "INTR_ENABLE", 0x054: "INTR_STATUS", 0x20C: "TEAR_EN"}

libc = ctypes.CDLL("libc.so.3", use_errno=True)
libc.mmap_device_memory.restype = ctypes.c_void_p
libc.mmap_device_memory.argtypes = [ctypes.c_void_p, ctypes.c_size_t, ctypes.c_int, ctypes.c_int, ctypes.c_uint64]
libc.munmap.argtypes = [ctypes.c_void_p, ctypes.c_size_t]
libc.ThreadCtl.argtypes = [ctypes.c_int, ctypes.c_void_p]
MAP_FAILED = ctypes.c_void_p(-1).value


def phys_map(addr, length):
    p = libc.mmap_device_memory(None, length, PROT_READ | PROT_NOCACHE, 0, addr)
    if p in (None, MAP_FAILED):
        raise OSError("mmap_device_memory(%#x): %s" % (addr, os.strerror(ctypes.get_errno())))
    return p


def rd(p, off):
    return ctypes.c_uint32.from_address(p + off).value


def bit(v, n):
    return (v >> n) & 1


def clocks(cc):
    return tuple(rd(cc, off) for _, off in CC)


def cdict(c):
    return dict(zip([n for n, _ in CC], c))


def mdp_on(c):
    d = cdict(c)
    return bit(d["ahb_en"], 10) and bit(d["mdp_cc"], 0) and bit(d["mdp_gfs"], 8)


def dsi_on(c):
    d = cdict(c)
    return bit(d["ahb_en"], 9) and bit(d["ahb_en"], 18)


def link_on(c):
    return bit(cdict(c)["dsi1_byte_cc"], 0)


def fmt_cc(c):
    return " ".join("%s=%#x" % (n, v) for (n, _), v in zip(CC, c))


def fmt_regs(r, names):
    out, line = [], []
    for o in sorted(r):
        line.append("%s+%#05x=%#010x" % (names[o] + " " if o in names else "", o, r[o]))
        if len(line) == 4:
            out.append("    " + "  ".join(line))
            line = []
    if line:
        out.append("    " + "  ".join(line))
    return "\n".join(out)


def main():
    libc.ThreadCtl(14, None)            # _NTO_TCTL_IO
    cc, dsi, mdp = phys_map(MMSS_CC, 4096), phys_map(DSI1, 4096), phys_map(MDP, 4096)
    states = {}
    dsi_snap = {}                       # link on/off -> (clocks, regs)
    mdp_snap = None
    start = time.time()
    samples = 0
    while True:
        now = time.time() - start
        if now > 120 or (now > 20 and len(dsi_snap) == 2 and mdp_snap):
            break
        c = clocks(cc)
        samples += 1
        states[c] = states.get(c, 0) + 1
        if dsi_on(c) and link_on(c) not in dsi_snap:
            r = dict((o, rd(dsi, o)) for o in DSI_REGS)
            c2 = clocks(cc)
            if dsi_on(c2) and link_on(c2) == link_on(c):
                dsi_snap[link_on(c)] = (c, r, now)
        if mdp_snap is None and mdp_on(c):
            r = dict((o, rd(mdp, o)) for o in MDP_REGS)
            if mdp_on(clocks(cc)):
                mdp_snap = (c, r, now)

    print("samples %d in %.1f s, %d distinct MMSS_CC states" % (samples, time.time() - start, len(states)))
    for c, n in sorted(states.items(), key=lambda x: -x[1])[:12]:
        print("  %6d x  MDP %s, DSI regs %s, DSI link %s" % (n, "on " if mdp_on(c) else "off",
              "on " if dsi_on(c) else "off", "on" if link_on(c) else "off"))
        print("      " + fmt_cc(c))
    for link in (0, 1):
        if link in dsi_snap:
            c, r, t = dsi_snap[link]
            print("DSI with link clocks %s (at %.1f s):" % ("on" if link else "off", t))
            print(fmt_regs(r, DSI_NAMES))
        else:
            print("DSI with link clocks %s: not caught" % ("on" if link else "off"))
    if mdp_snap:
        c, r, t = mdp_snap
        print("MDP (at %.1f s):" % t)
        print(fmt_regs(r, MDP_NAMES))
    else:
        print("MDP: not caught")
    for p in (cc, dsi, mdp):
        libc.munmap(p, 4096)
    return 0


if __name__ == "__main__":
    sys.exit(main())
