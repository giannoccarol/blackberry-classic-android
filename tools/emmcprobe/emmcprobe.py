# -*- coding: utf-8 -*-
"""
emmcprobe.py - read-only eMMC probe for BlackBerry 10 (Python 3.2 + ctypes).

Why Python: on BB10, pathtrust stops processes started by root from running binaries
outside the trusted paths, and the system interpreter refuses -c when euid is 0.
So the trusted interpreter /base/usr/bin/python3.2 is started as devuser with the
Disk_Drivers group (132), which can open the /dev/emmc nodes for reading:

    echo 'on -u 100:132 -e PYTHONHOME=/usr /base/usr/bin/python3.2 /accounts/devuser/emmcprobe.py [-g]' \
        | /base/bin/__root

devctl commands used (numbers taken from qcc and found identical in the
devb-sdmmc-rim-msmsdcc driver of the Q20, OS 10.3.3.3216):
  DCMD_SDMMC_DEVICE_INFO   0x41081a74  FROM only, no input
  DCMD_SDMMC_CARD_REGISTER 0xc0181a78  action 0 = read; the driver rejects any other action
  DCMD_SDMMC_PART_INFO     0xc1481a7e  action 0 = read (1 would clear the counters)
  DCMD_BLK_PARTENTRY       0x40100201  FROM only, no input
  DCMD_SDMMC_WRITE_PROTECT 0xc0301a77  ONLY action 3 = CMD31 SEND_WRITE_PROT_TYPE (read),
                                       and only with -g. In the driver action 0 is CMD29 and
                                       action 1 is CMD28 (writes): every request is checked
                                       again before it is sent.

SDMMC structures from hw/dcmd_sim_sdmmc.h by QNX Software Systems (Apache License 2.0),
as copied in https://github.com/bb10root/bb10tools.
"""

import os
import sys
import struct
import ctypes

DCMD_SDMMC_DEVICE_INFO = 0x41081a74
DCMD_SDMMC_WRITE_PROTECT = 0xc0301a77
DCMD_SDMMC_CARD_REGISTER = 0xc0181a78
DCMD_SDMMC_PART_INFO = 0xc1481a7e
DCMD_BLK_PARTENTRY = 0x40100201

SZ_DEVICE_INFO = 264
SZ_WRITE_PROTECT = 48
SZ_CARD_REGISTER = 24
SZ_PART_INFO = 328
SZ_PARTENTRY = 16

CR_ACTION_READ = 0
REG_TYPE_EXT_CSD = 2
PI_ACTION_GET = 0
WP_ACTION_PROT_TYPE = 3     # CMD31, read. Never use 0 (CMD29) or 1 (CMD28).

EMMC_DIR = "/dev/emmc"
DEFAULT_DEV = "/dev/emmc/uda0"

libc = ctypes.CDLL("libc.so.3", use_errno=True)
libc.devctl.argtypes = [ctypes.c_int, ctypes.c_uint, ctypes.c_void_p, ctypes.c_size_t, ctypes.c_void_p]
libc.devctl.restype = ctypes.c_int


class Refused(Exception):
    pass


def devctl(fd, dcmd, buf):
    """Call devctl only with the allowed commands and a verified read action."""
    raw = buf.raw
    if dcmd == DCMD_SDMMC_WRITE_PROTECT:
        if len(raw) != SZ_WRITE_PROTECT or struct.unpack_from("<I", raw, 0)[0] != WP_ACTION_PROT_TYPE \
                or struct.unpack_from("<I", raw, 4)[0] != 0:
            raise Refused("WRITE_PROTECT with action or mode other than 3/0")
    elif dcmd == DCMD_SDMMC_CARD_REGISTER:
        if struct.unpack_from("<I", raw, 0)[0] != CR_ACTION_READ:
            raise Refused("CARD_REGISTER with an action other than read")
    elif dcmd == DCMD_SDMMC_PART_INFO:
        if struct.unpack_from("<I", raw, 0)[0] != PI_ACTION_GET:
            raise Refused("PART_INFO with an action other than GET")
    elif dcmd not in (DCMD_SDMMC_DEVICE_INFO, DCMD_BLK_PARTENTRY):
        raise Refused("devctl command not allowed: %#x" % dcmd)
    return libc.devctl(fd, dcmd, buf, len(raw), None)


