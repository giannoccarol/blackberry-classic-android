# 2026-12-06: eMMC write protection, phase 0 dump

Phone: Classic SQC100-1, OS 10.3.3.3216, rooted, Development Mode on, USB to the PC.

## Starting point

Goal: Android on the Classic from the internal eMMC, chain-loaded from rooted BB10. First
question: is the eMMC write-protected?

## Root shell from the PC

- `blackberry-connect` with Java 7 authorizes the SSH key. With the system Java (26) it times
  out.
- SSH failed with "Connection closed" during key exchange with `+ssh-rsa`-style options: the
  client still picked ecdh and aes-gcm. Forcing `diffie-hellman-group14-sha1`, `aes128-ctr`,
  `hmac-sha1` and `ssh-rsa` works (`tools/q20-ssh.sh`).
- `/base/bin/__root` gives root, reading commands from stdin.
- A C probe built with `qcc` and copied to `/accounts/devuser` could not run as root:
  pathtrust, "Operation not permitted", also through `on -u` and `/bin/sh`. `python3.2`
  refuses `-c` as root. Running `/base/usr/bin/python3.2` as `100:132` (devuser +
  Disk_Drivers) with a script file works, and `ctypes` reaches `devctl`.

## Write protection

Before sending anything to the driver, we pulled `devb-sdmmc-rim-msmsdcc` and disassembled
the devctl handlers, to know which actions write (details in
[hardware/emmc.md](../hardware/emmc.md)). Then `tools/emmcprobe/emmcprobe.py -g`:

- boot areas: permanent WP, both; boot config locked;
- user area: permanent WP disabled forever, no power-on WP, 938 of 940 groups unprotected,
  groups 3-4 (an unnamed region at 48-80 MiB) with temporary WP.

The first scan stopped with EINVAL on the last request: it asked for 32 groups past the end
of the disk. Clamping the length fixed it. The bit order of the CMD31 answer was checked by
asking from group 3 and from group 4: the lowest two bits are the first group asked.

Conclusion: the bootloader cannot change, everything else can. Android on the eMMC is
possible, and a write fence in the kernel is required.

## Phase 0 dump

`tools/phase0/dump.sh` copies every region before user0 and both boot areas over SSH at about
3.7 MB/s, and compares `cksum` on the phone and on the PC for each region. Then `/proc/boot`
as a tar, process arguments, system page, `/dev` and the system log. The copy stays on the PC,
outside git.

Result:

- All ten eMMC regions (1.4 GB) matched on the first try, nvram0 and cal_work0 included, even
  though BB10 writes to them. The link ran faster than the first test, about 7 MB/s.
- First `/proc/boot` attempt was wrong: `cd /proc/boot && tar -cf - .` started archiving the
  whole root file system (`/apps`, `/.seed`, ...). Stopped at 500 MB and deleted. `/proc/boot`
  has 100 symlinks, and archiving "." did not stay inside it. Passing the regular files
  explicitly (`find . -type f`) gives 550 files, 23 MB.
- `pidin syspage=all` only prints the header on BB10. Each section has to be asked by name
  (`asinfo`, `hwinfo`, `intrinfo`, ...). `asinfo` already lists the reserved RAM areas
  (smem, q6_fw, lpass, tz, efs): input for the RAM map.

## Phase 0 analysis on the PC

- `/proc/boot` is the early boot image only: boot scripts, PMIC, regulator, LED, thermal and
  power configs. The display, keyboard, touch, sensor, audio and Wi-Fi configs live in the
  OS file system (`/base`, `/etc`).
- That file system cannot be read from the os0 copy. os0 starts with a plain QNX6 superblock
  (1 KiB blocks, 500 MiB), but no directory block is in plain text, and the config strings
  only appear as broken fragments. First guess was encryption; the fragments look more like
  compressed data (corrected later the same day). `/base` is mounted from `os0t179`, a window
  that starts at 12 MiB with a `rimh fs-os` header, so the real layout is still **unknown**.
  A QNX6 reader written for this was dropped, since it could not be tested on a readable
  image.
