#!/usr/bin/env python3
"""
hwioconfig.py - decode the GPIO table that the BB10 bootloader leaves in RAM.

The page (asinfo "hwioconfig", 0x80281000 on the Classic) is copied by
`tools/phase0/dump.sh OUTDIR hwio`. It holds sections, each with a 20-byte header:

    char magic[4] = "HWIO"; u32 type; u32 hw_id; u32 count; u32 size;  then `size` bytes

and the next section starts at (start + size + 23) & ~3 (from map_hwioconfig_entries() in
libhwio-msm8960.so.1, OS 10.3.3.3216).

- type 1: 17-byte records read by gpio_get_id(): pin at +0, board revision range at +10/+11,
  ID at +13. Bytes 1-9 and 12 are the pin settings (not decoded yet).
- type 2: 23-byte records, the second lookup of gpio_get_id(): value at +0 (pins outside the
  MSM TLMM, e.g. on the PMIC), revision range at +16/+17, ID at +19.
- types 0 and 3: pad settings, not decoded yet.

Drivers ask for a pin by ID. The names below were found in the drivers by the ID they load
right before the error message that names the pin (tools/analysis/strxref.py).

    hwioconfig.py hwioconfig.bin [REV]
"""

import struct
import sys

NAMES = {
    21: "TSCRN_RST_N (touch reset)",
    22: "TSCRN_INT_N (touch interrupt)",
    88: "WLAN_EN (Wi-Fi enable)",
    89: "WLAN_INT_N (Wi-Fi interrupt)",
    212: "ONM_RST_N (trackpad reset)",
    213: "ONM_MOTION_N (trackpad motion)",
    214: "ONM_SHDN (trackpad shutdown)",
    92: "SPARK_INT_N (audio chip interrupt)",
    93: "BT_EN (Bluetooth enable)",
    94: "BT_REQ_AP_WAKE (Bluetooth wakes the host)",
    95: "BT_WAKE_GPIO (host wakes Bluetooth)",
    215: "CAM_PWR_EN (camera power)",
    281: "SPARK_CLOCK (audio chip clock, pad ID)",
    429: "USB OTG supply enable (ldo config)",
}


def sections(data):
    o = 0
    while o + 20 <= len(data):
        magic, typ, hw_id, count, size = struct.unpack_from("<4sIIII", data, o)
        if magic != b"HWIO":
            return
        yield o, typ, hw_id, count, data[o + 20:o + 20 + size]
        o = (o + size + 23) & ~3


def main(argv):
    if len(argv) < 2:
        print(__doc__.strip(), file=sys.stderr)
        return 2
    data = open(argv[1], "rb").read()
    rev = int(argv[2]) if len(argv) > 2 else None
    for off, typ, hw_id, count, body in sections(data):
        print("section type %d at %#x: HW ID %#010x, %d records of %d bytes"
              % (typ, off, hw_id, count, len(body) // count if count else 0))
        if typ == 1:
            rows = []
            for k in range(count):
                r = body[17 * k:17 * k + 17]
                ident, = struct.unpack_from("<I", r, 13)
                if ident and (rev is None or r[10] <= rev <= r[11]):
                    rows.append((ident, r[0], r[10], r[11], r[1:10].hex(), r[12]))
            for ident, pin, lo, hi, cfg, extra in sorted(rows):
                print("  id %3d -> GPIO %3d  rev %d-%d  cfg %s %02x  %s"
                      % (ident, pin, lo, hi, cfg, extra, NAMES.get(ident, "")))
        elif typ == 2:
            for k in range(count):
                r = body[23 * k:23 * k + 23]
                value, = struct.unpack_from("<I", r, 0)
                ident, = struct.unpack_from("<I", r, 19)
                if rev is None or r[16] <= rev <= r[17]:
                    print("  id %3d -> value %#x  rev %d-%d  %s" % (ident, value, r[16], r[17], NAMES.get(ident, "")))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