def errstr(rc):
    return "%s (%d)" % (os.strerror(rc), rc)


def text(b):
    return "".join(chr(c) if 32 <= c < 127 else "." for c in b.split(b"\0")[0])


def device_info(fd):
    buf = ctypes.create_string_buffer(SZ_DEVICE_INFO)
    rc = devctl(fd, DCMD_SDMMC_DEVICE_INFO, buf)
    print("== DEVICE_INFO")
    if rc != 0:
        print("  devctl failed: " + errstr(rc))
        return 0
    f = struct.unpack_from("<IIII8sIIII8sIIIIQ14I", buf.raw, 0)
    (dtype, flags, mid, oid, pnm, prv, psn, month, year, vu, rca, sv, sr, sec, caps) = f[:15]
    (dtr, timing, bw, sectors, ssize, spage, native, wp_size, erase, trim, rd, wr, speed, start) = f[15:]
    # psn (the chip serial number) is read but never printed: the output is meant to be shared.
    print("  dtype=%u flags=%#x%s%s" % (dtype, flags, " [WP]" if flags & 1 else "",
                                        " [LOCKED]" if flags & 2 else ""))
    print("  mid=%#04x oid=%#06x pnm='%s' prv=%#04x date=%u/%u" % (mid, oid, text(pnm), prv, month, year))
    print("  spec=%u.%u security=%#x caps=%#x dtr=%u timing=%u bus_width=%u" % (sv, sr, sec, caps, dtr, timing, bw))
    print("  sectors=%u sector_size=%u native=%u super_page=%u start_sector=%u" % (sectors, ssize, native, spage, start))
    print("  wp_size=%u erase_size=%u trim=%u read=%u write=%u" % (wp_size, erase, trim, rd, wr))
    return sectors


def read_ext_csd(fd):
    buf = ctypes.create_string_buffer(SZ_CARD_REGISTER + 512)
    struct.pack_into("<IIII", buf, 0, CR_ACTION_READ, REG_TYPE_EXT_CSD, 0, 512)
    rc = devctl(fd, DCMD_SDMMC_CARD_REGISTER, buf)
    print("== EXT_CSD")
    if rc != 0:
        print("  devctl failed: " + errstr(rc))
        return None
    return bytearray(buf.raw[SZ_CARD_REGISTER:SZ_CARD_REGISTER + 512])


def u32(e, o):
    return e[o] | (e[o + 1] << 8) | (e[o + 2] << 16) | (e[o + 3] << 24)


def u24(e, o):
    return e[o] | (e[o + 1] << 8) | (e[o + 2] << 16)


def bits(v, names):
    return "".join(" " + n for b, n in names if v & b) or " (none)"


