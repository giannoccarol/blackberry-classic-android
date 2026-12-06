# Android on the BlackBerry Classic (Q20)

Goal: LineageOS 18.1 (Android 11) on the BlackBerry Classic SQC100, installed on the
**internal eMMC** (no microSD), started automatically every time the phone is switched on.

**Status: phase 0, research.** There is nothing to flash yet. Do not run anything from this
repository on a phone you are not ready to lose.

## How it will work

The bootloader of the Classic sits in the two eMMC boot areas, which are permanently
write-protected in hardware, and it only starts a signed BB10. So BB10 always boots first.
Android starts from there:

```
power on
  -> signed boot chain (unchanged)
  -> BB10, rooted
  -> early hook: hold a key to stay in BB10, otherwise go on
  -> loader: stops QNX and jumps into Linux 3.4
  -> Android from image files kept in the user0 partition of the eMMC
```

The escape key is part of the design: if Android breaks, the phone still reaches BB10 and the
images can be fixed or removed from there.

## What we know

Measured on a Classic SQC100-1 with OS 10.3.3.3216:

- Only the eMMC boot areas and the boot configuration are permanently write-protected. The
  user area has no permanent or power-on protection: nvram0, cal_work0, os0, os1, radio0 and
  user0 are all writable, so a Linux kernel that can write the eMMC must be fenced in.
  Details: [docs/hardware/emmc.md](docs/hardware/emmc.md).
- RAM layout and modem carve-outs: [docs/hardware/ram-map.md](docs/hardware/ram-map.md).
- Parts found so far (Synaptics touch, Broadcom BCM4334 Wi-Fi/BT, LIS3DSH, MPU3050, AMI306R,
  BH1761, OV8835, ANX7808, 720x720 Innolux DSI panel):
  [docs/hardware/inventory.md](docs/hardware/inventory.md).
- The root helper is a system data package that BB10 mounts over `/base/bin` at boot; the
  same mechanism is the candidate for the autostart hook: [docs/bb10-boot.md](docs/bb10-boot.md).
- A root shell from the PC works over the Development Mode USB link, with a workaround for
  BB10 pathtrust: [docs/bb10-access.md](docs/bb10-access.md).

## Phases

| Phase | Work | Status |
|---|---|---|
| 0 | Read-only: eMMC backup, BB10 board configs, hardware facts | in progress |
| 1 | Loader and kernel running from RAM: screen and USB shell, eMMC driver off | not started |
| 2 | eMMC driver with a write whitelist, tested read-only first | not started |
| 3 | Android images as files in user0, mapped with dm-linear | not started |
| 4 | LineageOS 18.1 device tree `blackberry/classic` | not started |
| 5 | Peripherals: Wi-Fi, audio, battery, sensors, BT, GPS, camera, modem last | not started |
| 6 | Autostart hook with the escape key | not started |

Exit tests and task lists: [docs/roadmap.md](docs/roadmap.md).

## How we work

The rules (phone safety, evidence, what never goes into git) are in [METHOD.md](METHOD.md).
Read them before contributing a tool or a finding. Day-by-day notes are in
[docs/journal/](docs/journal/).

## Layout

```
METHOD.md            rules of the project
docs/roadmap.md      phases, tasks, exit tests
docs/hardware/       verified hardware facts, each with its source
docs/journal/        dated lab notes, failures included
tools/               scripts and probes (read-only unless the name says otherwise)
results/             raw tool output behind the facts in docs/ (no serial numbers)
```

## Credits and license

See [CREDITS.md](CREDITS.md). Code in this repository is GPL-3.0 unless a file says otherwise.
The kernel will live in its own repository under GPL-2.0.
