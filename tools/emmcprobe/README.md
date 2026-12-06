# emmcprobe

Read-only eMMC probe for BlackBerry 10: chip information, EXT_CSD (boot area and user area
write protection), hardware and software partitions behind every `/dev/emmc` node, and with
`-g` the write-protect state of every user area group (CMD31).

Python 3.2 with `ctypes`, so it runs with the phone's own trusted interpreter
(see [docs/bb10-access.md](../../docs/bb10-access.md) for why).

## Run

With the root shell working:

```bash
tools/q20-ssh.sh 'cat > /accounts/devuser/emmcprobe.py' < tools/emmcprobe/emmcprobe.py
echo 'on -u 100:132 -e PYTHONHOME=/usr /base/usr/bin/python3.2 /accounts/devuser/emmcprobe.py -g' \
  | tools/q20-root.sh
```

`on -u 100:132` runs the interpreter as devuser with the `Disk_Drivers` group, which may open
the eMMC nodes for reading.

## Why it is safe

The devctl numbers were derived with `qcc` and found identical in the phone's
`devb-sdmmc-rim-msmsdcc` (OS 10.3.3.3216). In that driver:

- `CARD_REGISTER` accepts only action 0 (read);
- `PART_INFO` action 0 reads, action 1 would only clear counters;
- `WRITE_PROTECT` turns action 0 into CMD29 and 1 into CMD28 (writes), 2 into CMD30 and 3 into
  CMD31 (reads).

The probe only sends the read actions, and `devctl()` in the script refuses any other request
before it reaches the driver. The chip serial number (PSN) is read with the rest of
DEVICE_INFO but never printed, so the output can be shared.

Output on a Classic SQC100-1: [results/](../../results/).
