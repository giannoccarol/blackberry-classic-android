#!/usr/bin/env python3
"""
rcfs.py - read and build BB10 rcfs images (the file system inside system data packages).

    rcfs.py ls IMAGE                      list every entry, check the name hashes
    rcfs.py get IMAGE PATH OUT            copy one uncompressed file out
    rcfs.py build OUT SPEC                build an image from a spec file

SPEC has one line per entry, "path mode uid gid source" (mode in octal, source a file on
the PC; directories use "-" as source and are created from their paths):

    nvutil 100755 0 0 hook/nvutil.sh

Files are stored uncompressed. Layout, as read from bb10mt (rcfs.pas, bb10root, GPL-3.0),
from sys.data.getroot's image and from the phone's fs-rcfs.so (OS 10.3.3.3216):

  0x0000  header: "rimh", version 1, hashes left at zero (the rooted OS accepts that)
  0x1000  superblock: uuid[16], 16 zero bytes, "r-c-f-s\\0", 1, timestamp, image size,
          inode count, inode offset/size, names offset/size, data offset/size, compression
          buffer size (u32 each; 0x4000, fs-rcfs logs it as cbuflen)
  inodes  32 bytes: u16 0, u16 name hash, u16 mode, u16 emode, u32 name offset,
          u32 data offset, u32 size, u32 time, u32 uid, u32 gid. Inode 0 is the root
          directory; a directory's data is the array of its children's inodes.
  names   NUL-terminated, addressed by absolute file offset
  data    file contents; emode bits 7-8 select LZO/UCL compression, 0 = stored as is

The name hash is the one fs-rcfs.so computes on lookup and compares before the name: the
ELF hash of the name (signed chars), folded as h ^ (h >> 16), low 16 bits.
"""

import os
import struct
import sys
import time
import uuid

SB = struct.Struct("<16s16s8sIIIIIIIIIII")
CBUFLEN = 0x4000            # compression buffer size; fs-rcfs refuses an image with 0
INODE = struct.Struct("<HHHHIIIIII")
S_IFDIR = 0o040000
EMODE_FILE = 0x33          # what sys.data.getroot uses, with the compression bits cleared
COMPRESSION = 0x180


def name_hash(name):
    h = 0
    for c in name.encode():
        if c > 127:
            c -= 256
        h = (c + (h << 4)) & 0xFFFFFFFF
        g = h & 0xF0000000
        if g:
            h ^= g >> 24
            h &= ~g & 0xFFFFFFFF
    return (h ^ (h >> 16)) & 0xFFFF


def align(v, a):
    return (v + a - 1) // a * a


class Image:
    def __init__(self, data):
        self.d = data
        if data[:4] != b"rimh":
            raise SystemExit("no rimh header")
        f = SB.unpack_from(data, 0x1000)
        if f[2] != b"r-c-f-s\0":
            raise SystemExit("no r-c-f-s superblock")
        (self.size, self.count, self.ioff, self.isize, self.noff, self.nsize,
         self.doff, self.dsize, self.cbuflen) = f[5:14]

    def inode(self, off):
        return INODE.unpack_from(self.d, off)

    def name(self, off):
        return self.d[off:self.d.index(b"\0", off)].decode("latin-1") if off else ""

    def walk(self, off=None, prefix=""):
        off = self.ioff if off is None else off
        _, _, mode, _, _, doff, size, _, _, _ = self.inode(off)
        for k in range(0, size, INODE.size):
            child = doff + k
            ino = self.inode(child)
            path = prefix + "/" + self.name(ino[4])
            yield path, ino
            if ino[2] & S_IFDIR:
                yield from self.walk(child, path)


def cmd_ls(path):
    img = Image(open(path, "rb").read())
    print("image %d bytes, %d inodes, cbuflen %#x" % (img.size, img.count, img.cbuflen))
    for p, (z, h, mode, emode, noff, doff, size, t, uid, gid) in img.walk():
        name = p.rsplit("/", 1)[1]
        ok = "ok" if h == name_hash(name) and z == 0 else "BAD HASH"
        comp = "lzo/ucl" if emode & COMPRESSION else "stored"
        print("%-30s %06o %5d:%-5d %8d %-7s emode %#06x hash %#06x %s"
              % (p, mode, uid, gid, size, comp, emode, h, ok))
    return 0