def decode_ext_csd(e):
    sec = u32(e, 212)
    print("  EXT_CSD_REV=%u  SEC_COUNT=%u (%.1f MiB)" % (e[192], sec, sec / 2048.0))
    print("  BOOT_SIZE_MULT=%u (%u KiB per area)  RPMB_SIZE_MULT=%u (%u KiB)" % (e[226], e[226] * 128, e[168], e[168] * 128))
    print("  ERASE_GROUP_DEF=%u  HC_ERASE_GRP_SIZE=%u (%u KiB)  HC_WP_GRP_SIZE=%u" % (e[175], e[224], e[224] * 512, e[221]))
    if e[175] & 1:
        print("  -> WP group = %u KiB (%u sectors)" % (e[221] * e[224] * 512, e[221] * e[224] * 1024))
    print("  USER_WP[171]=%#04x:%s" % (e[171], bits(e[171], [(0x01, "US_PWR_WP_EN"), (0x04, "US_PERM_WP_EN"),
                                                            (0x08, "US_PWR_WP_DIS"), (0x10, "US_PERM_WP_DIS"),
                                                            (0x40, "CD_PERM_WP_DIS"), (0x80, "PERM_PSWD_DIS")])))
    print("  BOOT_WP[173]=%#04x:%s" % (e[173], bits(e[173], [(0x01, "B_PWR_WP_EN"), (0x02, "B_PWR_WP_SEC_SEL"),
                                                            (0x04, "B_PERM_WP_EN"), (0x08, "B_PERM_WP_SEC_SEL"),
                                                            (0x10, "B_PERM_WP_DIS"), (0x40, "B_PWR_WP_DIS"),
                                                            (0x80, "B_SEC_WP_SEL")])))
    state = {0: "not protected", 1: "protected until power-off (power-on WP)",
             2: "permanently protected", 3: "reserved value"}
    for i in range(2):
        print("  BOOT_WP_STATUS area %u: %s" % (i + 1, state[(e[174] >> (2 * i)) & 3]))
    print("  PARTITION_CONFIG[179]=%#04x (boot enabled=%u, access=%u)  BOOT_CONFIG_PROT[178]=%#04x  BOOT_BUS_CONDITIONS[177]=%#04x"
          % (e[179], (e[179] >> 3) & 7, e[179] & 7, e[178], e[177]))
    print("  PARTITION_SETTING_COMPLETED[155]=%u  PARTITIONS_ATTRIBUTE[156]=%#04x  PARTITIONING_SUPPORT[160]=%#04x"
          % (e[155], e[156], e[160]))
    for i in range(4):
        m = u24(e, 143 + 3 * i)
        if m:
            print("  GP%u_SIZE_MULT=%u" % (i + 1, m))
    if u24(e, 140):
        print("  ENH_SIZE_MULT=%u ENH_START_ADDR=%u" % (u24(e, 140), u32(e, 136)))
    print("  RST_n_FUNCTION[162]=%#04x  SEC_FEATURE_SUPPORT[231]=%#04x  DEVICE_TYPE[196]=%#04x  HS_TIMING[185]=%u"
          % (e[162], e[231], e[196], e[185]))
    if e[192] >= 7:
        print("  LIFE_TIME_EST A/B=%u/%u PRE_EOL=%u" % (e[268], e[269], e[267]))
    print("  -- raw EXT_CSD --")
    for i in range(0, 512, 16):
        print("  %03u: %s" % (i, " ".join("%02x" % b for b in e[i:i + 16])))


PTYPES = ["USER", "BOOT1", "BOOT2", "RPMB", "GP1", "GP2", "GP3", "GP4"]


def node_info(path):
    try:
        fd = os.open(path, os.O_RDONLY)
    except OSError as ex:
        print("  %-48s open: %s" % (path, ex.strerror))
        return
    try:
        print("  " + path)
        buf = ctypes.create_string_buffer(SZ_PART_INFO)
        struct.pack_into("<I", buf, 0, PI_ACTION_GET)
        rc = devctl(fd, DCMD_SDMMC_PART_INFO, buf)
        if rc == 0:
            ptype, pflags, start, num, rcnt, wcnt = struct.unpack_from("<IIQQQQ", buf.raw, 8)
            flags = "".join(s for b, s in ((1, " [WP]"), (2, " [ENH]"), (4, " [VIRTUAL]")) if pflags & b)
            print("    hw: ptype=%u(%s) pflags=%#x%s start=%u num=%u (%.1f MiB) reads=%u writes=%u"
                  % (ptype, PTYPES[ptype] if ptype < 8 else "?", pflags, flags, start, num, num / 2048.0, rcnt, wcnt))
        else:
            print("    hw: PART_INFO failed: " + errstr(rc))
        buf = ctypes.create_string_buffer(SZ_PARTENTRY)
        rc = devctl(fd, DCMD_BLK_PARTENTRY, buf)
        if rc == 0:
            ostype = struct.unpack_from("<B", buf.raw, 4)[0]
            off, size = struct.unpack_from("<II", buf.raw, 8)
            print("    sw: PARTENTRY offset=%u size=%u (%.1f MiB) type=%u" % (off, size, size / 2048.0, ostype))
        else:
            print("    sw: PARTENTRY: " + errstr(rc))
    finally:
        os.close(fd)


