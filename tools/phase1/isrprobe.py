# -*- coding: utf-8 -*-
"""
isrprobe.py - does a QNX interrupt handler of ours run in privileged mode on BB10?

    on -u 100:132 -A io,allow,nonroot -A interrupt,allow,nonroot -A mem_lock,allow,nonroot \\
        -e PYTHONHOME=/usr /base/usr/bin/python3.2 /accounts/devuser/isrprobe.py

Attaches, for 0.2 s, a 7-instruction handler to the system clock interrupt (vector 18 on
the Classic, from `pidin syspage=qtime`). The handler stores the CPU mode register and a
call counter in its area, and returns NULL (no event). Then it is detached and the area is
printed. No hardware register is touched.

Handler (ARM, assembled with the Native SDK's ntoarmv7-as):
    mrs r2, cpsr ; str r2, [r0] ; ldr r2, [r0, #4] ; add r2, r2, #1
    str r2, [r0, #4] ; mov r0, #0 ; bx lr

Risk: this code runs inside the kernel. A mistake crashes the kernel and the phone reboots.
"""

import binascii
import ctypes
import os
import struct
import sys
import time

PROT_READ, PROT_WRITE, PROT_EXEC = 0x100, 0x200, 0x400
MAP_PRIVATE, MAP_ANON = 0x2, 0x80000
MS_SYNC, MS_INVALIDATE_ICACHE = 0x2, 0x1000000
MCL_CURRENT, MCL_FUTURE = 1, 2
_NTO_TCTL_IO = 14
_NTO_INTR_FLAGS_END = 0x1
CLOCK_VECTOR = 18
MODES = {0x10: "USR", 0x11: "FIQ", 0x12: "IRQ", 0x13: "SVC", 0x17: "ABT", 0x1B: "UND", 0x1F: "SYS"}

HANDLER = binascii.unhexlify(b"00200fe1002080e5042090e5012082e2042080e50000a0e31eff2fe1")
AREA_OFF = 0x800

libc = ctypes.CDLL("libc.so.3", use_errno=True)
libc.mmap.restype = ctypes.c_void_p
libc.mmap.argtypes = [ctypes.c_void_p, ctypes.c_size_t, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_long]
libc.msync.argtypes = [ctypes.c_void_p, ctypes.c_size_t, ctypes.c_int]
libc.mlockall.argtypes = [ctypes.c_int]
libc.ThreadCtl.argtypes = [ctypes.c_int, ctypes.c_void_p]
libc.InterruptAttach.argtypes = [ctypes.c_int, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_int, ctypes.c_uint]
libc.InterruptDetach.argtypes = [ctypes.c_int]
MAP_FAILED = ctypes.c_void_p(-1).value


def err():
    return os.strerror(ctypes.get_errno())


def main():
    print("isrprobe: uid %d pid %d" % (os.getuid(), os.getpid()))
    if libc.ThreadCtl(_NTO_TCTL_IO, None) == -1:
        print("ThreadCtl(_NTO_TCTL_IO) failed:", err())
        return 1
    page = libc.mmap(None, 4096, PROT_READ | PROT_WRITE | PROT_EXEC, MAP_PRIVATE | MAP_ANON, -1, 0)
    if page in (None, MAP_FAILED):
        print("mmap failed:", err())
        return 1
    ctypes.memset(page, 0, 4096)
    ctypes.memmove(page, HANDLER, len(HANDLER))
    if ctypes.string_at(page, len(HANDLER)) != HANDLER:
        print("handler bytes differ after copy, stopping")
        return 1
    if libc.msync(page, 4096, MS_SYNC | MS_INVALIDATE_ICACHE) != 0:
        print("msync failed:", err())
        return 1
    print("mlockall:", "ok" if libc.mlockall(MCL_CURRENT | MCL_FUTURE) == 0 else "failed: " + err())

    area = page + AREA_OFF
    iid = libc.InterruptAttach(CLOCK_VECTOR, page, area, 8, _NTO_INTR_FLAGS_END)
    if iid == -1:
        print("InterruptAttach(%d) failed: %s" % (CLOCK_VECTOR, err()))
        return 1
    print("InterruptAttach(%d): id %d" % (CLOCK_VECTOR, iid))
    time.sleep(0.2)
    rc = libc.InterruptDetach(iid)
    print("InterruptDetach:", "ok" if rc != -1 else "failed: " + err())

    cpsr, calls = struct.unpack("<II", ctypes.string_at(area, 8))
    print("handler calls: %d" % calls)
    if calls:
        print("CPU mode in the handler: %s (cpsr %#010x)" % (MODES.get(cpsr & 0x1F, "?"), cpsr))
    return 0


if __name__ == "__main__":
    sys.exit(main())
