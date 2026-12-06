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

rcfs images: `rimh` header, superblock, inode table, names, data (layout in
`tools/rcfs/rcfs.py`). `sys.data.getroot`'s image has its header hashes at zero and no
verifier file, and `rcfs_verify` in fs-rcfs.so is a 6-byte stub: the rooted OS does not
check them (verified on the image, inferred for the driver). Two details the driver
enforces, found while testing: each inode carries a 16-bit hash of its name (ELF hash
folded to 16 bits, compared before the name on lookup), and the superblock ends with the
compression buffer size (0x4000), without which mount fails with "unsupported compression
buffer size".

## Risks

- If the activator stops on a bad entry, it may also skip `sys.data.getroot`: no more root,
  and devuser alone cannot remove the entry. Recovery would then need loader mode (bb10mt)
  or a reflash and a new root.
- If `nvutil` hangs, boot stops in runlevel 1. The test script must only write one line.

## Test plan and results

1. **Done.** `tools/rcfs/rcfs.py` reads `sys.data.getroot`'s image (all name hashes match)
   and builds images from a spec. The test image (`tools/hook/test.spec`) holds one file,
   `nvutil`, that appends a line to `/accounts/devuser/hooktest.log` and exits.
2. **Done, 2026-12-06.** On the phone, by hand, as root:
   - `mount -T rcfs ...` fails ("Invalid argument"); the installer's form works:
     `/base/bin/mount -r -t rcfs IMAGE DIR`, `/base/bin/umount -f DIR`.
   - Our image mounts at `/base/hooktest` and lists correctly (`-rwxr-xr-x root nto 357
     nvutil`). Running it as root: **"Operation not permitted"** (pathtrust).
   - A copy of `sys.data.getroot`'s own image, mounted by hand the same way, is refused
     too, while root runs `/base/bin/__root` from the activator's mount of that image.
     So pathtrust trusts the activator's mount, not the file: a package mounted by the
     activator at boot should be allowed to run (**inferred** from that precedent).
   Everything was unmounted afterwards.
3. On the phone, persistent: register a test package the way `sys.data.getroot` is
   registered, reboot, look for its line in the log, remove it.

## Unknown

- Whether the activator has finished mounting when `carriermgr` runs (it starts
  `activator.py` in the background).
- `sys.data.getroot` is registered in `/var/pps/system@0.0.775/installer@88.88.755/`
  (`registeredapps/applications`: `NAME.ID::ID,VERSION,,,GID,source::apk`, and
  `appdetails/applications`: a JSON copy of the manifest). Whether the activator needs
  anything else is unknown.
- Whether a package we register ourselves gets activated, and then trusted, like
  `sys.data.getroot` (step 3).
