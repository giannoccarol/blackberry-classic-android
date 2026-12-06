# -*- coding: utf-8 -*-
"""
cpuprobe.py - the second core and the apps watchdog, as BB10 leaves them. Registers are
only read; the one active part is a 0.5 s interrupt handler that touches no hardware.

    on -u 100:132 -A io,allow,nonroot -A interrupt,allow,nonroot -A mem_lock,allow,nonroot \\
        -A mem_phys,allow,nonroot -e PYTHONHOME=/usr /base/usr/bin/python3.2 /accounts/devuser/cpuprobe.py

1. Krait power control of both cores: ACC (0x02088000, 0x02098000; +0x04 is the power
   control register the MSM8960 kernel writes to start core 1) and SAW2 (0x02089000,
   0x02099000; SPM status at +0x0c). Core 1's are sampled for 2 s to see whether QNX
   powers it down when idle.
2. The apps watchdog BB10 kicks: WDT0 in core 0's timer block (0x0208A000 + 0x38, the
   address BB10's watchdog process maps): enable, status (count), bark and bite times in
   32768 Hz ticks, status read twice 1 s apart. Core 1's timer block is not read (it may be
   in core 1's power domain).
3. Which core runs our interrupt handler: the isrprobe.py handler on the clock interrupt
   (vector 18), counting calls per core (MPIDR) for 0.5 s.

Offsets from the MSM8960 kernel (platsmp.c, spm-v2.c, msm_watchdog.c, msm_iomap-8960.h).
"""

import binascii
import ctypes
import os
import sys
import time

PROT_READ, PROT_WRITE, PROT_EXEC, PROT_NOCACHE = 0x100, 0x200, 0x400, 0x800
MAP_PRIVATE, MAP_ANON = 0x2, 0x80000
MS_SYNC, MS_INVALIDATE_ICACHE = 0x2, 0x1000000
MCL_CURRENT, MCL_FUTURE = 1, 2
_NTO_TCTL_IO, _NTO_INTR_FLAGS_END = 14, 0x1
CLOCK_VECTOR = 18
ACC = (0x02088000, 0x02098000)
SAW = (0x02089000, 0x02099000)
TMR0 = 0x0208A000
WDT0 = 0x38
SAW_NAMES = ("SECURE", "ID", "CFG", "SPM_STS", "AVS_STS", "PMIC_STS", "RST", "VCTL",
             "AVS_CTL", "AVS_HYST", "SPM_CTL", "PMIC_DLY", "PMIC_DATA0")

# mrc MPIDR; and #3; add r2,r0,r2,lsl#2; ldr; add #1; str; mov r0,#0; bx lr
HANDLER = binascii.unhexlify(b"b02f10ee032002e2022180e0001092e5011081e2001082e50000a0e31eff2fe1")

libc = ctypes.CDLL("libc.so.3", use_errno=True)
libc.mmap.restype = ctypes.c_void_p
libc.mmap.argtypes = [ctypes.c_void_p, ctypes.c_size_t, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_long]
libc.mmap_device_memory.restype = ctypes.c_void_p
libc.mmap_device_memory.argtypes = [ctypes.c_void_p, ctypes.c_size_t, ctypes.c_int, ctypes.c_int, ctypes.c_uint64]
libc.munmap.argtypes = [ctypes.c_void_p, ctypes.c_size_t]
libc.msync.argtypes = [ctypes.c_void_p, ctypes.c_size_t, ctypes.c_int]
libc.mlockall.argtypes = [ctypes.c_int]
libc.ThreadCtl.argtypes = [ctypes.c_int, ctypes.c_void_p]
libc.InterruptAttach.argtypes = [ctypes.c_int, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_int, ctypes.c_uint]
libc.InterruptDetach.argtypes = [ctypes.c_int]
MAP_FAILED = ctypes.c_void_p(-1).value


def err():
    return os.strerror(ctypes.get_errno())


def dev(addr):
    p = libc.mmap_device_memory(None, 4096, PROT_READ | PROT_NOCACHE, 0, addr)
    if p in (None, MAP_FAILED):
        raise OSError("mmap_device_memory(%#x): %s" % (addr, err()))
    return p


def rd(p, off):
    return ctypes.c_uint32.from_address(p + off).value


def registers():
    acc = [dev(a) for a in ACC]
    saw = [dev(a) for a in SAW]
    for cpu in (0, 1):
        print("core %d ACC %#x: %s" % (cpu, ACC[cpu], " ".join("+%#x=%#x" % (o, rd(acc[cpu], o)) for o in range(0, 0x20, 4))))
        print("core %d SAW2 %#x: %s" % (cpu, SAW[cpu], " ".join("%s=%#x" % (n, rd(saw[cpu], 4 * i)) for i, n in enumerate(SAW_NAMES))))
    states = {}
    end = time.time() + 2.0
    n = 0
    while time.time() < end:
        k = (rd(acc[1], 0x04), rd(saw[1], 0x0C))
        states[k] = states.get(k, 0) + 1
        n += 1
    print("core 1 over 2 s (%d samples): %s" % (n, ", ".join(
        "ACC+4=%#x SPM_STS=%#x x%d" % (a, s, c) for (a, s), c in sorted(states.items(), key=lambda x: -x[1])[:8])))
    for p in acc + saw:
        libc.munmap(p, 4096)

    t = dev(TMR0)
    w = lambda o: rd(t, WDT0 + o)
    s1 = w(0x0C)
    print("WDT0 (core 0): EN=%#x STS=%#x BARK_TIME=%#x (%.1f s) BITE_TIME=%#x (%.1f s)"
          % (w(0x08), s1, w(0x14), w(0x14) / 32768.0, w(0x24), w(0x24) / 32768.0))
    time.sleep(1.0)
    s2 = w(0x0C)
    print("WDT0 STS 1 s later: %#x (count field %d -> %d)" % (s2, (s1 >> 1) & 0xFFFFF, (s2 >> 1) & 0xFFFFF))
    libc.munmap(t, 4096)


def isr_cores():
    if libc.ThreadCtl(_NTO_TCTL_IO, None) == -1:
        print("ThreadCtl failed:", err())
        return
    page = libc.mmap(None, 4096, PROT_READ | PROT_WRITE | PROT_EXEC, MAP_PRIVATE | MAP_ANON, -1, 0)
    if page in (None, MAP_FAILED):
        print("mmap failed:", err())
        return
    ctypes.memset(page, 0, 4096)
    ctypes.memmove(page, HANDLER, len(HANDLER))
    if ctypes.string_at(page, len(HANDLER)) != HANDLER or libc.msync(page, 4096, MS_SYNC | MS_INVALIDATE_ICACHE):
        print("handler copy or cache sync failed")
        return
    libc.mlockall(MCL_CURRENT | MCL_FUTURE)
    area = page + 0x800
    iid = libc.InterruptAttach(CLOCK_VECTOR, page, area, 16, _NTO_INTR_FLAGS_END)
    if iid == -1:
        print("InterruptAttach failed:", err())
        return
    time.sleep(0.5)
    libc.InterruptDetach(iid)
    counts = [ctypes.c_uint32.from_address(area + 4 * i).value for i in range(4)]
    print("clock interrupt handler calls per core in 0.5 s: %s" % counts)


def main():
    libc.ThreadCtl(_NTO_TCTL_IO, None)
    registers()
    isr_cores()
    return 0


if __name__ == "__main__":
    sys.exit(main())
