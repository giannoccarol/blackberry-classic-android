# analysis

Read-only helpers for the BB10 files copied in phase 0. They only parse files on the PC.

- `dynsyms.py FILE [NAME...]`: dynamic symbols of an ARM ELF without section headers (files
  from `/proc/boot`), so functions can be found for `objdump --start-address`.
- `hwioconfig.py hwioconfig.bin [REV]`: the bootloader's GPIO table (ID -> pin) copied by
  `dump.sh hwio`, with the IDs we could name.
- `gpioids.py [--strings N] FILE...`: every ID a driver passes to `gpio_get_id()` /
  `pad_get_id()`, with the messages around the call. Works on `/base` files and on the
  section-less files of `/proc/boot`.
- `strxref.py FILE TEXT`: the code that builds the address of a string, to find the value a
  driver loads next to an error message (for example the ID passed to `gpio_get_id()`).
- `boardinfo_i2c.py libgetboardinfo.so.1 BOARD [REV]`: the I2C devices BB10 declares for a
  board (bus, 7-bit address, revision range). The Classic boards are `CLASSICROW`,
  `CLASSICNA`, `CLASSICATT`, `CLASSICVZW`, `CLASSICVZWNC`.

To disassemble a function from a `/proc/boot` file, with the BlackBerry Native SDK:

```bash
ntoarmv7-objdump -D -b binary -m arm -M force-thumb --start-address=0x2838 --stop-address=0x2928 libhwio-msm8960.so.1
```