def list_nodes():
    print("== Nodes in " + EMMC_DIR)
    for name in sorted(os.listdir(EMMC_DIR)):
        if name.startswith(".") or name.startswith("rpmb"):
            continue        # RPMB: not needed, never opened
        node_info(EMMC_DIR + "/" + name)


def scan_wp(fd, e):
    """Write-protect state of every user area group, with CMD31 (SEND_WRITE_PROT_TYPE)."""
    sec = u32(e, 212)
    print("== User area WP groups (CMD31)")
    if not (e[175] & 1) or e[221] == 0 or e[224] == 0 or sec == 0:
        print("  group size not available from EXT_CSD: scan skipped")
        return
    grp = e[221] * e[224] * 1024
    ngroups = (sec + grp - 1) // grp
    print("  group=%u sectors (%.1f MiB), groups=%u" % (grp, grp / 2048.0, ngroups))
    counts = [0, 0, 0, 0]
    runs = []
    run_type, run_start, g, raw_shown = -1, 0, 0, 0
    lba = 0
    while lba < sec:
        buf = ctypes.create_string_buffer(SZ_WRITE_PROTECT)
        # the driver rejects a request that runs past the end of the disk: shorten the last one
        struct.pack_into("<IIQQ", buf, 0, WP_ACTION_PROT_TYPE, 0, lba, min(32 * grp, sec - lba))
        rc = devctl(fd, DCMD_SDMMC_WRITE_PROTECT, buf)
        if rc != 0:
            print("  lba %u: devctl failed: %s, scan stopped" % (lba, errstr(rc)))
            break
        prot = struct.unpack_from("<Q", buf.raw, 24)[0]
        if prot and raw_shown < 8:
            print("  raw lba=%u prot=%#018x" % (lba, prot))
            raw_shown += 1
        # the 2 least significant bits are the first group addressed (checked on the Q20
        # by querying from groups 3 and 4)
        for k in range(32):
            if g >= ngroups:
                break
            t = (prot >> (2 * k)) & 3
            counts[t] += 1
            if t != run_type:
                if run_type > 0:
                    runs.append((run_start, g - 1, run_type))
                run_type, run_start = t, g
            g += 1
        lba += 32 * grp
    if run_type > 0:
        runs.append((run_start, g - 1, run_type))
    names = {1: "temporary", 2: "power-on", 3: "permanent"}
    for a, b, t in runs[:64]:
        print("  groups %u-%u (LBA %u-%u, %.1f MiB) %s protection" % (a, b, a * grp, (b + 1) * grp - 1,
                                                                    (b - a + 1) * grp / 2048.0, names[t]))
    print("  totals: unprotected=%u temporary=%u power-on=%u permanent=%u (read %u of %u)"
          % (counts[0], counts[1], counts[2], counts[3], g, ngroups))


def main(argv):
    do_scan = "-g" in argv[1:]
    args = [a for a in argv[1:] if a != "-g"]
    dev = args[0] if args else DEFAULT_DEV
    print("emmcprobe.py: %s (read-only) uid=%d gid=%d" % (dev, os.getuid(), os.getgid()))
    fd = os.open(dev, os.O_RDONLY)
    try:
        sectors = device_info(fd)
        e = read_ext_csd(fd)
        if e is not None:
            decode_ext_csd(e)
            if sectors:
                print("  check: DEVICE_INFO.sectors=%u, EXT_CSD.SEC_COUNT=%u -> %s"
                      % (sectors, u32(e, 212), "match" if sectors == u32(e, 212) else "DIFFERENT"))
        list_nodes()
        if do_scan:
            if e is not None:
                scan_wp(fd, e)
            else:
                print("== WP groups: EXT_CSD not available, scan skipped")
    finally:
        os.close(fd)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
