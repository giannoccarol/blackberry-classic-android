# Phase 1: initramfs

`tools/initramfs/build.py` makes `initramfs.cpio.gz` (2.4 MB, 2026-12-06) for the first
starts of Linux through `tools/loader`:

```sh
LOS_TREE=/path/to/los18 tools/initramfs/build.py --out OUTDIR
```

## Contents

- `/init`: `tools/initramfs/init.sh`, a shell script run by mksh.
- `/system/bin`: the bionic linker, `sh` (mksh), `toybox` with its 172 applet links
  (`mount`, `dmesg`, `devmem`, `ps`, `ls`...), `adbd` with `--adbd`.
- `/system/lib`: the 14 libraries they need, found by following `DT_NEEDED`.
- `/dev`: `console`, `null`, `tty0`, `kmsg`, `mem`, written into the archive by the
  kernel's `gen_init_cpio` (no root needed on the PC); devtmpfs is mounted over them.

The programs come unchanged from the recovery ramdisk of a LineageOS 18.1 build for the
Lumia 930: ARMv7 like the Classic, and already running on a 3.4 kernel with the same kind
of Android 11 backports. Credits in [CREDITS.md](../../CREDITS.md).

## What /init does

1. Mounts proc, sysfs, devtmpfs, tmpfs.
2. Writes **0x200** to the loader's progress word (0xbfe00000, read back from BB10 with
   `tools/loader/crumbs.py`): user space was reached, even if nothing shows on screen.
3. Prints a line to the kernel log and to the screen console.
4. If the kernel has the Android USB gadget (`/sys/class/android_usb/android0`): turns on
   an ACM serial function (USB ID 1d6b:0104), writes **0x201**, and keeps a shell on
   `/dev/ttyGS0`. On the PC: `screen /dev/ttyACM0`.
5. Keeps a shell on `/dev/tty0` too, for when the keyboard has a driver, and sleeps.

## USB in the kernel: not there yet

The kernel builds the MSM OTG, ci13xxx UDC and Android gadget drivers, but the Classic
board file registers none of their devices, and the OTG driver would not probe as is:

- it asks the clock framework for its clocks (`core_clk`, `iface_clk`, optional
  `alt_core_clk`, `phy_clk`), and the board file starts no clock driver: needs the MSM
  dummy clocks plus the real USB clocks turned on by register writes, as for the display;
- it asks for the PHY's regulators (`HSUSB_VDDCX`, `HSUSB_3p3`, `HSUSB_1p8`): the dummy
  regulator can stand in, the PMIC's rails stay as BB10 left them;
- on Sony's board it learns of the cable from the PMIC (`OTG_PMIC_CONTROL`): here it has to
  read it from the PHY (`OTG_PHY_CONTROL`) or be forced into peripheral mode.

Until then the first start can still be judged: the kernel log on the screen, and the
progress word after a reset.
