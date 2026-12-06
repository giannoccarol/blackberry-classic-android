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
  (1 KiB blocks, 500 MiB), but no directory block is in plain text and none of the known
  config strings appear: the files are encrypted on the eMMC. A QNX6 reader written for this
  was dropped, since it could not be tested on a readable image.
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

## Next

- Disassemble the board HALs for the addresses and GPIOs still missing.
- Test a hook package that only writes to the log.
- Check that crypto domain 0 files on user0 are plain sectors on uda0.
