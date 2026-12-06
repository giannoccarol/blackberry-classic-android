#!/usr/bin/env python3
"""
gpioids.py - list the IDs a BB10 driver passes to gpio_get_id() / pad_get_id().

BB10 drivers ask for pins by a numeric ID; the bootloader table (tools/analysis/hwioconfig.py)
turns IDs into pins. This script finds, in an ARM ELF (the files under /base, and the files
of /proc/boot, which have no section headers), every call to those functions through the PLT and the constant loaded into r0 just
before it. It also prints the first string the code builds after the call (often the error
message that names the pin).

    gpioids.py [--strings N] FILE [FILE...]

With --strings N it prints every string built in the N instructions after the call instead
of the first one only (for drivers that log the pin name further down).

PLT stubs are decoded from their three ARM instructions (add ip, pc / add ip, ip / ldr pc,
[ip, #n]!) to the GOT slot, and the slot to a symbol through the PLT relocations (.rel.plt,
or DT_JMPREL when there are no sections). Needs ntoarmv7-readelf
and ntoarmv7-objdump in PATH (source env.sh). Read-only.
"""

import re
import struct
import subprocess
import sys

WANTED = ("gpio_get_id", "pad_get_id")


def run(*cmd):
    return subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                          universal_newlines=True).stdout


def ror(v, r):
    return ((v >> r) | (v << (32 - r))) & 0xFFFFFFFF if r else v


def load_segments(data):
    phoff, = struct.unpack_from("<I", data, 28)
    phentsize, phnum = struct.unpack_from("<HH", data, 42)
    segs, dyn = [], None
    for i in range(phnum):
        p_type, p_off, p_vaddr, _, p_filesz, _, p_flags, _ = struct.unpack_from("<8I", data, phoff + i * phentsize)
        if p_type == 1:
            segs.append((p_vaddr, p_off, p_filesz, p_flags))
        elif p_type == 2:
            dyn = (p_off, p_filesz)
    return segs, dyn


def raw_plt_targets(data):
    """Same as plt_targets, from the program headers only. Returns (stubs, exec segment)."""
    segs, dyn = load_segments(data)

    def off(va):
        for v, o, sz, _ in segs:
            if v <= va < v + sz:
                return o + va - v
        return None
    tags = {}
    for k in range(dyn[0], dyn[0] + dyn[1], 8):
        tag, val = struct.unpack_from("<iI", data, k)
        if tag == 0:
            break
        tags.setdefault(tag, val)
    got = {}
    if 23 in tags and 2 in tags:                   # DT_JMPREL, DT_PLTRELSZ
        rel, strtab, symtab = off(tags[23]), off(tags[5]), off(tags[6])
        for k in range(rel, rel + tags[2], 8):
            r_offset, r_info = struct.unpack_from("<II", data, k)
            st_name, = struct.unpack_from("<I", data, symtab + 16 * (r_info >> 8))
            name = data[strtab + st_name:data.index(b"\0", strtab + st_name)].decode("ascii", "replace")
            if name in WANTED:
                got[r_offset] = name
    exe = [sg for sg in segs if sg[3] & 1][0]
    stubs = {}
    va, fo, size, _ = exe
    for k in range(0, size - 12, 4):
        w0, w1, w2 = struct.unpack_from("<III", data, fo + k)
        if (w0 & 0xFFFFF000) == 0xE28FC000 and (w1 & 0xFFFFF000) == 0xE28CC000 \
                and (w2 & 0xFFFFF000) == 0xE5BCF000:
            a = ror(w0 & 0xFF, 2 * ((w0 >> 8) & 0xF))
            b = ror(w1 & 0xFF, 2 * ((w1 >> 8) & 0xF))
            slot = va + k + 8 + a + b + (w2 & 0xFFF)
            if slot in got:
                stubs[va + k] = got[slot]
    return stubs, exe


