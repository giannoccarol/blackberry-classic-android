# Android on the BlackBerry Classic (Q20)

> **This work continues in [giannoccarol/bb2droid](https://github.com/giannoccarol/bb2droid)**,
> a fork of [meowingwhitey/bb2droid](https://github.com/meowingwhitey/bb2droid). bb2droid already
> hands the phone over from BB10 to Linux and boots Android from a microSD card; the fork adds the
> installation on the internal eMMC, a desktop installer for Linux and Windows, and Android 11.
> The research notes of this repository were imported there under `docs/research/`. This
> repository stays as the record of the earlier attempt and is no longer developed.

Goal: LineageOS 18.1 (Android 11) on the BlackBerry Classic SQC100, installed on the
**internal eMMC** (no microSD), started automatically every time the phone is switched on.

**Status: phase 1 (loader and kernel).** Phase 0 is done: backups, hardware map, root access
from the PC, a working boot hook. There is nothing to flash and nothing for end users yet.
Do not run anything from this repository on a phone you are not ready to lose.

## How it will work

The bootloader of the Classic sits in the two eMMC boot areas, which are permanently
write-protected, and it only starts a signed BB10. So BB10 always boots first, and Android
starts from there:

```
power on
  -> signed boot chain (unchanged)
  -> BB10, rooted
  -> boot hook, ~64 s after power-on (working: a library proxy loaded by a BB10 service)
  -> escape key: held = stay in BB10 (to do)
  -> loader: stops QNX from an interrupt handler in SVC mode, jumps into Linux 3.4 (in progress)
  -> Android from image files kept in the user0 partition of the eMMC
```

If Android breaks, the escape key still reaches BB10, and the images can be fixed or
removed from there.

## Where we are

Measured on a Classic SQC100-1 (board rev 11) with OS 10.3.3.3216.

**Phase 0, done**

- **eMMC**: only the boot areas and the boot configuration are permanently write-protected;
  everything else (nvram0, cal_work0, os0, os1, radio0, user0) is writable, so the Linux
  eMMC driver will need a write fence. [docs/hardware/emmc.md](docs/hardware/emmc.md)
- **Backup**: every eMMC region outside user0, checksummed on the phone and on the PC, plus
  the BB10 boot image, configs, drivers and libraries (kept private, never in git).
  [tools/phase0/dump.sh](tools/phase0/dump.sh)
- **RAM map**: 2 GiB, with the modem, audio DSP and TrustZone carve-outs.
  [docs/hardware/ram-map.md](docs/hardware/ram-map.md)
- **Hardware**: I2C bus and address of every declared part (touch, trackpad, backlight,
  sensors, NFC, SlimPort, cameras, audio chip, fuel gauge), the keyboard matrix, 27 of 35
  MSM GPIOs and 9 PMIC-side pins named from the bootloader's own table. Wi-Fi and Bluetooth
  are a Broadcom BCM4334, not Qualcomm. [docs/hardware/inventory.md](docs/hardware/inventory.md)
- **Display** (read in phase 1): 720x720 panel in MIPI DSI command mode, one 32-bit layer
  that MDP reads through an SMMU, clocks off while the picture is still.
  [docs/hardware/display.md](docs/hardware/display.md)
- **Root shell from the PC** over the Development Mode USB link, with the pathtrust
  workaround. [docs/bb10-access.md](docs/bb10-access.md)
- **Boot hook**: how this rooted ROM restarts root at every boot, why a system data package
  is not a usable hook here, and our own hook: a forwarding `libslog2.so.1` proxy in
  BlackBerry Blend's `native/lib`, loaded by its `Proxi` service 64 s after power-on, with
  Blend still working. [docs/bb10-boot.md](docs/bb10-boot.md)

**Phase 1, in progress**

- From a process started by root: our own code runs, physical RAM is reachable, and an
  interrupt handler of ours runs in the kernel's privileged SVC mode with the phone stable.
  That is the base of the loader's final jump. [docs/phase1/loader.md](docs/phase1/loader.md)
- Linux 3.4 for the Classic builds on the PC: LineageOS's kernel for Sony's MSM8960 phones,
  with a minimal Classic board file and simplefb to show the screen BB10 leaves on. Not run
  on the phone yet. [docs/phase1/kernel.md](docs/phase1/kernel.md)
- The board file also drives the display: clocks and DSI PLL back on, MDP SMMU in bypass,
  our buffer in BB10's layer, a frame sent every 50 ms. Builds; untested until the loader
  runs. Trying it from a running BB10 does not work: BB10's clock driver and ours fight
  over the same registers.
- Second core: QNX sends every device interrupt to core 0, but an unused interrupt pointed
  at core 1 runs our handler there; so both cores can be stopped. The Krait power, timer
  and watchdog registers read only from privileged mode.
- The loader is written and tested on the PC, and its dry run works on the phone
  (allocations, mappings, plan; QNX untouched): it stops QNX on both cores from two
  interrupt handlers, parks core 1, copies kernel, initramfs and ATAGS into place and
  jumps. First real start: QNX stopped, Linux did not show, the apps watchdog reset the
  phone; now finding where it stops. [docs/phase1/loader.md](docs/phase1/loader.md)
- The phase 1 initramfs is built (mksh, toybox, bionic; a shell on a USB serial port when
  the kernel has USB). [docs/phase1/initramfs.md](docs/phase1/initramfs.md)
- Next: USB in the kernel (clocks, PHY, gadget devices), and the first real start.

## Phases

| Phase | Work | Status |
|---|---|---|
| 0 | Read-only: eMMC backup, BB10 configs, hardware facts, root access, boot hook | done |
| 1 | Loader and kernel running from RAM: screen and USB shell, eMMC driver off | in progress |
| 2 | eMMC driver with a write whitelist, tested read-only first | not started |
| 3 | Android images as files in user0, mapped with dm-linear | not started |
| 4 | LineageOS 18.1 device tree `blackberry/classic` | not started |
| 5 | Peripherals: Wi-Fi, audio, battery, sensors, BT, GPS, camera, modem last | not started |
| 6 | Autostart from the hook, with the escape key | hook works; key to do |

Exit tests and task lists: [docs/roadmap.md](docs/roadmap.md). Day-by-day notes, failures
included: [docs/journal/](docs/journal/).

## Tools

| Tool | What it does |
|---|---|
| `tools/q20-ssh.sh`, `tools/q20-root.sh` | SSH to the phone with the algorithms BB10's OpenSSH 6.2 accepts; root shell through the root helper |
| `tools/emmcprobe/` | read-only eMMC probe: chip, EXT_CSD, write protection per group, partitions |
| `tools/phase0/dump.sh` | phase 0 copy: eMMC regions, `/proc/boot`, configs, drivers, GPIO table |
| `tools/analysis/` | read BB10 files on the PC: dynamic symbols of section-less ELFs, the per-board I2C table, the bootloader GPIO table, the GPIO IDs each driver asks for, string cross-references |
| `tools/rcfs/rcfs.py` | read and build BB10 rcfs images |
| `tools/hook/` | system data BAR builder, hook test material, generator and build script of the forwarding library proxy |
| `tools/phase1/` | loader feasibility probes (privileges, CPU mode, interrupt handler in SVC mode), display probes run only while the screen is on (MDP layer and SMMU mapping, clocks, DSI PLL and PHY), kernel build script |
| `tools/loader/` | the loader: takeover code (ARM assembly), memory and ATAGS planner, phone-side runner, PC tests |
| `tools/initramfs/` | the phase 1 initramfs: `/init` script, builder that packs mksh, toybox and bionic from a LineageOS 18.1 build |

Every tool that touches the phone says what it does in its first lines; probes are
read-only unless their name or header says otherwise.

## Requirements (to reproduce the research)

- A BlackBerry Classic on BB10 10.3.3, rooted with a setup that provides `/base/bin/__root`
  (`sys.data.getroot`) and the unsigned installer module.
- Development Mode on (it switches itself off at every reboot).
- On the PC: the BlackBerry Native SDK 10.3.1 host tools with Java 7 (`blackberry-connect`,
  `qcc`, `ntoarmv7-objdump`), Python 3.

## How we work

The rules (phone safety, evidence, what never goes into git) are in [METHOD.md](METHOD.md).
Read them before contributing a tool or a finding.

## Layout

```
METHOD.md            rules of the project
docs/roadmap.md      phases, tasks, exit tests
docs/hardware/       verified hardware facts, each with its source
docs/bb10-*.md       BB10 access and boot internals
docs/phase1/         loader and kernel work
docs/journal/        dated lab notes, failures included
tools/               scripts, probes and builders
results/             raw tool output behind the facts in docs/ (no serial numbers)
```

## Credits and license

See [CREDITS.md](CREDITS.md). Code in this repository is GPL-3.0 unless a file says otherwise.
The kernel will live in its own repository under GPL-2.0.
