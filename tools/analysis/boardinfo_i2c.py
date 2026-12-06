#!/usr/bin/env python3
"""
boardinfo_i2c.py - print the I2C devices that BB10 declares for one board.

BB10 keeps a per-board I2C table in /proc/boot/libgetboardinfo.so.1, read by the drivers
through get_i2c_cfg_entry(). Layout, from the disassembly of that function (OS 10.3.3.3216):

  board table, 40-byte entries:  u64 board_mask, 8 bytes ?, char *name, char *alias,
                                 u32 ?, u32 hw_id, char *series, u32 ?
  I2C table, 32-byte entries:    u64 board_mask, char *name, u32 device_id,
                                 u8 bus, u8 address (7-bit), u8 min_rev, u8 max_rev, 12 bytes ?

An I2C entry applies to a board when (entry.board_mask & board.board_mask) != 0 and the
board revision is within [min_rev, max_rev]. "bus" is BB10's /dev/i2cN number.

    boardinfo_i2c.py libgetboardinfo.so.1 BOARD [REV]     e.g. CLASSICROW 11

Read-only; it only parses the file.
"""

import struct
import sys


def load(path):
    data = open(path, "rb").read()
    phoff, = struct.unpack_from("<I", data, 28)
    phentsize, phnum = struct.unpack_from("<HH", data, 42)
    loads = []
    for i in range(phnum):
        p_type, p_off, p_vaddr, _, p_filesz, _, _, _ = struct.unpack_from("<8I", data, phoff + i * phentsize)
        if p_type == 1:
            loads.append((p_vaddr, p_off, p_filesz))
    return data, loads


def main(argv):
    if len(argv) < 3:
        print(__doc__.strip(), file=sys.stderr)
        return 2
    data, loads = load(argv[1])
    board = argv[2].upper()
    rev = int(argv[3]) if len(argv) > 3 else None

    def off(vaddr):
        for va, fo, sz in loads:
            if va <= vaddr < va + sz:
                return fo + vaddr - va
        return None

    def cstr(vaddr):
        o = off(vaddr)
        if o is None or o >= len(data):
            return None
        end = data.find(b"\0", o, o + 64)
        if end <= o:
            return None
        s = data[o:end]
        return s.decode("ascii") if all(32 <= c < 127 for c in s) else None

    # board entry: the name pointer sits 16 bytes after the 64-bit mask
    mask = hw_id = None
    for o in range(0, len(data) - 40, 4):
        if cstr(struct.unpack_from("<I", data, o + 16)[0]) == board:
            mask, = struct.unpack_from("<Q", data, o)
            hw_id, = struct.unpack_from("<I", data, o + 28)
            break
    if mask is None:
        raise SystemExit("board %s not found" % board)
    print("board %s: mask %#018x, HW ID %#010x" % (board, mask, hw_id))

    # I2C entries: runs of 32-byte records whose name is a string and min_rev <= max_rev
    def is_entry(o):
        if o + 32 > len(data):
            return False
        name = cstr(struct.unpack_from("<I", data, o + 8)[0])
        return bool(name) and name.isidentifier() and data[o + 18] <= data[o + 19] \
            and struct.unpack_from("<Q", data, o)[0] != 0
    o, seen = 0, set()
    while o < len(data) - 32:
        if is_entry(o) and is_entry(o + 32) and is_entry(o + 64):
            print("table at file offset %#x" % o)
            while is_entry(o):
                emask, = struct.unpack_from("<Q", data, o)
                name = cstr(struct.unpack_from("<I", data, o + 8)[0])
                dev_id, = struct.unpack_from("<I", data, o + 12)
                bus, addr, rmin, rmax = data[o + 16:o + 20]
                if emask & mask and (rev is None or rmin <= rev <= rmax) and (name, bus, addr, rmin) not in seen:
                    seen.add((name, bus, addr, rmin))
                    print("  %-20s id=%-3d bus=i2c%-3d addr=0x%02x rev=%d-%d" % (name, dev_id, bus, addr, rmin, rmax))
                o += 32
        else:
            o += 4
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
