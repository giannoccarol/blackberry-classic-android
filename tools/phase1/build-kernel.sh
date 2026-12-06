#!/usr/bin/env bash
# Build the Classic's Linux 3.4 kernel (LineageOS android_kernel_sony_msm8x60 base).
#
#   tools/phase1/build-kernel.sh DEFCONFIG [OUTDIR]       e.g. blue_tsubasa_defconfig
#
#   KERNEL_SRC  kernel tree (default: the LineageOS 18.1 tree, kernel/blackberry/msm8960)
#   TOOLCHAIN   cross prefix (default: prebuilts arm-linux-androideabi-4.9 of that tree)
#
# Two things the modern host needs:
#  - the kernel tree must sit in a path without spaces (kbuild breaks on them);
#  - scripts/gcc-wrapper.py is Python 2, so CC is passed directly instead of through it,
#    and HOSTCFLAGS=-fcommon lets the 3.4 host tools build with a recent gcc.
set -euo pipefail
LOS=${LOS_TREE:-/home/lorenzo/Documenti/Projects/Jail/930/los18}
SRC=${KERNEL_SRC:-$LOS/kernel/blackberry/msm8960}
TC=${TOOLCHAIN:-$LOS/prebuilts/gcc/linux-x86/arm/arm-linux-androideabi-4.9/bin/arm-linux-androideabi-}
CFG=${1:?usage: $0 DEFCONFIG [OUTDIR]}
OUT=${2:-$PWD/kbuild-${CFG%_defconfig}}
case "$SRC$OUT" in *" "*) echo "kernel source and output paths must not contain spaces" >&2; exit 2;; esac

mk() { make -C "$SRC" O="$OUT" ARCH=arm CROSS_COMPILE="$TC" CC="${TC}gcc" HOSTCFLAGS=-fcommon "$@"; }
mkdir -p "$OUT"
mk "$CFG"
mk -j"$(nproc)" zImage 2>&1 | tee "$OUT/build.log" | grep -E "error:|warning: unused" || true
ls -l "$OUT/arch/arm/boot/zImage"
