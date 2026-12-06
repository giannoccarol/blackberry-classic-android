# Credits

People and projects whose work this repository uses or builds on.

- **HaRET** (handhelds.org) loaded Linux from a running Windows Mobile: the technique our
  loader uses, on older phones.
- **QNX Software Systems**: SDMMC devctl structures and constants from `hw/dcmd_sim_sdmmc.h`
  (Apache License 2.0), used in `tools/emmcprobe/`.
- **bb10root/bb10tools**: the copy of that header we read.
  [github.com/bb10root/bb10tools](https://github.com/bb10root/bb10tools)
- **bb10root/bb10mt** (GPL-3.0): how rooted BB10 builds and installs system data packages,
  and the rcfs format, read from `ubarutils.pas` and `rcfs.pas`. Basis of the hook plan in
  `docs/bb10-boot.md`. [github.com/bb10root/bb10mt](https://github.com/bb10root/bb10mt)
- **BlackBerry Native SDK 10.3.1** (host tools 10.3.1.12): `blackberry-connect` for the
  Development Mode SSH link, `qcc` to derive the devctl numbers.

- **LineageOS**, `android_kernel_sony_msm8x60` branch `lineage-18.1` (GPL-2.0), the 3.4
  kernel for Sony's MSM8960 phones with the Android 11 backports: base of our kernel
  branch `classic` ([LineageOS/android_kernel_sony_msm8x60](https://github.com/LineageOS/android_kernel_sony_msm8x60)).
- **Linux simple-framebuffer driver** (Stephen Warren and contributors, GPL-2.0), as
  backported to 3.4 in our MSM8974 Lumia kernel; we added platform data.
- **The phase 1 initramfs** (`tools/initramfs`) packs programs built from LineageOS 18.1 /
  AOSP sources for another ARMv7 phone, unchanged: **bionic** (the C library and linker,
  AOSP, BSD licences), **mksh** (Thorsten Glaser, MirOS licence) and **toybox** (Rob
  Landley and contributors, 0BSD); `adbd` (AOSP, Apache 2.0) only on request.

Planned bases, credited here as soon as we take code from them:

- LineageOS 18.1 and the `hardware/qcom-caf/msm8960` HALs
  ([LineageOS](https://github.com/LineageOS), branches `lineage-18.1-caf-msm8960`).