- The system log and the driver command lines gave most of the parts and some wiring:
  [hardware/inventory.md](../hardware/inventory.md). Wi-Fi and Bluetooth are a Broadcom
  BCM4334, not the Qualcomm WCN3660 assumed in the first plan.
- The system page gave the RAM map: [hardware/ram-map.md](../hardware/ram-map.md). The modem
  sits at 0x88400000, unlike Android MSM8960 phones, and a 31.8 MiB area at 0x86433000 is not
  named.
- The panel is powered by the bootloader and BB10 skips its init ("SPLASH screen is active"),
  which fits the plan of reusing the screen as BB10 leaves it.

## Configs from the running phone

`dump.sh config` copied `/base/etc`, `/base/scripts`, the board HALs and drivers, the mount
table, the root package files and the `deckard` installer package (read-only, about 20 MB).

- Keyboard: 6x8 matrix with HID codes, trackpad click in the matrix, trackpad on I2C bus 2.
- Touch is on I2C bus 11 at 0x67. The first inventory said bus 2, from a power manager client
  name in the log; the mtouch config is the better source, and the inventory is fixed.
- All motion and light sensors are on I2C bus 12, with their addresses.
- The root helper is a system data package with an rcfs image mounted over `/base/bin` by
  the activator: [bb10-boot.md](../bb10-boot.md).

## Board HALs and the board info library

- Files in `/proc/boot` have no section headers, so readelf shows no symbols.
  `tools/analysis/dynsyms.py` reads the dynamic symbols through the program headers
  (GNU hash included).
- `gpio_get_id()` in `libhwio-msm8960.so.1` does not take a name: it looks a 32-bit ID up in
  17-byte records (ID at +13, board revision range at +10/+11, pin at +0). The table is
  mapped from the `hwioconfig` RAM page the bootloader fills; no file holds it.
- `libgetboardinfo.so.1` holds the I2C table of every BB10 board: 32-byte records with a
  64-bit board mask, name, device ID, bus, address and revision range. The ClassicROW mask
  comes from the board table (40-byte records, HW ID 0x9600270A). Decoded with
  `tools/analysis/boardinfo_i2c.py`; every entry we could check elsewhere matched.
- New: trackpad on i2c2 at 0x3B, backlight on i2c9 at 0x31, cameras on i2c4, temperature
  sensors, fuel gauge and wireless charging on i2c3. The Wi-Fi driver logs WLAN_EN = 79 and
  WLAN_INT_N = 42.

## The bootloader GPIO table

- The phone's `dd` cannot read `/dev/mem` past 2 GiB (32-bit offsets, "Invalid argument").
  A Python reader did not work either: python3.2 run as root refuses scripts outside the
  trusted paths, also from stdin. It was dropped.
- `pidin -p PID mem` of the keypad driver shows `/dev/mem @2896f000 (80281000)`: the page is
  mapped in its address space, below 2 GiB, so `dd if=/proc/PID/as` reads it.
- The page has four `HWIO` sections. The 17-byte records are the `gpio_get_id()` table
  (`tools/analysis/hwioconfig.py`). IDs are small numbers, not name hashes.
- Trackpad pins from the keypad driver: ONM_SHDN = ID 214 = GPIO 11, ONM_RST_N = ID 212 =
  GPIO 18, ONM_MOTION_N = ID 213 = GPIO 7. Cross-checks: touch reset ID 21 = GPIO 89 (as
  logged), ID 429 = GPIO 98 (the USB OTG pin of the regulator config).
- `libwlansdio.so` (copied) only wraps `libsdio-msm8960.so`, which picks the SDCC.

## Drivers

- The phone's grep does not match inside binaries, so `dump.sh drivers` copies `/base/bin`,
  `/base/sbin`, `/base/lib/dll`, `/base/usr/sbin` and `libsdio-msm8960.so` (66 MB) and the
  search runs on the PC.
