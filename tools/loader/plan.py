# -*- coding: utf-8 -*-
"""
plan.py - everything the loader computes before it touches the phone: where the kernel,
initramfs and ATAGS go, which RAM Linux gets, our first-level page table, and the parameter
block that takeover.S reads. Pure functions, no I/O: run on the PC by test_plan.py and on
the phone (Python 3.2) by loader.py.

Memory plan (physical addresses; RAM map in docs/hardware/ram-map.md):

    0x80200100  ATAGS (PHYS_OFFSET 0x80200000 + 0x100)
    0x80208000  kernel, decompressed there by the zImage (up to about 0x8123c2d0 today;
                0x80208000-0x81400000 is kept free)
    0x82000000  zImage, copied there and started there
    0x83000000  initramfs (up to the end of the first RAM bank, 0x86400000)
    0x8f000000  framebuffer for simplefb (removed from Linux RAM by the board file)
    0xbfe00000  progress word, meant to survive a warm reset: in BB10's preserved memory
                (not given to Linux), inside a 1984 KiB block BB10 leaves zero
                (0xbfd06000-0xbfef6000, tools/loader/pmemscan.py); optional

Linux gets the RAM QNX used (boot image, QNX RAM), minus the carve-outs that stay in use
(modem, audio DSP, TrustZone, modem file system cache, reset info and preserved memory)
and an unknown block (0x86433000-0x883fffff), and minus our work area: core 1 stays
parked in its code.

Work area (one physically contiguous allocation, table 16 KiB aligned):
    +0x0000  first-level table, 4096 sections
    +0x4000  parameter block (0x200 bytes)
    +0x4200  ATAGS (copied to 0x80200100 by takeover.S)
    +0x5000  takeover code
"""

import array
import struct
import sys

MACH_CLASSIC = 3396
PHYS_OFFSET = 0x80200000
ATAGS_PA = PHYS_OFFSET + 0x100
KERNEL_RANGE = (0x80208000, 0x81400000)
ZIMAGE_PA = 0x82000000
INITRD_PA = 0x83000000
FB_PA, FB_SIZE = 0x8F000000, 0x206000
CRUMB_PA = 0xBFE00000
GICD_PA, GICC_PA = 0x02000000, 0x02002000
PSHOLD_PA = 0x00800820   # TLMM PSHOLD_CTL_SU: writing 0 resets the phone (msm_restart)
WDT0_PA = 0x0208A038      # apps watchdog of core 0: RST +0 (write 1 to kick), EN +8, BARK +0x14,
WDT0_RST_PA = WDT0_PA     # BITE +0x24. Bites 55 s after the last kick; BB10 kicks it from its
                          # bark interrupt, which stops with QNX.
CLOCK_IRQ = 18          # QNX's clock interrupt, core 0 only
PARK_IRQ = 47           # PM8018_SEC_IRQ_106: free on the Classic
PARK_TIMEOUT = 50000000  # loop turns waiting for core 1 (about a second or two)
DEFAULT_CMDLINE = ("console=tty0 classicfb=0x8f000000,720x720,2944,a8r8g8b8,mdp "
                   "maxcpus=1 loglevel=8 ignore_loglevel rdinit=/init")

# RAM given to Linux, before taking out the work area: [start, end)
LINUX_RAM = (
    (0x80200000, 0x86400000),   # boot pages, QNX boot image, QNX RAM
    (0x8EC00000, 0x8F700000),   # QNX RAM between audio DSP and TrustZone (framebuffer)
    (0x8F800000, 0x8FB00000),   # QNX RAM between TrustZone and the modem FS cache
    (0x8FE00000, 0xBF1F6000),   # QNX RAM up to reset info and preserved memory
    (0xC0000000, 0xFFFFF000),   # upper GiB (last page left out: 32-bit size limit)
)
MAX_BANKS = 8           # CONFIG_ARM_NR_BANKS

# work area layout
WA_TABLE, WA_PARAM, WA_ATAGS, WA_CODE = 0x0000, 0x4000, 0x4200, 0x5000
WA_ATAGS_MAX = WA_CODE - WA_ATAGS

# parameter block, keep in sync with takeover.S (checked by test_plan.py)
P = dict(MAGIC=0x000, VERSION=0x004, GO=0x008, PROGRESS=0x00c, PARKED=0x010,
         RELEASE=0x014, PARAM_PA=0x018, TABLE_PA=0x01c, CODE_PA=0x020, CODE_VA=0x024,
         GICD_VA=0x028, CLOCK_IRQ=0x02c, ENTRY=0x030, MACH=0x034, ATAGS=0x038,
         CRUMB_PA=0x03c, GICD=0x040, GICC=0x044, IRQ1=0x048, TIMEOUT=0x04c,
         NRANGE=0x050, RANGE=0x054, NCOPY=0x094, COPY=0x098, NWRITE=0x118, WRITE=0x11c,
         RESET_AT=0x15c, PSHOLD=0x160, WDT0=0x164, FB=0x168, END=0x16c)
