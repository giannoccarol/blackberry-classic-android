# Hardware inventory

Phone: Classic SQC100-1 (platform r144 ClassicROW, board rev 11, HW ID 0x9600270A),
OS 10.3.3.3216. Date: 2026-12-06.

Sources, all from the phase 0 copy (`tools/phase0/dump.sh`):

- **log**: system log of the running BB10 (`slog2info`);
- **args**: command lines of the running drivers (`pidin arg`);
- **boot**: boot scripts and configs in `/proc/boot` (`ifs_variables.sh`, `ldo-classicrow.conf`,
  `led-classic.conf`, `classicrow.spf`);
- **syspage**: QNX system page (`pidin syspage=hwinfo`);
- **os**: OS configs read from the running phone (`/base/etc/system/config`: keypad, mtouch,
  sensor and SlimPort configs; `/base/scripts`), and strings of the board HALs
  (`tools/phase0/dump.sh config`).

Labels follow [METHOD.md](../../METHOD.md): verified, inferred, unknown.

| Part | What | Where / how it is wired | Source | Label |
|---|---|---|---|---|
| SoC | Qualcomm MSM8960, 2x Krait 1512 MHz | | syspage | verified |
| PMIC | PM8921 family: keypad, LEDs, regulators, ADC | BB10 drivers `keypad-pm892x`, `pmic8921_led`, `ldo-pm892x`; the LED config names PMIC8922 registers | args, boot | inferred |
| eMMC | Toshiba 16 GB, see [emmc.md](emmc.md) | SDCC1 at 0x12400000, IRQ 136, 8-bit | syspage | verified |
| microSD | | SDCC3 at 0x12182000, IRQ 134, 4-bit | syspage, args | verified |
| USB | ChipIdea HS controller, device and host | 0x12500000, IRQ 132; PHY tuning A=0x44 B=0x3B C=0x34 D=0x13 (Classic values) | args, boot | verified |
| Debug UART | serial console of BB10 | GSBI9 UART-DM at 0x1A140000 | args, boot | verified |
| Display | Innolux 720x720 LCD, part LCD-58807-001, panel ID 0x310F | MIPI DSI. The bootloader powers the panel and shows the splash; BB10 then skips the panel init | log | verified |
| Backlight | LM3585 driver chip | I2C, bus from the board info; the HAL falls back to bus 9 | log, os | verified (part); bus **inferred** 9 |
| Touch | Synaptics (BB10 probes Atmel first) | I2C bus 11, address 0x67, 2492x2492 touch units for the 720x720 panel; reset GPIO 89, interrupt GPIO 67 | os, log | verified |
| Keyboard | 6x8 matrix on the PMIC keypad controller | see [Keyboard](#keyboard) | os, args | verified |
| Trackpad | optical trackpad, read by the keypad driver | I2C bus 2, address **unknown**; its settings use the "squal" and "shutter" registers of optical finger navigation sensors (part **inferred**: Avago/PixArt OFN family) | os | verified (bus) |
| Wi-Fi | Broadcom BCM4334, BB10 driver `bcm_dhd` | SDIO (chip ID 0x16234334); which SDCC is **unknown**. Firmware `firmware_bcm4334.bin`, calibration ini taken from the phone's NVRAM, SAR table per device | log, os | verified |
| Bluetooth | Broadcom BCM4334 | GSBI6 UART-DM at 0x16540000, IRQ 188; firmware `BCM_BCM4334_R044_Nevada.hcd` | args | verified |
| Accelerometer | ST LIS3DSH | I2C bus 12, address 0x1D; interrupt GPIO **unknown** | os, log | verified |
| Magnetometer | Aichi AMI306R | I2C bus 12, address 0x0E | os, log | verified |
| Gyroscope | InvenSense MPU3050 (config also lists ST R3GD20 at 0x6A) | I2C bus 12, address 0x69 | os, log | verified |
| Light / proximity | Rohm BH1761 (ISL29028 at 0x44 on board rev 4) | I2C bus 12, address 0x38 | os, log | verified |
| Hall sensor | holster detection | **unknown** | log | verified |
| NFC | chip at I2C address 0x76 | I2C bus 8 | log | verified; part **inferred** Broadcom BCM2079x (usual address 0x76) |
| SlimPort | Analogix ANX7808 (video out over USB) | I2C bus 10 | log, args | verified |
| Rear camera | OmniVision OV8835 | | log | verified |
| Front camera | | | | unknown |
| Vibrator | MSM8960 vibrator | BB10 driver `vib-8960` | args | verified |
| LEDs | RGB notification LED on the PMIC | colour values in `led-classic.conf` | boot | verified |
| Audio | Qualcomm audio; BB10 drives the codec through the modem's CSD layer | codec part **unknown** | log, args | verified (path) |
| Modem | Qualcomm, RIM firmware in radio0 | memory at 0x88400000 ([ram-map.md](ram-map.md)) | syspage | verified |

I2C buses opened by BB10: 2, 3, 4, 8, 9, 10, 11, 12 (log). The bus numbers are BB10's; how
they map to MSM8960 GSBI blocks is **inferred** to be one to one, not checked.

| BB10 bus | Devices |
|---|---|
| i2c2 | trackpad |
| i2c8 | NFC (0x76) |
| i2c9 | backlight LM3585 (inferred), listed for audio |
| i2c10 | SlimPort ANX7808 |
| i2c11 | touch, Synaptics 0x67 |
| i2c12 | sensors: LIS3DSH 0x1D, AMI306R 0x0E, MPU3050 0x69, BH1761 0x38 |
| i2c3, i2c4 | **unknown** |

The sensor axes are not remapped in BB10's config (x, y, z as read).

## Keyboard

From `keypad_bb35_classic.conf`: a 6-row, 8-column matrix on the PMIC keypad controller.
Values are USB HID usage codes, plus BlackBerry codes (0xf2xx) for the phone keys.

| Row | C0 | C1 | C2 | C3 | C4 | C5 | C6 | C7 |
|---|---|---|---|---|---|---|---|---|
| 0 | H | U | J | N | Y | B | Enter | |
| 1 | L | O | K | M | I | 4 ($) | Backspace | |
| 2 | S | E | Left Shift | Z | D | X | P | |
| 3 | G | R | F | C | T | V | Right Shift | |
| 4 | W | Q | 0 | Space | Sym (0x71) | Alt | A | |
| 5 | Trackpad click (0x77) | | Send | End | Menu | Back | | End |

- Holding End for one second is Power. Alt + Right Shift + Backspace resets the phone.
- A second matrix, for some keyboard languages, puts a function key (0x95) in place of
  Right Shift.
- The digits are printed on letter keys (W=1, E=2, R=3, S=4, D=5, F=6, Z=7, X=8, C=9, 0 on
  its own key): BB10 handles that in software, the matrix only knows letters.

## Regulators and GPIOs from the boot configs

`ldo-classicrow.conf` names the regulator users of the board (camera, codec, display, DSI,
eMMC, NFC, SD, sensors, SIM, touch, USB, temperature sensor, flash, antenna tuner) and keeps
these on at boot: sensor, temperature sensor, HFPLL, memory, HKADC, touch, display, DSI and
antenna tuner (`paratek_ctrl`). It also maps:

- MSM GPIO 98: USB OTG supply enable;
- PMIC GPIO 19: `ucbrg` supply.

The file says it is written for board r085; the Classic reuses it.

## Still to find

Trackpad part and address, backlight address, sensor interrupt GPIOs, Wi-Fi SDCC and its
power/reset GPIOs, audio codec, front camera. They are not in the plain-text configs; the
next sources are the board HALs and drivers copied by `dump.sh config` (disassembly) and
BB10's board info library.