- Drivers that name their pins: Bluetooth (BT_EN 93 = GPIO 80, BT_REQ_AP_WAKE 94 = 15,
  BT_WAKE_GPIO 95 = 38), camera (CAM_PWR_EN 215 = GPIO 78; three more IDs are not in the
  Classic table), audio (SPARK_INT_N 92 = GPIO 43, SPARK_CLOCK pad 281 = GPIO 52). So the
  "spark" device at i2c9/0x40 is the audio chip.
- `libsdio-msm8960.so` only names SDC4 in its debug messages: Wi-Fi on SDCC4, inferred.
  `pidin mem` of io-pkt shows a 16 KiB mapping at 0x124C2000, which is no SDCC base in the
  kernel's MSM8960 list.
- Fixed: the microSD "base" 0x12182000 from the system page is SDC3's BAM block; the
  controller is at 0x12180000.

## Naming the pins

- `tools/analysis/gpioids.py` decodes each PLT stub to its GOT slot and symbol, finds every
  call to `gpio_get_id()` / `pad_get_id()`, the constant loaded into r0 (also through
  `movw r6, #id; mov r0, r6`), and the strings built after the call. It reads the
  section-less `/proc/boot` files too, from DT_JMPREL.
- Checked against what was already known: trackpad, Bluetooth and Wi-Fi IDs come out the
  same as by hand.
- Named this way: NFC (interrupt 106, reset 72, wake 68), SlimPort bridge (interrupt 23,
  cable detect 24, reset 39, power-down 107), USB host 5 V (19), USB over-current (35), camera
  1.8 V (22), audio chip reset (2), JTAG detect (55), display panel line (97), and on the
  PMIC side the side keys, power key, card and SIM detect, USB ID, USB power and the
  backlight supply.
- 8 MSM pin IDs are loaded by no copied driver. The sensor drivers take their pin ID from a
  config structure, so the sensor and hall interrupts are probably there. `/base/lib` (103
  MB) was copied too for this search; none of the 8 IDs is in it.

## Hook test, steps 1 and 2

- The rcfs name hash was not a CRC: the lookup in fs-rcfs.so computes the ELF hash of the
  name and folds it to 16 bits. It matched all six names of `sys.data.getroot`'s image.
- First mount failures: `-T rcfs` gives "Invalid argument" (wrong option; the installer
  uses `-r -t rcfs`), then "unsupported compression buffer size" until the superblock got
  its last field, 0x4000.
- Pathtrust: root cannot run files from an rcfs mounted by hand, ours or a copy of
  `sys.data.getroot`'s, but can run them from the activator's mount. The package route
  remains the way in.

## Hook test, step 3 (stopped)

- The official installer route works (unsigned module enabled by the root), once the job
  file is created with `umask 000`.
- Installing `sys.data.hooktest` with a mount on `/base/bin` unmounted
  `sys.data.getroot`: root lost. devuser cannot write installer jobs, so it cannot put
  root back; Term49's `install.sh` can. A copy of the recovery folder made while trying
  was deleted again so that `install.sh` finds the state it expects.
- Still untested: whether root may run `nvutil` from the installer's mount, and whether
  the package is mounted at boot.

## Hook test, step 3 (end)

- Term49 cannot restore root: its group may not write installer jobs. `install.sh` runs at
  boot as BlackBerry World's user; a reboot restores root.
- After the first reboot `sys.data.hooktest` was registered but not mounted, and the
  setuid-root helpers were refused. Uninstalled through the installer with `g_nto`; the
  uninstall unmounted `/base/bin` too. After a second reboot root worked again and the test
  files were deleted from the phone.
- Development Mode turns off at every reboot; without it the phone shows up at a different
  USB address (169.254.13.81 instead of 169.254.0.1).

## The ROM's boot hook

- BlackBerry World's `native/lib` (world-writable since the phone was rooted) holds a 7 KB
  `libslog2.so.1`. Its strings show a proxy: `dlopen` of `/proc/boot/libslog2.so.1`, two
  forks, `execl /bin/sh /var/rootdata/install.sh`.