PARAM_SIZE = 0x200
MAGIC = 0x444C4C43
VERSION = 1
MAX_RANGES = MAX_COPIES = MAX_WRITES = 8

# section descriptors (short-descriptor format, TEX remap off)
SECTION = 0x2
AP_RW = 0x3 << 10
TEX1 = 0x1 << 12
SHAREABLE = 1 << 16
XN = 1 << 4
BUFFERABLE = 1 << 2
NORMAL_NC = SECTION | AP_RW | TEX1 | SHAREABLE       # Normal, non-cacheable, shareable
DEVICE = SECTION | AP_RW | BUFFERABLE | XN           # shareable Device, never executed

ATAG_CORE, ATAG_MEM, ATAG_INITRD2, ATAG_CMDLINE = 0x54410001, 0x54410002, 0x54420005, 0x54410009


class PlanError(Exception):
    pass


def align_up(v, a):
    return (v + a - 1) & ~(a - 1)


def overlaps(a, b):
    """[start, end) ranges."""
    return a[0] < b[1] and b[0] < a[1]


def sum32(data):
    """Sum of little-endian 32-bit words, as takeover.S computes it; data length a
    multiple of 4. (array uses native order: little-endian on the phone and on x86.)"""
    if len(data) % 4:
        raise PlanError("sum32 needs a multiple of 4 bytes")
    words = array.array("I")
    if words.itemsize != 4 or sys.byteorder != "little":
        raise PlanError("sum32 needs 4-byte little-endian unsigned ints")
    words.frombytes(bytes(data))
    return sum(words) & 0xFFFFFFFF


def pad4(data):
    return data + b"\0" * (align_up(len(data), 4) - len(data))


def banks(holes):
    """Linux RAM banks [(start, size)] with the given [start, end) holes taken out."""
    out = []
    for start, end in LINUX_RAM:
        pieces = [(start, end)]
        for h0, h1 in holes:
            h0, h1 = h0 & ~0xFFF, align_up(h1, 0x1000)
            nxt = []
            for p0, p1 in pieces:
                if not overlaps((p0, p1), (h0, h1)):
                    nxt.append((p0, p1))
                    continue
                if p0 < h0:
                    nxt.append((p0, h0))
                if h1 < p1:
                    nxt.append((h1, p1))
            pieces = nxt
        out.extend((p0, p1 - p0) for p0, p1 in pieces if p1 > p0)
    if len(out) > MAX_BANKS:
        raise PlanError("%d RAM banks, the kernel takes %d" % (len(out), MAX_BANKS))
    return out


