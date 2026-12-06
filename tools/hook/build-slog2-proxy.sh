#!/usr/bin/env bash
# Build the forwarding proxy for libslog2.so.1 (the boot hook vehicle, see docs/bb10-boot.md).
#
#   tools/hook/build-slog2-proxy.sh REAL_LIBSLOG2 OUTDIR
#
# REAL_LIBSLOG2 is a copy of the phone's /proc/boot/libslog2.so.1 (from tools/phase0/dump.sh),
# used only to list the functions to forward. Needs the BlackBerry Native SDK (source env.sh).
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
real=${1:?usage: $0 REAL_LIBSLOG2 OUTDIR}
out=${2:?usage: $0 REAL_LIBSLOG2 OUTDIR}
mkdir -p "$out"
python3 -I "$here/../analysis/dynsyms.py" "$real" \
  | awk '($4=="GLOBAL" || $4=="WEAK") && $3=="FUNC" {print $5}' \
  | xargs python3 -I "$here/proxygen.py" /proc/boot/libslog2.so.1 "$out/slog2proxy.c"
qcc -Vgcc_ntoarmv7le -shared -fPIC -O2 -Wall -o "$out/libslog2.so.1" "$out/slog2proxy.c"
echo "$out/libslog2.so.1"
