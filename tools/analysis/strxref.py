#!/usr/bin/env python3
"""
strxref.py - find the Thumb code that loads the address of a string, in a BB10 ARM ELF.

BB10 binaries are position independent: a string address is built as
    ldr  rX, [pc, #imm]     @ literal = offset
    add  rX, pc             @ rX = offset + (address of this add) + 4
This script disassembles the file with the Native SDK objdump, follows those pairs and
prints the code around every place that builds the address of a string containing TEXT.

    strxref.py FILE TEXT [--before N] [--after N]

Needs ntoarmv7-objdump in PATH (source env.sh of the workspace). Read-only.
"""

import argparse
import re
import struct
import subprocess
import sys


def segments(data):
    phoff, = struct.unpack_from("<I", data, 28)
    phentsize, phnum = struct.unpack_from("<HH", data, 42)
    segs = []
    for i in range(phnum):
        p_type, p_off, p_vaddr, _, p_filesz, _, _, _ = struct.unpack_from("<8I", data, phoff + i * phentsize)
        if p_type == 1:
            segs.append((p_vaddr, p_off, p_filesz))
    return segs


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("file")
    ap.add_argument("text")
    ap.add_argument("--before", type=int, default=12)
    ap.add_argument("--after", type=int, default=4)
    a = ap.parse_args()

    data = open(a.file, "rb").read()
    segs = segments(data)

    def off(va):
        for v, o, sz in segs:
            if v <= va < v + sz:
                return o + va - v
        return None

    def va_of(fo):
        for v, o, sz in segs:
            if o <= fo < o + sz:
                return v + fo - o
        return None

    targets = set()
    for m in re.finditer(re.escape(a.text.encode()), data):
        start = data.rfind(b"\0", 0, m.start()) + 1
        v = va_of(start)
        if v is not None:
            targets.add(v)
    if not targets:
        raise SystemExit("text not found in a loaded segment")

    dis = subprocess.run(["ntoarmv7-objdump", "-d", "-M", "force-thumb", a.file],
                         stdout=subprocess.PIPE, universal_newlines=True, check=True).stdout.splitlines()
    insn = re.compile(r"^\s*([0-9a-f]+):\s+(?:[0-9a-f]{4}\s?){1,2}\s+(\S+)\s*(.*)$")
    lines = [(int(m.group(1), 16), m.group(2), m.group(3), l) for l in dis for m in [insn.match(l)] if m]

    literal = {}
    for idx, (addr, op, args, _) in enumerate(lines):
        m = re.match(r"(r\d+), \[pc, #\d+\]\s*; \(?([0-9a-f]+)", args) if op.startswith("ldr") else None
        if m:
            fo = off(int(m.group(2), 16))
            if fo is not None:
                literal[m.group(1)] = struct.unpack_from("<I", data, fo)[0]
            continue
        m = re.match(r"(r\d+), pc$", args) if op == "add" else None
        if m and m.group(1) in literal:
            value = (literal.pop(m.group(1)) + addr + 4) & 0xFFFFFFFF
            if value in targets:
                print("---- %#x builds %#x" % (addr, value))
                for l in lines[max(0, idx - a.before):idx + a.after + 1]:
                    print(l[3])
    return 0


if __name__ == "__main__":
    sys.exit(main())
