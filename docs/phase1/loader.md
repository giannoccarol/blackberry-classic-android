# Phase 1: loader feasibility

Goal of the loader: from a running BB10, put a Linux kernel and initramfs in RAM, stop QNX
(both cores, interrupts, MMU, caches, watchdogs) and jump to the kernel.

## What a process can do (verified 2026-12-06, OS 10.3.3.3216)

`tools/phase1/privprobe.py`, run by root as devuser:

```sh
on -u 100:132 -A io,allow,nonroot -A mem_phys,allow,nonroot -e PYTHONHOME=/usr \
    /base/usr/bin/python3.2 /accounts/devuser/privprobe.py
```

| Check | Result |
|---|---|
| Anonymous memory mapped `PROT_EXEC`, our bytes written and called | works: our own code runs |
| `ThreadCtl(_NTO_TCTL_IO)` | works |
| CPU mode before and after `ThreadCtl` (`mrs r0, cpsr`) | **USR** both times (cpsr 0x80000010) |
| `mmap_device_memory` of physical RAM, read-only (0x80281000) | works, reads the `HWIO` table |

The same results came without the `-A` options: a devuser process started by root with
`on` keeps these abilities.

So native code can run, and physical memory is reachable, but I/O privilege does not make
a thread privileged on QNX/ARM: user mode cannot turn off the MMU or caches, or mask
interrupts for the whole CPU.

## Privileged code (verified 2026-12-06)

`tools/phase1/isrprobe.py` attaches a 7-instruction handler to the system clock interrupt
(vector 18) for 0.2 s, from the same kind of process:

```sh
on -u 100:132 -A io,allow,nonroot -A interrupt,allow,nonroot -A mem_lock,allow,nonroot \
    -e PYTHONHOME=/usr /base/usr/bin/python3.2 /accounts/devuser/isrprobe.py
```

| Check | Result |
|---|---|
| `InterruptAttach(18, ...)` with `_NTO_INTR_FLAGS_END` | works |
| Calls in 0.2 s | 200 (the 1 kHz clock tick) |
| CPU mode inside the handler | **SVC** (cpsr 0x20000113) |
| Handler writes to the process's memory | works (the process's address space is mapped) |
| `InterruptDetach`, phone afterwards | works, no reboot |

So the loader can run its own code in the kernel's privileged mode. Its last step can be an
interrupt handler that never returns: mask interrupts, clean the caches, turn the MMU off
from identity-mapped code, and jump to the kernel.

## Still to solve

- The second core: QNX keeps running on it while the handler runs on one core. It has to be
  parked (for example with a handler on that core too, or by taking it offline first).
- Watchdogs left running by BB10, including TrustZone's (phase 1 in the roadmap).
- Where the kernel and initramfs go: physical memory free of QNX and of the modem, audio
  and TrustZone areas ([ram-map.md](../hardware/ram-map.md)).
- An identity-mapped trampoline page for turning the MMU off.
- The display: the panel runs in DSI command mode and BB10 switches MDP's clocks off while
  the picture is still, and MDP reads through an SMMU whose page table is in QNX RAM. What
  Linux, or the loader just before the jump, has to set up is in
  [hardware/display.md](../hardware/display.md). Nothing in the display clocks can be
  touched while QNX runs: BB10's clock driver rewrites the clock registers from its own
  copy and fails when they differ (tested, see display.md).