def plt_targets(path, data):
    """Map PLT stub address -> imported function name, for the functions we look for."""
    got = {}
    for line in run("ntoarmv7-readelf", "-r", path).splitlines():
        f = line.split()
        if len(f) >= 5 and f[2] == "R_ARM_JUMP_SLOT" and f[4] in WANTED:
            got[int(f[0], 16)] = f[4]
    plt = None
    for line in run("ntoarmv7-readelf", "-S", "-W", path).splitlines():
        m = re.search(r"\]\s+\.plt\s+\S+\s+([0-9a-f]+)\s+([0-9a-f]+)\s+([0-9a-f]+)", line)
        if m:
            plt = tuple(int(x, 16) for x in m.groups())
    stubs = {}
    if not plt or not got:
        return stubs
    addr, off, size = plt
    for k in range(0, size - 8, 4):
        w0, w1, w2 = struct.unpack_from("<III", data, off + k)
        if (w0 & 0xFFFFF000) == 0xE28FC000 and (w1 & 0xFFFFF000) == 0xE28CC000 \
                and (w2 & 0xFFFFF000) == 0xE5BCF000:
            a = ror(w0 & 0xFF, 2 * ((w0 >> 8) & 0xF))
            b = ror(w1 & 0xFF, 2 * ((w1 >> 8) & 0xF))
            slot = addr + k + 8 + a + b + (w2 & 0xFFF)
            if slot in got:
                stubs[addr + k] = got[slot]
    return stubs


def scan(path, window=16, all_strings=False):
    data = open(path, "rb").read()
    stubs = plt_targets(path, data)
    cmd = ["ntoarmv7-objdump", "-d", "-M", "force-thumb", "-j", ".text", path]
    if not stubs and ".plt" not in run("ntoarmv7-readelf", "-S", "-W", path):
        stubs, (va, fo, size, _) = raw_plt_targets(data)
        if va != fo:
            return                      # raw disassembly assumes address == file offset
        cmd = ["ntoarmv7-objdump", "-D", "-b", "binary", "-m", "arm", "-M", "force-thumb",
               "--start-address=%#x" % fo, "--stop-address=%#x" % (fo + size), path]
    if not stubs:
        return
    insn = re.compile(r"^\s*([0-9a-f]+):\s+(?:[0-9a-f]{4}\s?){1,2}\s+(\S+)\s*(.*)$")
    lines = []
    for l in run(*cmd).splitlines():
        m = insn.match(l)
        if m:
            lines.append((int(m.group(1), 16), m.group(2), m.group(3)))

    def string_at(va):
        if 0 <= va < len(data):
            end = data.find(b"\0", va, va + 120)
            s = data[va:end]
            if end > va and all(32 <= c < 127 for c in s):
                return s.decode()
        return None

    for i, (addr, op, args) in enumerate(lines):
        if op not in ("bl", "blx"):
            continue
        m = re.match(r"(?:0x)?([0-9a-f]+)", args)
        if not m or int(m.group(1), 16) not in stubs:
            continue
        func = stubs[int(m.group(1), 16)]
        ident, reg = "?", "r0"
        for _, op2, args2 in reversed(lines[max(0, i - 8):i]):
            mm = re.match(re.escape(reg) + r", #(\d+)", args2)
            if op2 in ("movs", "mov", "movw", "mov.w") and mm:
                ident = mm.group(1)
                break
            mm = re.match(re.escape(reg) + r", (r\d+)$", args2)
            if op2 == "mov" and mm:
                reg = mm.group(1)          # mov r0, r6 after movw r6, #id
                continue
            if op2 in ("bl", "blx"):
                break
        texts, literal = [], {}
        for a2, op2, args2 in lines[i + 1:i + window]:
            mm = re.match(r"(r\d+), \[pc, #\d+\]\s*; \(?(?:0x)?([0-9a-f]+)", args2) if op2.startswith("ldr") else None
            if mm:
                lo = int(mm.group(2), 16)
                if lo + 4 <= len(data):
                    literal[mm.group(1)] = struct.unpack_from("<I", data, lo)[0]
                continue
            mm = re.match(r"(r\d+), pc$", args2) if op2 == "add" else None
            if mm and mm.group(1) in literal:
                s = string_at((literal[mm.group(1)] + a2 + 4) & 0xFFFFFFFF)
                if s:
                    texts.append(s)
                    if not all_strings:
                        break
        print("%s\t%#x\t%s\t%s\t%s" % (path, addr, func, ident, " | ".join(texts)))


def main(argv):
    if len(argv) < 2:
        print(__doc__.strip(), file=sys.stderr)
        return 2
    args = argv[1:]
    window, all_strings = 16, False
    if args[:1] == ["--strings"]:
        window, all_strings = int(args[1]), True
        args = args[2:]
    for path in args:
        scan(path, window, all_strings)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
