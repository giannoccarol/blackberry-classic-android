# analysis

Read-only helpers for the BB10 files copied in phase 0. They only parse files on the PC.

- `dynsyms.py FILE [NAME...]`: dynamic symbols of an ARM ELF without section headers (files
  from `/proc/boot`), so functions can be found for `objdump --start-address`.
- `boardinfo_i2c.py libgetboardinfo.so.1 BOARD [REV]`: the I2C devices BB10 declares for a
  board (bus, 7-bit address, revision range). The Classic boards are `CLASSICROW`,
  `CLASSICNA`, `CLASSICATT`, `CLASSICVZW`, `CLASSICVZWNC`.

To disassemble a function from a `/proc/boot` file, with the BlackBerry Native SDK:

```bash
ntoarmv7-objdump -D -b binary -m arm -M force-thumb --start-address=0x2838 --stop-address=0x2928 libhwio-msm8960.so.1
```
