#!/usr/bin/env python3
"""
dynsyms.py - list the dynamic symbols of a 32-bit ARM ELF that has no section headers.

Files in the BB10 boot image (/proc/boot) are stored without section headers, so readelf
and objdump cannot show their symbols. The dynamic table is still there, reachable through
the program headers: this script walks PT_DYNAMIC -> DT_SYMTAB / DT_STRTAB and counts the
symbols with DT_HASH or DT_GNU_HASH.

    dynsyms.py FILE [NAME...]     print "address size type bind name", optionally filtered

The address is the virtual address (add the load base yourself when it is not zero).
"""

import struct
import sys

PT_LOAD, PT_DYNAMIC = 1, 2
DT_HASH, DT_STRTAB, DT_SYMTAB = 4, 5, 6
DT_GNU_HASH = 0x6FFFFEF5
TYPES = {0: "NOTYPE", 1: "OBJECT", 2: "FUNC", 3: "SECTION", 4: "FILE"}
BINDS = {0: "LOCAL", 1: "GLOBAL", 2: "WEAK"}


def main(argv):
    if len(argv) < 2:
        print(__doc__.strip(), file=sys.stderr)
        return 2
    data = open(argv[1], "rb").read()
    if data[:4] != b"\x7fELF" or data[4] != 1 or data[5] != 1:
        raise SystemExit("not a 32-bit little-endian ELF")
    phoff, = struct.unpack_from("<I", data, 28)
    phentsize, phnum = struct.unpack_from("<HH", data, 42)
    loads, dyn = [], None
    for i in range(phnum):
        p_type, p_off, p_vaddr, _, p_filesz, _, _, _ = struct.unpack_from("<8I", data, phoff + i * phentsize)
        if p_type == PT_LOAD:
            loads.append((p_vaddr, p_off, p_filesz))
        elif p_type == PT_DYNAMIC:
            dyn = (p_off, p_filesz)
    if dyn is None:
        raise SystemExit("no PT_DYNAMIC")

    def off(vaddr):
        for va, fo, sz in loads:
            if va <= vaddr < va + sz:
                return fo + vaddr - va
        raise ValueError("address %#x not in a load segment" % vaddr)

    tags = {}
    for k in range(dyn[0], dyn[0] + dyn[1], 8):
        tag, val = struct.unpack_from("<iI", data, k)
        if tag == 0:
            break
        tags.setdefault(tag, val)
    if DT_HASH in tags:
        nsyms = struct.unpack_from("<II", data, off(tags[DT_HASH]))[1]
    else:
        # GNU hash: the highest bucket start, then follow its chain to the end marker
        h = off(tags[DT_GNU_HASH])
        nbuckets, symoffset, bloom_size, _ = struct.unpack_from("<4I", data, h)
        buckets = struct.unpack_from("<%dI" % nbuckets, data, h + 16 + 4 * bloom_size)
        nsyms = max(buckets)
        if nsyms:
            chain = h + 16 + 4 * bloom_size + 4 * nbuckets
            while not struct.unpack_from("<I", data, chain + 4 * (nsyms - symoffset))[0] & 1:
                nsyms += 1
            nsyms += 1
    strtab, symtab = off(tags[DT_STRTAB]), off(tags[DT_SYMTAB])
    wanted = set(argv[2:])
    for n in range(1, nsyms):
        st_name, st_value, st_size, st_info, _, st_shndx = struct.unpack_from("<IIIBBH", data, symtab + 16 * n)
        end = data.index(b"\0", strtab + st_name)
        name = data[strtab + st_name:end].decode("ascii", "replace")
        if wanted and name not in wanted:
            continue
        if st_shndx == 0:
            continue            # undefined: imported from another library
        print("%08x %6d %-7s %-6s %s" % (st_value, st_size, TYPES.get(st_info & 15, "?"),
                                         BINDS.get(st_info >> 4, "?"), name))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