- `AppWorldService` starts in `bslauncher`'s autostart group 0x80, 2 min 16 s after
  power-on; the first group (0x11) starts at 56 s.

## Our hook

- The first-launch service was the first choice, but its service entry sets no
  `LD_LIBRARY_PATH`; on the running phone such services get the system path only. `Proxi`
  (Blend, group 0x11) has `app/native/lib` first.
- `Proxi` uses `BIND_NOW`: a proxy with only `Proxi`'s seven `slog2` imports would break it
  if any library in its tree imports another one. The generated proxy forwards all 14.
- Tested as devuser with Python, installed, rebooted: `Proxi` loaded it 64 s after boot,
  Blend runs normally.
- Development Mode was toggled once instead of a reboot (it stopped Blend's services, not
  related to the proxy), and right after the real reboot the first SSH login was refused
  until `blackberry-connect` was run again.

## Phase 1 started

- Loader probes: own code runs from a root-started devuser process, physical RAM is
  readable, an interrupt handler of ours runs in SVC mode ([phase1/loader.md](../phase1/loader.md)).
- Kernel base: the Lumia MSM8974 tree no longer builds for MSM8960 (missing base code);
  chosen LineageOS `android_kernel_sony_msm8x60` lineage-18.1 instead
  ([phase1/kernel.md](../phase1/kernel.md)).
- Research links (MSM8960 devices and kernels):
  - https://github.com/LineageOS/android_kernel_sony_msm8x60 (lineage-18.1; binder
    11839c35, memfd 504ee1e0, getrandom 90aafee5)
  - https://github.com/LineageOS/android_kernel_samsung_d2
  - https://github.com/LineageOS/android_device_sony_blue-common/tree/lineage-18.1
  - https://github.com/TheMuppets/proprietary_vendor_samsung/commit/714323b48cc7df0aa82c29edbbccbd0741319c75
  - https://github.com/torvalds/linux/tree/master/arch/arm/boot/dts/qcom
  - https://github.com/BBAndroids, https://github.com/bb10root/playbook-linux,
    https://github.com/jarocks/samsung-ams309pw

## Classic kernel

- `classic` branch of the kernel: simplefb with platform data, `board-classic.c`,
  `classic_defconfig`; zImage builds ([phase1/kernel.md](../phase1/kernel.md)).
- Build fixes on the way: smem address defined in the board file (0x80000000, as on blue),
  a console font chosen, and three Sony parts left out because they link against data in
  Sony's board file (camera sensors, VPE, PM8921 BMS).
- `tools/phase1/fbprobe.sh` written; its first run, with the screen off, stopped as intended
  without touching the display registers.

## Display registers

