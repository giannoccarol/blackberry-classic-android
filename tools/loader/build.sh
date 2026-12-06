#!/usr/bin/env bash
# Build takeover.bin (position-independent ARM code) and takeover.json (entry offsets).
#
#   LOS_TREE=/path/to/los18 tools/loader/build.sh [OUTDIR]     (default OUTDIR: tools/loader/out)
#   TOOLCHAIN=<cross prefix>  instead of LOS_TREE, e.g. arm-none-eabi-
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
out=${1:-$here/out}
if [ -n "${TOOLCHAIN:-}" ]; then
  tc=$TOOLCHAIN
else
  : "${LOS_TREE:?set LOS_TREE (LineageOS 18.1 tree) or TOOLCHAIN}"
  tc=$LOS_TREE/prebuilts/gcc/linux-x86/arm/arm-linux-androideabi-4.9/bin/arm-linux-androideabi-
fi
mkdir -p "$out"
"${tc}as" -march=armv7-a -o "$out/takeover.o" "$here/takeover.S"
"${tc}ld" -Ttext=0 -e cpu0_entry --no-undefined -o "$out/takeover.elf" "$out/takeover.o"
"${tc}objcopy" -O binary -j .text "$out/takeover.elf" "$out/takeover.bin"
"${tc}objdump" -d "$out/takeover.elf" > "$out/takeover.lst"
"${tc}objdump" -r "$out/takeover.o" > "$out/takeover.relocs"   # must hold no absolute relocation
# offsets from code_start, which is where the binary starts
"${tc}nm" "$out/takeover.elf" | awk '
  { a[$3] = strtonum("0x" $1) }
  END { printf "{\"cpu0_entry\": %d, \"cpu1_entry\": %d, \"code_size\": %d}\n",
        a["cpu0_entry"] - a["code_start"], a["cpu1_entry"] - a["code_start"], a["code_end"] - a["code_start"] }' \
  > "$out/takeover.json"
size=$(stat -c %s "$out/takeover.bin")
echo "takeover.bin: $size bytes; entries: $(cat "$out/takeover.json")"
