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

## Next question: privileged code

On QNX, interrupt handlers attached with `InterruptAttach()` are called by the kernel, in
privileged mode, with the attaching process's address space (**inferred** from QNX
documentation, to be verified). A handler that only records `cpsr` and returns would show
it. If it holds, the loader's final step (MMU and caches off, jump) can run from such a
handler. A broken handler crashes the kernel, so the phone reboots: no data at risk, but
it is the first test that runs our code in kernel mode.