def atags(mem_banks, initrd_size, cmdline):
    tags = struct.pack("<5I", 5, ATAG_CORE, 0, 0x1000, 0)
    for start, size in mem_banks:
        tags += struct.pack("<4I", 4, ATAG_MEM, size, start)
    if initrd_size:
        tags += struct.pack("<4I", 4, ATAG_INITRD2, INITRD_PA, initrd_size)
    c = cmdline.encode("ascii") + b"\0"
    c = pad4(c)
    tags += struct.pack("<2I", 2 + len(c) // 4, ATAG_CMDLINE) + c
    tags += struct.pack("<2I", 0, 0)
    if len(tags) > WA_ATAGS_MAX:
        raise PlanError("ATAGS too long: %d bytes" % len(tags))
    return tags


def first_level_table(code_va, code_pa, code_size):
    """4096 section descriptors: RAM 1:1 Normal non-cacheable, the rest 1:1 Device, and
    the sections holding the code at code_va mapped to code_pa (same offset in the MiB)."""
    if (code_va ^ code_pa) & 0xFFFFF:
        raise PlanError("code va %#x and pa %#x differ inside their MiB" % (code_va, code_pa))
    if code_va >= 0x80000000:
        raise PlanError("code va %#x inside the RAM 1:1 range" % code_va)
    entries = []
    for i in range(4096):
        base = i << 20
        entries.append(base | (NORMAL_NC if base >= 0x80000000 else DEVICE))
    for sec in range(code_va >> 20, ((code_va + code_size - 1) >> 20) + 1):
        if sec == GICD_PA >> 20:
            raise PlanError("code va %#x shares a MiB with the GIC" % code_va)
        pa_sec = (code_pa >> 20) + (sec - (code_va >> 20))
        entries[sec] = (pa_sec << 20) | NORMAL_NC
    return struct.pack("<4096I", *entries)


def param_block(wa_pa, code_va, gicd_va, ranges, copies, writes, crumb_pa=CRUMB_PA, reset_at=0,
                entry=ZIMAGE_PA, fb=0):
    """ranges: [(pa, len)]; copies: [(src_pa, dst_pa, data)] (data padded to 4 for sums);
    writes: [(pa, value)]; reset_at: progress value (PROGRESS) at which takeover.S resets
    the phone through PS_HOLD, 0 for never."""
    if reset_at and reset_at not in PROGRESS:
        raise PlanError("reset_at %#x is not a progress value" % reset_at)
    if len(ranges) > MAX_RANGES or len(copies) > MAX_COPIES or len(writes) > MAX_WRITES:
        raise PlanError("too many ranges, copies or writes")
    b = bytearray(PARAM_SIZE)

    def put(off, *vals):
        struct.pack_into("<%dI" % len(vals), b, off, *vals)
    put(P["MAGIC"], MAGIC, VERSION, 0, 0, 0, 0)          # magic, version, go, progress, parked, release
    put(P["PARAM_PA"], wa_pa + WA_PARAM, wa_pa + WA_TABLE, wa_pa + WA_CODE, code_va,
        gicd_va, CLOCK_IRQ, entry, MACH_CLASSIC, ATAGS_PA, crumb_pa,
        GICD_PA, GICC_PA, PARK_IRQ, PARK_TIMEOUT)
    put(P["NRANGE"], len(ranges))
    for i, (pa, ln) in enumerate(ranges):
        put(P["RANGE"] + 8 * i, pa, ln)
    put(P["NCOPY"], len(copies))
    for i, (src, dst, data) in enumerate(copies):
        if not data or len(data) % 4:
            raise PlanError("copy %d: empty or not a multiple of 4" % i)
        put(P["COPY"] + 16 * i, src, dst, len(data), sum32(data))
    put(P["NWRITE"], len(writes))
    for i, (pa, val) in enumerate(writes):
        put(P["WRITE"] + 8 * i, pa, val)
    put(P["RESET_AT"], reset_at, PSHOLD_PA, WDT0_PA, fb)
    return bytes(b)


def check_layout(wa, staging, copies):
    """wa: [start, end) of the work area; staging: {name: [start, end)} of the source
    buffers; copies: [(name, dst_start, length)]. Raises PlanError on any overlap that
    would break the takeover or Linux."""
    dsts = [(n, (d, d + ln)) for n, d, ln in copies]
    fixed = [("kernel", KERNEL_RANGE), ("framebuffer", (FB_PA, FB_PA + FB_SIZE)),
             ("progress word", (CRUMB_PA & ~0xFFF, (CRUMB_PA & ~0xFFF) + 0x1000))]
    for n, r in dsts:
        if r[1] > LINUX_RAM[0][1] and r[0] < LINUX_RAM[0][1]:
            raise PlanError("%s %#x-%#x runs past the first RAM bank" % (n, r[0], r[1]))
        for n2, r2 in dsts + fixed:
            if n == "Image" and n2 == "kernel":
                continue                # the uncompressed kernel goes to the kernel's place
            if n2 != n and overlaps(r, r2):
                raise PlanError("%s destination overlaps %s" % (n, n2))
        if overlaps(r, wa):
            raise PlanError("%s destination overlaps the work area" % n)
        for sn, sr in staging.items():
            if overlaps(r, sr):
                raise PlanError("%s destination overlaps the %s buffer" % (n, sn))
    for n2, r2 in fixed[:2]:
        if overlaps(wa, r2):
            raise PlanError("work area overlaps the %s" % n2)


# progress words written by takeover.S (P_PROGRESS, and the optional CRUMB_PA)
PROGRESS = {
    0x100: "core 0 in the clock handler (next: GIC 47 to core 1, page table switch)",
    0x101: "core 0 on our page table, at its physical address",
    0x102: "core 0 dropped the cache lines of our buffers",
    0x103: "core 1 parked",
    0x104: "clock interrupt completed, GIC distributor off",
    0x105: "core 0 caches cleaned (L1, L2)",
    0x106: "core 0 MMU and caches off",
    0x107: "register writes done",
    0x108: "copies done, sums right",
    0x109: "caches invalidated, jumping to the kernel",
    0x110: "test picture: MDP clocks on",
    0x111: "test picture: DSI PLL ready, DSI clocks on",
    0x112: "test picture: MDP SMMU in bypass",
    0x113: "test picture: drawn, overlay 0 started",
    0x114: "test picture: overlay 0 done",
    0xE01: "ERROR: core 1 did not park in time",
    0xE02: "ERROR: a copy does not match its sum",
    0xE03: "ERROR: test picture: MDP power switch off",
    0xE04: "ERROR: test picture: DSI PLL not ready",
    0xE05: "ERROR: test picture: overlay 0 not done",
}
PARKED = {0: "not entered", 1: "core 1 in its handler", 2: "core 1 on our page table",
          3: "core 1 parked"}


def describe(mem_banks):
    return ", ".join("%#010x+%#x" % b for b in mem_banks)