def cmd_get(path, want, out):
    img = Image(open(path, "rb").read())
    for p, ino in img.walk():
        if p == want:
            if ino[3] & COMPRESSION:
                raise SystemExit("%s is compressed; only stored files can be copied out" % want)
            open(out, "wb").write(img.d[ino[5]:ino[5] + ino[6]])
            return 0
    raise SystemExit("not found: " + want)


def cmd_build(out, spec):
    base = os.path.dirname(os.path.abspath(spec))
    entries = {"": (S_IFDIR | 0o775, 0, 0, None)}
    for line in open(spec):
        line = line.split("#", 1)[0].split()
        if not line:
            continue
        path, mode, uid, gid, src = line[0].strip("/"), int(line[1], 8), int(line[2]), int(line[3]), line[4]
        parts = path.split("/")
        for k in range(1, len(parts)):
            entries.setdefault("/".join(parts[:k]), (S_IFDIR | 0o755, 0, 0, None))
        entries[path] = (mode, uid, gid, None if src == "-" else os.path.join(base, src))

    children = {p: [] for p, e in entries.items() if e[0] & S_IFDIR}
    for p in entries:
        if p:
            children[p.rsplit("/", 1)[0] if "/" in p else ""].append(p)

    # inode order: root, then each directory's children contiguous (breadth first)
    order, queue = [""], [""]
    while queue:
        d = queue.pop(0)
        for c in sorted(children[d]):
            order.append(c)
            if c in children:
                queue.append(c)
    index = {p: i for i, p in enumerate(order)}

    ioff = 0x2000
    isize = len(order) * INODE.size
    names = bytearray(b"\0")
    noff = align(ioff + isize, 0x1000)
    name_at = {}
    for p in order[1:]:
        name_at[p] = noff + len(names)
        names += p.rsplit("/", 1)[-1].encode() + b"\0"
    doff = align(noff + len(names), 0x1000)
    data = bytearray()
    file_at = {}
    for p in order:
        src = entries[p][3]
        if src:
            blob = open(src, "rb").read()
            file_at[p] = (doff + len(data), len(blob))
            data += blob
            data += b"\0" * (align(len(data), 16) - len(data))
    size = align(doff + len(data), 0x1000)
    now = int(time.time())

    img = bytearray(size)
    img[0:8] = b"rimh" + struct.pack("<I", 1)
    SB.pack_into(img, 0x1000, uuid.uuid4().bytes, bytes(16), b"r-c-f-s\0", 1, now, size,
                 len(order), ioff, isize, noff, len(names), doff, len(data), CBUFLEN)
    for p in order:
        mode, uid, gid, src = entries[p]
        if mode & S_IFDIR:
            kids = sorted(children[p])
            first = ioff + index[kids[0]] * INODE.size if kids else 0
            doffset, dsize, emode = first, len(kids) * INODE.size, 0
        else:
            doffset, dsize = file_at.get(p, (0, 0))
            emode = EMODE_FILE
        h = name_hash(p.rsplit("/", 1)[-1]) if p else 0
        INODE.pack_into(img, ioff + index[p] * INODE.size, 0, h, mode, emode,
                        name_at.get(p, 0), doffset, dsize, now, uid, gid)
    img[noff:noff + len(names)] = names
    img[doff:doff + len(data)] = data
    open(out, "wb").write(img)
    print("%s: %d bytes, %d inodes" % (out, size, len(order)))
    return 0


def main(argv):
    if len(argv) >= 3 and argv[1] == "ls":
        return cmd_ls(argv[2])
    if len(argv) == 5 and argv[1] == "get":
        return cmd_get(argv[2], argv[3], argv[4])
    if len(argv) == 4 and argv[1] == "build":
        return cmd_build(argv[2], argv[3])
    print(__doc__.strip(), file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
