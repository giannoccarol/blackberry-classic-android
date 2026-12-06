# Phase 1: kernel base

## Choice: LineageOS android_kernel_sony_msm8x60, branch lineage-18.1

- Linux 3.4.113 with board files (no device tree), for Sony's MSM8960/MSM8260A "blue"
  phones (Xperia T/TX/V). Last commit 2020-12-21.
- Has the Adreno A2xx part of kgsl (`drivers/gpu/msm/adreno_a2xx.c`), which the Classic's
  Adreno 225 needs.
- Already carries the backports Android 10/11 need: binder from android-4.19-q, `memfd_create`
  with `F_SEAL_FUTURE_WRITE`, `getrandom`, seccomp TSYNC (per the research below; to be
  confirmed when Android boots).
- Its LineageOS 18.1 device tree (`android_device_sony_blue-common`) uses the
  `hardware/qcom-caf/msm8960` HALs we already have.
- Local clone (shallow, for now) in the LineageOS 18.1 tree as `kernel/blackberry/msm8960`,
  where the Android build will want it; the workspace has a link to it. A fork with full
  history will be published when there are Classic changes.

## Build (verified 2026-12-06)

`tools/phase1/build-kernel.sh blue_tsubasa_defconfig OUTDIR` builds the Xperia V
configuration with the tree's GCC 4.9 (`arm-linux-androideabi-4.9`): zImage of 5 MB, no
errors. Two host fixes are needed and built into the script: the tree must not sit in a path
with spaces (kbuild fails on the workspace's own path), and `scripts/gcc-wrapper.py` is
Python 2, so `CC` is passed directly.

## Classic board (branch `classic`, built 2026-12-06)

Commits on top of the LineageOS tree, local for now (published with the fork):

- `drivers/video/simplefb.c`: the upstream simple-framebuffer driver, as already backported
  to our MSM8974 Lumia tree, plus platform data (`include/linux/platform_data/simplefb.h`)
  because this kernel has no device tree. Optionally follows a scanout register, for a
  display engine that moves its buffer.
- `arch/arm/mach-msm/board-classic.c`, machine `BLACKBERRY_CLASSIC`, number 3396 (the one
  Sony's blue boards already use in this tree; the loader passes it in r1, with ATAGS in r2).
  It maps the MSM8960 I/O, starts the GIC, MPM and timer, and registers simplefb only if the
  command line has

  ```
  classicfb=<phys>,<width>x<height>,<stride>,<format>[,mdp]
  ```

  The framebuffer is removed from Linux memory (`reserve` hook). No regulators, PMIC or
  eMMC. smem is at 0x80000000, as on the reference boards
  ([hardware/ram-map.md](../hardware/ram-map.md)).
- `arch/arm/configs/classic_defconfig`: blue_tsubasa with the Classic machine instead of
  Sony's, simplefb, framebuffer console with the 8x16 font, and MMC off (no eMMC driver until
  phase 2). Also off, because they need data from Sony's board file: the camera stack (Sony
  sensors; its VPE driver does not build without the Sony camera driver) and the PM8921 BMS.

`tools/phase1/build-kernel.sh classic_defconfig OUTDIR` gives a 4.9 MB zImage with one
machine record, no warnings in the new files. Nothing has run on the phone yet.

The `classicfb=` values come from the display registers, read by `tools/phase1/fbprobe.sh`
and `dsiprobe.py` ([hardware/display.md](../hardware/display.md)): BB10 shows a 720x720
`a8r8g8b8` buffer with a 2944-byte stride. simplefb alone is not enough: the panel is in
DSI command mode, so each new picture has to be sent by MDP, and MDP reads through an SMMU.
A third commit adds that to the board file, for `classicfb=...,mdp` (late initcall):

1. MDP, SMMU and DSI register clocks, MDP core, bus and vsync clocks on (set bits only);
2. DSI PLL: if not ready, control 1-19 with the values read while BB10's PLL ran, then
   control 0 = 1 and up to 10 ms for the ready bit;
3. DSI pixel, core, byte and escape clocks on, in the MSM8960 driver's order;
4. MDP SMMU contexts 0-1 of both SMMUs: translation off (bypass);
5. pipe RGB1: size, our buffer, stride, BB10's format and unpack pattern;
6. every 50 ms: if overlay 0 finished (or after 10 tries), clear and send it again.

It refuses to touch the display if the format is not `a8r8g8b8` or MDP's power switch is
off. It builds; it has not run on the phone (the loader is not ready). The `scanout_reg`
field of the simplefb platform data stays in the driver but the board no longer uses it.

## Rejected: our MSM8974 Lumia tree

`lumia-msm8974/android_kernel_nokia_msm8974` (3.4.113, lineage-18.1-martini) still has the
MSM8960 board files, but `msm8960_defconfig` no longer builds: 197 errors at first, 23 after
turning on `CONFIG_OF` and leaving out audio, video and charger drivers. What is left is the
MSM8960 base itself, rewritten or removed for MSM8974: `mach/ion.h`, `msm_sps.h`, RPM v1 sleep
ops, `setup_sched_clock`, memory topology. It also lacks A2xx kgsl. Porting all of it back
would cost more than starting from a kernel built for MSM8960 phones.

## Other MSM8960 devices (research, 2026-12-06)

| Device | SoC / GPU | Wi-Fi | Furthest LineageOS |
|---|---|---|---|
| Galaxy S III US (d2) | MSM8960 / A225, 2 GB | Broadcom BCM4334 | 14.1 official; kernel has a 15.0 branch |
| Xperia T/TX/V (blue) | MSM8260A / MSM8960, A225 | Qualcomm WCN3660 | 15.1 official, 17.1 unofficial, 18.1 branches |
| Xperia SP (huashan) | MSM8960T / A320 | Qualcomm | 15.1 official, 18.1 beta on XDA |
| RAZR HD/M | MSM8960 / A225 | WCN3660 | cm-14.1 branches |
| HTC One XL / One S | MSM8960 / MSM8260A, A225 | Qualcomm | cm-14.1 branches |

The Galaxy S III is the closest hardware match (BCM4334, 2 GB): a reference for Wi-Fi and for
Adreno 225 blobs (TheMuppets, from Verizon SCH-I535 KitKat firmware). Sony blue's 18.1 tree
uses the Xperia Z KitKat Adreno blobs and needs no graphics shim, only build flags
(`TARGET_USES_64_BIT_BINDER`, `TARGET_HAS_MEMFD_BACKPORT`, `TARGET_USES_C2D_COMPOSITION`,
and others listed in its BoardConfig).

Mainline Linux (2026): upstream device trees exist for MSM8960 CDP, Galaxy Express and
Xperia SP, with eMMC, SD, USB, keys and regulators working, but no display or GPU on any
MSM8960 phone yet. `brcmfmac` supports the BCM4334 over SDIO. Not a base for Android 11
here, but a reference.

BB10 hardware: no public kernel or board files for any MSM8960 BlackBerry. Related public
work found: the Passport (MSM8974) Android effort (BBAndroids), PlayBook Linux booted
from the QNX loader (bb10root/playbook-linux), a Q10 AMOLED panel driver written on a rooted
Q10 (jarocks/samsung-ams309pw). Read-only references for now.

Sources: LineageOS wiki data and kernel repositories on GitHub, TheMuppets vendor repos,
the upstream kernel tree and mailing lists; links in the journal entry of 2026-12-06.
