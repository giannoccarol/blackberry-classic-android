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

## The hook point (verified in the scripts)

`startup.sh`, service `carriermgr` (runlevel 1, after `activator`):

```sh
if [ -x "${BASEFS}/bin/nvutil" ]; then
    ${BASEFS}/bin/nvutil -c read -f /tmp/mep.bin NV_OSSTORE_MepData_NUM >/dev/null
    ...   # only acts further if /tmp/mep.bin was created
fi
```

`/base/bin/nvutil` does not exist on this phone (checked in the copy of `/base/bin`). A system
data package that adds `nvutil` to `/base/bin` therefore adds a file and replaces nothing,
and BB10 runs it as root at every boot. The file must return quickly (startup waits for it),
must not create `/tmp/mep.bin`, and should start the loader in the background.

Other "run if present" lines exist (`/base/usr/bin/sbversion` in service `logging`), but
they run before the activator, so a package cannot reach them.

## How a system data package gets installed (from bb10mt)

[bb10mt](https://github.com/bb10root/bb10mt) (bb10root, GPL-3.0) builds and installs these
packages offline, on the user file system opened from loader mode (`ubarutils.pas`):

- an unpacked package directory `/apps/sys.data.NAME.ID` with `META-INF/MANIFEST.MF`
  (`Package-Type: system-data`, `System-Data-Type: os_data`, `System-Data-Persistence:
  permanent`), `assets/links`, `assets/perms` and `assets/data/*.rcfs`;
- ownership 89:GID with a new GID from `/var/etc/id`, and a link in `/apps/gid2app`;
- entries in the installer's PPS objects (`/var/pps/system/installer/appdetails`,
  `registeredapps/applications`).

The activator reads the "registered apps catalog" (strings of `activator.pyc`), so the PPS
entry is what makes the package mount at boot.

rcfs images are not plain archives: header with zone ID and two SHA-256 hashes, superblock,
inode table, names, data in LZO chunks, and a verifier list with a SHA-256 per file
(`rcfs.pas`). bb10mt edits existing images and updates the verifier. Whether the rooted OS
checks those hashes against a signature is **unknown**.

## Risks

- If the activator stops on a bad entry, it may also skip `sys.data.getroot`: no more root,
  and devuser alone cannot remove the entry. Recovery would then need loader mode (bb10mt)
  or a reflash and a new root.
- If `nvutil` hangs, boot stops in runlevel 1. The test script must only write one line.

## Test plan

1. On the PC: an rcfs writer, checked by reading back `sys.data.getroot`'s image.
2. On the phone, not persistent: mount the test image over `/base/bin` by hand, run
   `/base/bin/nvutil` as root (does pathtrust allow it?), unmount. A reboot also undoes it.
3. On the phone, persistent: copy `sys.data.getroot`'s PPS entry format exactly, install the
   test package, reboot, look for its line in the log. Remove it the same way.

## Unknown

- Whether the activator has finished mounting when `carriermgr` runs (it starts
  `activator.py` in the background).
- Whether rcfs hashes are checked against a signature on this rooted OS.
- Whether pathtrust lets root run a file from an rcfs mounted over `/base/bin`.
- The exact PPS entry the activator needs (to be copied from `sys.data.getroot`'s).
