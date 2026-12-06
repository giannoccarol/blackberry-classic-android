#!/usr/bin/env bash
# Phase 0: read-only copy of everything Android must never lose or must learn from.
#
#   tools/phase0/dump.sh OUTDIR [emmc] [boot] [info] [config] [hwio] [drivers]
#
# With no step names it runs all six.
#
# Copies, from a rooted BlackBerry Classic running BB10:
#   - every eMMC region before user0 (RIM partition table, nvram0, cal_work0, the unnamed gap
#     with the write-protected groups, dmi0, os0, os1, radio0) and the two boot areas;
#   - the boot image file system /proc/boot (board configs, drivers, HALs) as a tar;
#   - process list with arguments, system page, /dev listing and the system log;
#   - the OS configs and scripts (/base/etc, /base/scripts), the board HALs and drivers, the
#     mount table and the root package listing. The OS file system is not readable as plain
#     QNX6 from the os0 copy (compressed, maybe encrypted), so these come from the running phone;
#   - the bootloader's GPIO table (`hwioconfig` RAM page), read through the address space of a
#     driver that maps it (/proc/PID/as), since the phone's dd cannot seek past 2 GiB in /dev/mem;
#   - the OS drivers and services (/base/bin, /base/sbin, /base/lib/dll, /base/usr/sbin) and
#     the SDIO library, to read the GPIO IDs and bus choices the drivers make. About 65 MB.
#
# Only reads: dd from the /dev/emmc nodes, tar, cat, pidin, ls, slog2info. Each region is checked
# with cksum on the phone and on the PC; a region that BB10 writes while we copy (nvram0,
# cal_work0) may need more than one try.
#
# OUTDIR gets serial numbers, calibration and keys of THIS phone. Keep it private and out of git.
set -euo pipefail

tools=$(cd "$(dirname "$0")/.." && pwd)
out=${1:?usage: $0 OUTDIR [emmc] [boot] [info] [config] [hwio] [drivers]}
shift
steps=${*:-emmc boot info config hwio drivers}
mkdir -p "$out"
cd "$out"

log() { printf '%s %s\n' "$(date +%T)" "$*" | tee -a dump.log >&2; }
root() { "$tools/q20-root.sh"; }

# name  node  skip  count   (64 KiB blocks; count "-" = whole node)
# The two uda0 slices fill the holes between named nodes, so together the list covers
# LBA 0 to 2883584 (start of user0) without gaps on the Q20 (OS 10.3.3.3216).
regions=(
  "uda0-lba0-127          /dev/emmc/uda0      0    1"
  "nvram0                 /dev/emmc/nvram0    0    -"
  "cal_work0              /dev/emmc/cal_work0 0    -"
  "uda0-lba81920-196607   /dev/emmc/uda0      640  896"
  "dmi0                   /dev/emmc/dmi0      0    -"
  "os0                    /dev/emmc/os0       0    -"
  "os1                    /dev/emmc/os1       0    -"
  "radio0                 /dev/emmc/radio0    0    -"
  "boot0                  /dev/emmc/boot0     0    -"
  "boot1                  /dev/emmc/boot1     0    -"
)

ddcmd() { # node skip count
  local c="dd if=$1 bs=65536 skip=$2"
  [ "$3" = "-" ] || c="$c count=$3"
  echo "$c 2>/dev/null"
}

dump_emmc() {
  local r name node skip count try ok local_sum phone_sum
  for r in "${regions[@]}"; do
    read -r name node skip count <<<"$r"
    ok=0
    for try in 1 2 3; do
      ddcmd "$node" "$skip" "$count" | root > "$name.img"
      local_sum=$(cksum < "$name.img" | awk '{print $1, $2}')
      phone_sum=$(echo "$(ddcmd "$node" "$skip" "$count") | /usr/bin/cksum" | root | awk '{print $1, $2}')
      if [ "$local_sum" = "$phone_sum" ]; then ok=1; break; fi
      log "$name: try $try differs (pc $local_sum, phone $phone_sum)"
    done
    if [ $ok = 1 ]; then
      log "$name: OK $(stat -c %s "$name.img") bytes, cksum $local_sum"
    else
      log "$name: NOT VERIFIED (BB10 is probably writing to it)"
      fail=1
    fi
  done
}

dump_boot() {
  # Regular files only. /proc/boot also holds symlinks, and the phone's tar follows them:
  # archiving "." once pulled in the whole root file system.
  log "copying /proc/boot (regular files)"
  echo 'cd /proc/boot && /usr/bin/tar -cf - $(find . -type f)' | root > proc-boot.tar
  echo "ls -l /proc/boot" | root > proc-boot-listing.txt
  log "proc-boot.tar: $(tar -tf proc-boot.tar | grep -vc '/$') files, $(grep -c '^-' proc-boot-listing.txt) regular files on the phone"
}

