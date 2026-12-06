# -*- coding: utf-8 -*-
"""
privprobe.py - what a process can do on BB10 with the abilities a loader needs. Read-only.

Run by root as devuser with only the abilities under test (pathtrust stops root from
running our own binaries, and python3.2 refuses scripts as root):

    on -u 100:132 -A io,allow,nonroot -A mem_phys,allow,nonroot -e PYTHONHOME=/usr \\
        /base/usr/bin/python3.2 /accounts/devuser/privprobe.py

It checks, and prints:
  1. the CPU mode of the thread (mrs r0, cpsr) before and after ThreadCtl(_NTO_TCTL_IO);
  2. that one known page of physical RAM can be mapped read-only (the bootloader's
     hwioconfig page at 0x80281000, which starts with "HWIO");
  3. that anonymous memory can be made executable (needed to run our own code).
Nothing is written to hardware or physical memory, interrupts are not touched.
"""

import binascii
import ctypes
import os
import sys

PROT_READ, PROT_WRITE, PROT_EXEC = 0x100, 0x200, 0x400
MAP_PRIVATE, MAP_ANON = 0x2, 0x80000
MS_SYNC, MS_INVALIDATE_ICACHE = 0x2, 0x1000000
_NTO_TCTL_IO = 14
HWIO_PAGE = 0x80281000
MODES = {0x10: "USR", 0x11: "FIQ", 0x12: "IRQ", 0x13: "SVC", 0x17: "ABT", 0x1B: "UND", 0x1F: "SYS"}

libc = ctypes.CDLL("libc.so.3", use_errno=True)
libc.mmap.restype = ctypes.c_void_p
libc.mmap.argtypes = [ctypes.c_void_p, ctypes.c_size_t, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_long]
libc.mmap_device_memory.restype = ctypes.c_void_p
libc.mmap_device_memory.argtypes = [ctypes.c_void_p, ctypes.c_size_t, ctypes.c_int, ctypes.c_int, ctypes.c_uint64]
libc.munmap.argtypes = [ctypes.c_void_p, ctypes.c_size_t]
libc.msync.argtypes = [ctypes.c_void_p, ctypes.c_size_t, ctypes.c_int]
libc.ThreadCtl.argtypes = [ctypes.c_int, ctypes.c_void_p]
MAP_FAILED = ctypes.c_void_p(-1).value

# ARM: mrs r0, cpsr ; bx lr
CODE = binascii.unhexlify(b"00000fe1" b"1eff2fe1")


def make_cpsr_reader():
    page = libc.mmap(None, 4096, PROT_READ | PROT_WRITE | PROT_EXEC, MAP_PRIVATE | MAP_ANON, -1, 0)
    if page in (None, MAP_FAILED):
        return None, "mmap(PROT_EXEC) failed: %s" % os.strerror(ctypes.get_errno())
    ctypes.memmove(page, CODE, len(CODE))
    if libc.msync(page, 4096, MS_SYNC | MS_INVALIDATE_ICACHE) != 0:
        return None, "msync(MS_INVALIDATE_ICACHE) failed: %s" % os.strerror(ctypes.get_errno())
    return ctypes.CFUNCTYPE(ctypes.c_uint32)(page), "ok"


def mode(cpsr):
    return "%s (cpsr %#010x)" % (MODES.get(cpsr & 0x1F, "?"), cpsr)


def main():
    print("privprobe: uid %d gid %d pid %d" % (os.getuid(), os.getgid(), os.getpid()))
    reader, msg = make_cpsr_reader()
    print("executable anonymous memory:", msg)
    if reader:
        print("CPU mode before ThreadCtl:", mode(reader()))
    rc = libc.ThreadCtl(_NTO_TCTL_IO, None)
    print("ThreadCtl(_NTO_TCTL_IO):", "ok" if rc != -1 else "failed: " + os.strerror(ctypes.get_errno()))
    if reader:
        print("CPU mode after ThreadCtl:", mode(reader()))
    p = libc.mmap_device_memory(None, 4096, PROT_READ, 0, HWIO_PAGE)
    if p in (None, MAP_FAILED):
        print("mmap_device_memory(%#x): failed: %s" % (HWIO_PAGE, os.strerror(ctypes.get_errno())))
    else:
        head = ctypes.string_at(p, 16)
        print("mmap_device_memory(%#x): ok, first bytes %s" % (HWIO_PAGE, binascii.hexlify(head).decode()))
        libc.munmap(p, 4096)
    return 0


if __name__ == "__main__":
    sys.exit(main())
