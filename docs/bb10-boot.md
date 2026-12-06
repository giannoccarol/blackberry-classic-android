# BB10 boot and where a hook can go

Phone: Classic SQC100-1, OS 10.3.3.3216. Date: 2026-12-06.
Sources: `/proc/boot` scripts, `/base/scripts/startup.sh`, the `deckard` Python package that
installs and mounts system packages, and the root package on the phone
(`tools/phase0/dump.sh boot config`).

## Boot order (verified, from the scripts)

1. The bootloader starts the signed boot image (`/proc/boot`, in os0): QNX kernel, then the
   early scripts (`start_mmc`, `start_pmic`, `start_logo`, `watchdog_script`, ...). They mount
   the eMMC, start the PMIC, backlight and watchdog services and show the splash screen.
2. `/base/scripts/startup.sh` runs the services by runlevel. Runlevel 0, in order:
   `bootinfo sdreader filesystem pathtrust logging rimbootupdate pps inprodflagcheck screen
   powerbrain mtouch bootprogress buttons bbauthengine perimeter authman rtc nfca modem
   activator hwinit wcncore battery ... bslauncher factorydebug hwinit2 mediadetection mplog
   resarb`. Runlevels 1 and 2 bring up audio, keypad, input, launcher, apps, Android runtime.
3. At the end, `startup.sh` runs `/base/scripts/boot_epilogue.sh`, which tells the launcher
   to start its delegates.

## How the root package gets in (verified)

The root helper `/base/bin/__root` comes from a **system data package**, `sys.data.getroot`
(Package-Type `system-data`, System-Data-Type `os_data`, persistence `permanent`). Its whole
content is a 32 KiB rcfs image and one line in `assets/links`:

```
mount:assets/data/fs1.rcfs:/base/bin:rcfs
```

The `activator` service (runlevel 0, right after `modem`) starts `activator.py`. For each
active system data package, `deckard/bar/unpackedbar.py` reads `assets/links` and runs
`/base/bin/mount` for every `mount:` line (inferred from the strings of the compiled module:
`data_exec_mount`, `malformed mount line`, `/base/bin/mount`). rcfs is a union file system: the files in the image
appear on top of the signed `/base/bin`. `df` on the phone shows the mount.

## Hook candidates (inferred)

The same mechanism can lay a file over any `/base` path. Our loader needs something that BB10
**executes** after the activator has mounted the packages:

- a script that `startup.sh` runs later from `/base/scripts`: `hwinit2_qc8960.sh` (service
  `hwinit2`, still in runlevel 0) or `boot_epilogue.sh` (end of boot);
- a launcher delegate or service config read after boot.

Earlier is better: less of BB10 is running, so less to stop before jumping to Linux. But a
broken early hook is also harder to escape.

## Unknown

- Whether the activator has finished mounting when `hwinit2` runs. `sud_start` starts
  `activator.py` in the background, so the order is not guaranteed by the script.
- What checks the rooted OS skips so that a self-made system data package is accepted, and
  how such a package is installed. `sys.data.getroot` claims RIM as author.
- Whether rcfs accepts a script over `/base/scripts`, and whether pathtrust lets it run.

These are the next things to test, on the phone, with a package that only writes a line
to the log.