dump_info() {
  log "system information"
  echo "pidin arg" | root > pidin-arg.txt
  # "syspage=all" only prints the header on BB10: ask for each section
  echo 'for s in system qtime callout cpuinfo cacheattr intrinfo smp pminfo asinfo hwinfo typed_strings strings mdriver; do echo "== $s"; pidin syspage=$s; done' \
    | root > pidin-syspage.txt 2>&1
  echo "ls -lR /dev" | root > dev-listing.txt 2>&1
  echo "slog2info" | root > slog2info.txt 2>&1
}

dump_config() {
  log "copying /base/etc and /base/scripts"
  echo 'cd / && /usr/bin/tar -cf - base/etc base/scripts' | root > base-etc-scripts.tar
  log "base-etc-scripts.tar: $(tar -tf base-etc-scripts.tar | grep -vc '/$') entries"

  log "copying board HALs and drivers"
  echo 'cd / && /usr/bin/tar -cf - base/lib/dll/bkltHAL-classic.so base/lib/dll/bkltHAL-classicrow.so \
    base/usr/lib/graphics/msm8960/displayHAL-classic.so base/usr/lib/graphics/msm8960/displayHAL-classicrow.so \
    base/lib/libmtouch-synaptics.so.1 base/lib/dll/devnp-bcm4334.so base/lib/dll/devnp-bcm_dhd.so \
    base/lib/dll/vib-8960.so base/bin/keypad-pm892x base/lib/libwlansdio.so \
    $(find base/lib/dll -name "sensor-*.so")' \
    | root > board-bins.tar
  log "board-bins.tar: $(tar -tf board-bins.tar | grep -vc '/$') files"

  echo "df -k" | root > mounts.txt 2>&1
  echo 'ls -lR /apps/sys.data.getroot.*; cd /apps/sys.data.getroot.* && for f in META-INF/MANIFEST.MF assets/links assets/perms; do echo "== $f"; cat $f; echo; done' \
    | root > getroot-package.txt 2>&1

  log "copying the system data activator (how sys.data packages are mounted at boot)"
  echo 'cd / && /usr/bin/tar -cf - $(find base/usr/sbin -name "activator*" -o -name "sud*") base/usr/lib/python3.2/site-packages/deckard' \
    | root > activator.tar
  log "activator.tar: $(tar -tf activator.tar | grep -vc '/$') files"

}

dump_hwio() {
  # The keypad driver maps the bootloader page at physical 0x80281000 (asinfo "hwioconfig").
  local pid va
  pid=$(echo 'pidin -f an' | root | awk '/keypad-pm892x/ {print $1; exit}')
  va=$(echo "pidin -p $pid mem" | root | sed -n 's/.*@\([0-9a-f]*\) (80281000).*/\1/p' | head -1)
  if [ -z "$pid" ] || [ -z "$va" ]; then
    log "hwioconfig: mapping not found (pid '$pid', address '$va')"
    fail=1
    return
  fi
  log "hwioconfig: keypad-pm892x pid $pid maps it at 0x$va"
  echo "dd if=/proc/$pid/as bs=4096 skip=$((0x$va / 4096)) count=1 2>/dev/null" | root > hwioconfig.bin
  log "hwioconfig.bin: $(stat -c %s hwioconfig.bin) bytes"
}

dump_drivers() {
  log "copying /base/bin, /base/sbin, /base/lib/dll, /base/usr/sbin and libsdio-msm8960.so"
  echo 'cd / && /usr/bin/tar -cf - base/bin base/sbin base/lib/dll base/usr/sbin base/lib/libsdio-msm8960.so' \
    | root > drivers.tar
  log "drivers.tar: $(tar -tf drivers.tar | grep -vc '/$') entries, $(stat -c %s drivers.tar) bytes"
}

log "phase 0 dump into $out: $steps"
echo "uname -a" | root > uname.txt
fail=0
for step in $steps; do
  case $step in
    emmc) dump_emmc ;;
    boot) dump_boot ;;
    info) dump_info ;;
    config) dump_config ;;
    hwio) dump_hwio ;;
    drivers) dump_drivers ;;
    *) log "unknown step $step"; exit 2 ;;
  esac
done

sha256sum ./*.img ./*.tar ./*.txt 2>/dev/null > SHA256SUMS || true
log "done, SHA256SUMS written"
exit $fail