- First read with the screen on: every MDP register gave 0x00004000. The address was right
  (BB10's HWIO table says MDP is at 0x05100000): BB10 switches MDP off while the picture is
  still. fbprobe now watches MMSS_CC and reads MDP and DSI only while their clocks are on.
- With a list scrolled by hand: DSI command mode, 2 lanes, one 720x720 32-bit layer on pipe
  RGB1 at an SMMU address; through the SMMU page table that buffer is physical 0x8F000000,
  contiguous. With the picture still, MDP was on in 0 of 26949 samples; while scrolling, in
  all of them in one run and in 1 of 23697 in another. Details in
  [hardware/display.md](../hardware/display.md).
- The screen timeout was set to 5 minutes on the phone for these reads.

## DSI PLL and the board file display

- `dsiprobe.py`: 20 s of clock sampling, 33 distinct states. BB10 switches MDP registers,
  MDP core, DSI link and DSI PLL each on its own; the PHY settings stay. The DSI PLL is off
  whenever the link clocks are off, so Linux has to be able to start it.
- Board file, third commit: clocks and PLL back on with BB10's values, MDP SMMU bypass,
  pipe RGB1 on our buffer, overlay 0 sent every 50 ms. Builds, untested.

## First writes to the display path (from BB10)

- `kicktest.py` (clocks on, PLL, test picture, overlay kick): stopped at the first check,
  MDP did not answer; nothing drawn.
- `clkdiag.py` (one clock bit, read back): writes work and MDP answers, but BB10's clock
  driver rewrites the register from its own copy, and our clean-up made it fail to turn on
  cc_mdp_clk (BB10 log, 16:58:01). BB10 then polled the panel status every 20 s; the panel
  answered. Then the screen went black, switching on and off, and SSH and the USB network
  dropped. Forced power-key reset at 17:01 (BB10's reset log: user forced, no watchdog);
  clean boot, no display errors, root back. Lesson: no display-clock writes while QNX runs.
  The test moves to the loader.

## Loader written (PC only)

- Prior art checked: bb10root/playbook-linux (forked from Psyden57/playbook-linux) starts
  Linux on the PlayBook before QNX, in place of the boot image, so it has nothing on
  stopping a running QNX; it leaves the OMAP watchdog running.
- `tools/loader`: `takeover.S` (both cores, page table switch, caches, copies with sums,
  jump), `plan.py` (memory plan, ATAGS, banks, page table, parameter block), `loader.py`
  (dry run by default), `crumbs.py`; 21 tests pass on the PC. No ARM emulator here (QEMU
  is not installed), so the assembly is checked by tests on its build output only.

## Loader dry run

- `loader.py` without `--go` on the phone: contiguous buffers, the executable second
  mapping and every read-back work; same physical addresses on two runs. QNX untouched.
- The progress word's first address held BB10 data; moved to 0xbfe00000 after a scan of
  the preserved memory (`pmemscan.py`).

## Initramfs

- `tools/initramfs`: mksh, toybox and 14 bionic libraries from the Lumia 930's LineageOS
  18.1 recovery ramdisk, our `/init`, device nodes through `gen_init_cpio` (2.4 MB).
  `gen_init_cpio` cannot take paths with spaces: files are staged in the output directory.
- Kernel: devtmpfs on (`classic` branch). USB needs more than expected: the OTG driver
  wants clocks from a clock framework the board file does not start, the PHY regulators,
  and the cable state from the PMIC.

## First real start

- `go.sh` started the loader at 17:56:55 (cable out, screen on). BB10's picture froze, the
  apps watchdog reset the phone about 40 s later, then BB10's `reset_cause` forced a hard
  reset ("hard reset following soft reset"), which wiped RAM: progress word, work area and
  copies all gone. QNX did stop; where our run stopped is not known.
- After the restart: Development Mode off, first SSH refused until `blackberry-connect` was
  started again (now written in the workspace AGENTS.md).

## Second real start (reset at 0x109)

- Frozen picture, watchdog reset about 57 s after the start (47 s the first time, without
  the loader's watchdog kick at 0x107): probably reached 0x107. No reset at 0x109: stopped
  in the copies or the final invalidate, or PS_HOLD does not reset from there. The reset on
  purpose now adds the watchdog set to bite at once.

## Third real start: takeover.S reaches the jump

- Reset at 0x109 with the watchdog: restart about 10 s after the cable was pulled, QNX boot
  time 11 s after the loader started. The takeover works up to the jump; PS_HOLD alone
  does not reset from there. The problem is in the kernel's start.
- After that restart `/base/bin/__root` answered "Operation not permitted" (a normal
  restart fixes it).

## Fourth real start (kernel reset at map_io)

- Watchdog reset 66 s after the loader started: `map_io` not reached. Next run without the
  decompressor: `--image` puts the uncompressed Image at 0x80208000.

## Next

- USB in the kernel (dummy clocks plus the real USB clocks, dummy regulators, cable state
  from the PHY, the three USB devices in the board file).
- Find where the run stops: reset on purpose (PS_HOLD) at a chosen step of takeover.S, of
  the kernel and of /init; an immediate reset means that step was reached.
- The apps watchdog: how BB10 kicks it, so that Linux can.
- Hook action: wait for root, start the loader, escape key.
- Last 8 pin IDs: follow the sensor config structure, or read the pins' state on the phone.
- Check that crypto domain 0 files on user0 are plain sectors on uda0.
