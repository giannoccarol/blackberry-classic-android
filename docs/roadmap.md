# Roadmap

Each phase lists its tasks and the exit test that closes it (see [METHOD.md](../METHOD.md)).

## Phase 0: read-only groundwork

Nothing on the phone changes, apart from script files copied to `/accounts/devuser`.

- [x] Remote root shell from the PC, pathtrust workaround ([bb10-access.md](bb10-access.md))
- [x] eMMC write protection and layout ([hardware/emmc.md](hardware/emmc.md))
- [x] Backup of every eMMC region before user0 and of both boot areas, checked with cksum
      on the phone and on the PC (`tools/phase0/dump.sh`)
- [x] Copy of `/proc/boot`, process arguments, system page, `/dev`, system log
- [x] Hardware inventory from the boot configs, driver arguments and system log
      ([hardware/inventory.md](hardware/inventory.md))
- [x] Board configs read from the running phone: keyboard matrix, touch, trackpad and
      sensor buses and addresses
- [x] I2C bus and address of every device BB10 declares for the board, from the board info
      library; Wi-Fi and touch GPIOs from the log
- [x] Bootloader GPIO table (`hwioconfig`) copied and decoded; trackpad pins named
- [x] Drivers copied (`dump.sh drivers`): Bluetooth, camera and audio-chip pins named
- [x] Wi-Fi SDCC: SDC4 (inferred from `libsdio-msm8960.so`)
- [x] GPIO names from the drivers: 27 MSM pins and 9 PMIC-side pins named, 8 IDs left
- [x] RAM map from the system page ([hardware/ram-map.md](hardware/ram-map.md))
- [x] How the root package starts at boot ([bb10-boot.md](bb10-boot.md)): system data
      packages mounted over `/base` by the activator
- [x] Hook point found: `carriermgr` runs `/base/bin/nvutil` if present, and it is absent
- [x] rcfs writer on the PC, checked against `sys.data.getroot`'s image
- [x] Runtime test: our image mounts; pathtrust refuses hand mounts but trusts the
      activator's, so the package route should work
- [x] Persistent test: done; system data packages are not re-activated at boot on this ROM,
      and `/base/bin` conflicts with the root package (see bb10-boot.md)
- [x] Found what starts `install.sh` at boot: a proxy `libslog2.so.1` in BlackBerry
      World's `native/lib`, loaded by `AppWorldService` (~2 min 16 s after power-on)
- [x] Our own hook: forwarding proxy `libslog2.so.1` in Blend's `native/lib`, loaded by
      `Proxi` 64 s after boot; only writes a log line for now
- [ ] Hook action: start the loader (needs root, available ~2 min 20 s after boot) and
      the escape key

**Exit test:** backups verified, and `docs/hardware/` has a page per subsystem needed by
phase 1 (display, keyboard, USB, PMIC, RAM map).

## Phase 1: Linux from RAM

eMMC driver disabled in the kernel.

- [ ] Loader: from rooted BB10, load kernel + initramfs, stop QNX, jump
      ([phase1/loader.md](phase1/loader.md)): own code runs, physical RAM is reachable,
      our handlers run in SVC mode on core 0 and on core 1; `tools/loader` written and
      tested on the PC, not run on the phone yet
- [ ] Watchdogs left running by BB10 (including the TrustZone one) handled
- [ ] Kernel 3.4 for MSM8960 with a Classic board file; simplefb on the screen BB10 left on
      (base: LineageOS android_kernel_sony_msm8x60 lineage-18.1; board file, simplefb with
      platform data and `classic_defconfig` build; display read: DSI command mode, so the
      board file drives MDP (clocks, DSI PLL, SMMU bypass, frame every 50 ms), untested;
      [phase1/kernel.md](phase1/kernel.md), [hardware/display.md](hardware/display.md))
- [ ] USB gadget: serial console or adb shell from the initramfs (initramfs ready with an
      ACM shell, [phase1/initramfs.md](phase1/initramfs.md); the kernel's USB devices,
      clocks and PHY still to do)

**Exit test:** the phone shows the kernel log on screen and gives a shell over USB, then
a forced reboot brings it back to BB10.

## Phase 2: fenced eMMC

- [ ] msm_sdcc with a write whitelist built from the image file extents
- [ ] Test with writes disabled: every write outside the whitelist is refused and logged
- [ ] Read checks against the phase 0 backup

**Exit test:** reads match the backup sector for sector; writes outside the whitelist are
refused in a test run.

## Phase 3: Android images in user0

- [ ] Preallocated, contiguous image files for system, vendor, data, cache in user0
      (crypto domain 0, plaintext), created from BB10
- [ ] Extent list exported to the kernel; dm-linear devices on top
- [ ] Removal procedure from BB10 that gives the space back

**Exit test:** the initramfs mounts the images, and BB10 still boots and sees its files.

## Phase 4: LineageOS 18.1 device tree

Base: an existing 32-bit Krait LineageOS 18.1 tree, `hardware/qcom-caf/msm8960` HALs.

- [ ] `device/blackberry/classic`: fstab on dm-linear, init, keylayout for the keyboard and
      trackpad, SELinux permissive at first
- [ ] Adreno 225: kgsl A2xx support (missing in the msm8974 3.4 trees) and KitKat-era blobs
      with shims
- [ ] Vendor blob extraction script that reads from the user's phone or a donor image

**Exit test:** LineageOS boots to the launcher with GPU acceleration.

## Phase 5: peripherals

In this order: Wi-Fi (Broadcom BCM4334), audio, battery and charging (PM8921), sensors, Bluetooth,
GPS, camera, modem. The modem runs RIM firmware and may not be usable.

**Exit test:** each item has a pass/fail line in the journal with the test used.

## Phase 6: autostart

- [ ] Early hook in BB10 that starts the loader
- [ ] Escape key read before the loader runs; on failure, stay in BB10
- [ ] Uninstall: remove the hook from BB10 and the images from user0

**Exit test:** ten cold boots in a row reach Android; ten with the key held reach BB10.
