#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
build.py - the Classic's phase 1 initramfs: our /init (init.sh), mksh, toybox and the
bionic libraries they need, taken from a LineageOS 18.1 build for another ARMv7 phone
with a 3.4 kernel (default: the recovery ramdisk of the Lumia 930, "martini").

    LOS_TREE=/path/to/los18 tools/initramfs/build.py [--out DIR] [--product martini] [--adbd]

Writes DIR/initramfs.cpio.gz (default DIR: tools/initramfs/out) and DIR/initramfs.list,
the gen_init_cpio list it was made from. Device nodes go in through the list, so no root
is needed; gen_init_cpio is compiled from the kernel tree (KERNEL_SRC, default
$LOS_TREE/kernel/blackberry/msm8960).

Contents: /init; /system/bin/{linker, sh, toybox and its 172 applet links}, adbd with
--adbd; /system/lib with the libraries those need (followed through DT_NEEDED); /dev with
console, null, tty0, kmsg, mem; empty /proc, /sys, /tmp, /mnt, /linkerconfig.
"""

import argparse
import gzip
import os
import shutil
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))


def needed(readelf, path):
    out = subprocess.check_output([readelf, "-d", path]).decode()
    return [line.split("[")[1].split("]")[0] for line in out.splitlines() if "(NEEDED)" in line]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--los-tree", default=os.environ.get("LOS_TREE"))
    ap.add_argument("--product", default="martini")
    ap.add_argument("--kernel-src", default=os.environ.get("KERNEL_SRC"))
    ap.add_argument("--out", default=os.path.join(HERE, "out"))
    ap.add_argument("--adbd", action="store_true", help="also put adbd in")
    args = ap.parse_args()
    if not args.los_tree:
        sys.exit("set LOS_TREE or --los-tree")
    root = os.path.join(args.los_tree, "out/target/product", args.product, "recovery/root")
    kernel = args.kernel_src or os.path.join(args.los_tree, "kernel/blackberry/msm8960")
    readelf = shutil.which("llvm-readelf") or shutil.which("readelf")
    if not readelf:
        sys.exit("needs llvm-readelf or readelf")
    os.makedirs(args.out, exist_ok=True)
    for p in (root, kernel, args.out):
        if " " in os.path.realpath(p):
            sys.exit("gen_init_cpio cannot take paths with spaces: %s" % p)

    gen = os.path.join(args.out, "gen_init_cpio")
    subprocess.check_call(["cc", "-O2", "-o", gen, os.path.join(kernel, "usr/gen_init_cpio.c")])

    bindir, libdir = os.path.join(root, "system/bin"), os.path.join(root, "system/lib")
    bins = ["linker", "sh", "toybox"] + (["adbd"] if args.adbd else [])
    libs, todo = set(), []
    for b in bins:
        todo += needed(readelf, os.path.join(bindir, b))
    while todo:
        lib = todo.pop()
        if lib in libs:
            continue
        path = os.path.join(libdir, lib)
        if not os.path.exists(path):
            sys.exit("library %s not found in %s" % (lib, libdir))
        libs.add(lib)
        todo += needed(readelf, path)
    applets = sorted(n for n in os.listdir(bindir)
                     if os.path.islink(os.path.join(bindir, n)) and os.readlink(os.path.join(bindir, n)) == "toybox")

    lines = ["# Classic phase 1 initramfs, from %s" % root]
    for d in ("/dev", "/proc", "/sys", "/tmp", "/mnt", "/system", "/system/bin", "/system/lib", "/linkerconfig"):
        lines.append("dir %s 755 0 0" % d)
    for name, mode, kind, major, minor in (("console", 600, "c", 5, 1), ("null", 666, "c", 1, 3),
                                           ("tty0", 600, "c", 4, 0), ("kmsg", 644, "c", 1, 11),
                                           ("mem", 600, "c", 1, 1)):
        lines.append("nod /dev/%s %d 0 0 %s %d %d" % (name, mode, kind, major, minor))
    init = os.path.join(args.out, "init.sh")     # gen_init_cpio cannot take paths with spaces
    shutil.copyfile(os.path.join(HERE, "init.sh"), init)
    lines.append("file /init %s 755 0 0" % init)
    for b in bins:
        lines.append("file /system/bin/%s %s 755 0 0" % (b, os.path.realpath(os.path.join(bindir, b))))
    for a in applets:
        lines.append("slink /system/bin/%s toybox 777 0 0" % a)
    for lib in sorted(libs):
        lines.append("file /system/lib/%s %s 644 0 0" % (lib, os.path.realpath(os.path.join(libdir, lib))))
    listfile = os.path.join(args.out, "initramfs.list")
    with open(listfile, "w") as f:
        f.write("\n".join(lines) + "\n")

    cpio = subprocess.check_output([gen, listfile])
    out = os.path.join(args.out, "initramfs.cpio.gz")
    with gzip.open(out, "wb", compresslevel=9) as f:
        f.write(cpio)
    print("%s: %d bytes (%d uncompressed); %d programs, %d toybox applets, %d libraries"
          % (out, os.path.getsize(out), len(cpio), len(bins), len(applets), len(libs)))
    print("libraries: %s" % " ".join(sorted(libs)))


if __name__ == "__main__":
    main()
