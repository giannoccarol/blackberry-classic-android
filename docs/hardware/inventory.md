# Hardware inventory

Phone: Classic SQC100-1 (platform r144 ClassicROW, board rev 11, HW ID 0x9600270A),
OS 10.3.3.3216. Date: 2026-12-06.

Sources, all from the phase 0 copy (`tools/phase0/dump.sh`):

- **log**: system log of the running BB10 (`slog2info`);
- **args**: command lines of the running drivers (`pidin arg`);
- **boot**: boot scripts and configs in `/proc/boot` (`ifs_variables.sh`, `ldo-classicrow.conf`,
  `led-classic.conf`, `classicrow.spf`);
- **syspage**: QNX system page (`pidin syspage=hwinfo`).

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
| Backlight | LM3585 driver chip | bus **unknown** | log | verified (name) |
| Touch | Synaptics (BB10 probes Atmel first) | I2C bus 2; reset GPIO 89, interrupt GPIO 67 | log | verified |
| Keyboard | matrix on the PMIC keypad controller | config `keypad_bb35_classic.conf` (in the encrypted OS image, not yet read) | args | verified (driver) |
| Trackpad | optical trackpad | **unknown** | | unknown |
| Wi-Fi | Broadcom BCM4334 | SDIO (chip ID 0x16234334); which SDCC is **unknown** | log | verified |
| Bluetooth | Broadcom BCM4334 | GSBI6 UART-DM at 0x16540000, IRQ 188; firmware `BCM_BCM4334_R044_Nevada.hcd` | args | verified |
| Accelerometer | ST LIS3DSH | bus **unknown** | log | verified |
| Magnetometer | Aichi AMI306R | bus **unknown** | log | verified |
| Gyroscope | InvenSense MPU3050 | bus **unknown** | log | verified |
| Light / proximity | Rohm BH1761 (an ISL29028 driver is also shipped) | bus **unknown** | log | verified |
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

## Regulators and GPIOs from the boot configs

`ldo-classicrow.conf` names the regulator users of the board (camera, codec, display, DSI,
eMMC, NFC, SD, sensors, SIM, touch, USB, temperature sensor, flash, antenna tuner) and keeps
these on at boot: sensor, temperature sensor, HFPLL, memory, HKADC, touch, display, DSI and
antenna tuner (`paratek_ctrl`). It also maps:

- MSM GPIO 98: USB OTG supply enable;
- PMIC GPIO 19: `ucbrg` supply.

The file says it is written for board r085; the Classic reuses it.

## Still to find

Trackpad part and bus, I2C buses of backlight and sensors, Wi-Fi SDCC, audio codec, front
camera, keyboard matrix. Most of it is in configs inside the OS image (`/base/etc`,
`/etc/system/config`), which is encrypted on the eMMC: the phase 0 copy of os0 shows a
plain QNX6 superblock but no plain directory blocks. They can be read from the running phone.
