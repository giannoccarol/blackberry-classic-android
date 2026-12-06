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

Planned bases, credited here as soon as we take code from them:

- LineageOS 18.1 and the `hardware/qcom-caf/msm8960` HALs
  ([LineageOS](https://github.com/LineageOS), branches `lineage-18.1-caf-msm8960`).
- The 3.4 kernel for MSM8974 Lumias, which keeps the MSM8960 board code and has the
  Android 11 backports ([lumia-msm8974/android_kernel_nokia_msm8974](https://github.com/lumia-msm8974/android_kernel_nokia_msm8974),
  branch `lineage-18.1-martini`).
