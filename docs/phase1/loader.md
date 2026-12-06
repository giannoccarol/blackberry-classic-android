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

## Second core and watchdogs (read 2026-12-06)

`tools/phase1/cpuprobe.py`, raw output in
[results/cpuprobe-sqc100-1-10.3.3.3216.txt](../../results/cpuprobe-sqc100-1-10.3.3.3216.txt).

- QNX runs SMP on both Krait cores (`procnto-smp-instr`); BB10's power manager puts core 1
  to rest when idle (its SPM status changes over time) rather than taking it offline.
- **The clock interrupt goes to core 0 only**: our handler on vector 18 ran 498 times in
  0.5 s, all on core 0. QNX vector numbers are GIC interrupt IDs (vector 18 is GIC ID 18,
  enabled in GICD_ISENABLER0).
- **Every device interrupt targets core 0** (GICD_ITARGETSR); core 1 gets only QNX's IPIs and
  its own timer. GIC: one distributor at 0x02000000, 288 interrupts, 2 CPU interfaces.
- **The Krait power and timer blocks are hidden from QNX**: core 0 and core 1 ACC read all 0,
  every SAW2 register reads 0xa4, and core 0's timer block (0x0208A000, which BB10's
  watchdog process maps) reads 0 everywhere, counters included. TrustZone protects them.
  So the MSM8960 kernel's way of starting core 1 (writes to ACC) is not open to us, and
  neither is checking the apps watchdog's state from here. No violation was logged.
- BB10's `watchdog` process kicks the "AP" (Krait) watchdog and the charger's "thermal" one
  every 40 s; its PMIC watchdog and GPIO "kill switch" are not enabled on this phone. It
  can disable them itself (`-d <mask>`). The charger watchdog does not reset the phone: on
  expiry the charger falls back to autonomous mode (Linux disables it at probe). Whether
  the AP watchdog really bites will show in the first loader test: with QNX stopped nothing
  kicks it, so a reset some seconds later would be the answer (and a free way back to
  BB10 while testing).

Plan for core 1: point an unused device interrupt at core 1 and attach our handler to it;
core 1 then enters our code in SVC mode, like core 0 does with the clock interrupt, and
can be parked there (MMU off, waiting on a flag in reserved memory) right before core 0
jumps.

**Tested** with `tools/phase1/cpu1isr.py`, raw output in
[results/cpu1isr-sqc100-1-10.3.3.3216.txt](../../results/cpu1isr-sqc100-1-10.3.3.3216.txt):
GIC interrupt 47 (edge-triggered, non-secure group, free on the Classic) pointed at core 1
and made pending runs our handler **on core 1**. One more call came on core 0 right when
the handler was attached, before the interrupt was pointed at core 1: an old edge latched
on the unused line, delivered as soon as QNX enabled it. So the parking handler must check
the core number (MPIDR) and return at once on core 0. QNX ran on normally after both runs.

## Still to solve

- The second core: we can run our code on it (above); the parking code itself (MMU off,
  waiting on a flag) is still to write.
- Watchdogs: see above; the AP watchdog's state is unknown until the first loader test.
- Where the kernel and initramfs go: physical memory free of QNX and of the modem, audio
  and TrustZone areas ([ram-map.md](../hardware/ram-map.md)).
- An identity-mapped trampoline page for turning the MMU off.
- The display: the panel runs in DSI command mode and BB10 switches MDP's clocks off while
  the picture is still, and MDP reads through an SMMU whose page table is in QNX RAM. What
  Linux, or the loader just before the jump, has to set up is in
  [hardware/display.md](../hardware/display.md). Nothing in the display clocks can be
  touched while QNX runs: BB10's clock driver rewrites the clock registers from its own
  copy and fails when they differ (tested, see display.md).
