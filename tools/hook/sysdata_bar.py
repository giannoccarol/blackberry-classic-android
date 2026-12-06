#!/usr/bin/env python3
"""
sysdata_bar.py - build an unsigned BB10 system data BAR that mounts one rcfs image.

    sysdata_bar.py OUT.bar NAME VERSION IMAGE.rcfs MOUNTPOINT

The BAR has the same layout as sys.data.getroot (the root package of rooted BB10):
META-INF/MANIFEST.MF, assets/links ("mount:assets/data/fs1.rcfs:MOUNTPOINT:rcfs"),
assets/perms and assets/data/fs1.rcfs. Package-Type system-data, System-Data-Type
os_data, persistence permanent, author fields as in sys.data.getroot. Asset digests use
the SDK packager's format (SHA-512, base64url, no padding).

A rooted Classic whose installer runs with "[installer] module = unsigned"
(/var/etc/system/config/sud.cfg) installs it from an install job, and activates it with a
verify job (see docs/bb10-boot.md). Package-Id and Package-Version-Id are random each run.
"""

import base64
import hashlib
import os
import secrets
import sys
import zipfile

ALPHABET = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_"


def rand_id(prefix):
    return prefix + "".join(secrets.choice(ALPHABET) for _ in range(23))


def digest(data):
    return base64.urlsafe_b64encode(hashlib.sha512(data).digest()).decode().rstrip("=")


def main(argv):
    if len(argv) != 6:
        print(__doc__.strip(), file=sys.stderr)
        return 2
    out, name, version, image, mountpoint = argv[1:]
    assets = [
        ("assets/links", ("mount:assets/data/fs1.rcfs:%s:rcfs\n" % mountpoint).encode()),
        ("assets/perms", b"assets/data/fs1.rcfs:0:101:666\nassets/data:0:0:777\nassets:0:0:777\n.:0:0:777\n"),
        ("assets/data/fs1.rcfs", open(image, "rb").read()),
    ]
    pkg_id = rand_id("andrB")
    manifest = [
        "Archive-Manifest-Version: 1.5",
        "Archive-Created-By: BlackBerry Data BAR Packager 1.11",
        "",
        "Package-Type: system-data",
        "Package-Author: Research In Motion Limited",
        "Package-Author-Id: gYAAgNpMbwE-hW4khx0h8BidUeI",
        "Package-Name: sys.data.%s" % name,
        "Package-Id: %s" % pkg_id,
        "Package-Version: %s" % version,
        "Package-Version-Id: %s" % rand_id("andrC"),
        "Package-Architecture: armle-v7",
        "",
        "System-Data-Type: os_data",
        "System-Data-Requires-System: os/10.0.0.8",
        "System-Data-Persistence: permanent",
        "",
    ]
    for path, data in assets:
        manifest += ["Archive-Asset-Name: %s" % path, "Archive-Asset-SHA-512-Digest: %s" % digest(data), ""]
    text = "\n".join(manifest) + "\n"     # LF, as the SDK packager writes it
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("META-INF/MANIFEST.MF", text)
        for path, data in assets:
            z.writestr(path, data)
    print("%s: sys.data.%s %s, Package-Id %s, mounts at %s" % (out, name, version, pkg_id, mountpoint))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
