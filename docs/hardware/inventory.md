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
  (`tools/phase0/dump.sh config`);
- **boardinfo**: BB10's per-board I2C table in `/proc/boot/libgetboardinfo.so.1`, decoded with
  `tools/analysis/boardinfo_i2c.py libgetboardinfo.so.1 CLASSICROW 11`. Every entry that
  could be checked against another source matched (touch, sensors, NFC, SlimPort).

Labels follow [METHOD.md](../../METHOD.md): verified, inferred, unknown.

| Part | What | Where / how it is wired | Source | Label |
|---|---|---|---|---|
| SoC | Qualcomm MSM8960, 2x Krait 1512 MHz | | syspage | verified |
| PMIC | PM8921 family: keypad, LEDs, regulators, ADC | BB10 drivers `keypad-pm892x`, `pmic8921_led`, `ldo-pm892x`; the LED config names PMIC8922 registers | args, boot | inferred |
| eMMC | Toshiba 16 GB, see [emmc.md](emmc.md) | SDCC1 at 0x12400000, IRQ 136, 8-bit | syspage | verified |
| microSD | | SDCC3, IRQ 134, 4-bit. BB10 lists 0x12182000, which the Linux 3.4 MSM8960 code calls the BAM block of SDC3 (controller at 0x12180000) | syspage, args, kernel source | verified |
| USB | ChipIdea HS controller, device and host | 0x12500000, IRQ 132; PHY tuning A=0x44 B=0x3B C=0x34 D=0x13 (Classic values) | args, boot | verified |
| Debug UART | serial console of BB10 | GSBI9 UART-DM at 0x1A140000 | args, boot | verified |
| Display | Innolux 720x720 LCD, part LCD-58807-001, panel ID 0x310F | MIPI DSI. The bootloader powers the panel and shows the splash; BB10 then skips the panel init | log | verified |
| Backlight | LM3585 driver chip | I2C bus 9, address 0x31 | log, boardinfo | verified |
| Touch | Synaptics (BB10 probes Atmel first) | I2C bus 11, address 0x67, 2492x2492 touch units for the 720x720 panel; reset GPIO 89, interrupt GPIO 67 | os, log | verified |
| Keyboard | 6x8 matrix on the PMIC keypad controller | see [Keyboard](#keyboard) | os, args | verified |
| Trackpad | optical navigation module ("onm"), read by the keypad driver | I2C bus 2, address 0x3B. Motion interrupt GPIO 7, reset GPIO 18, shutdown GPIO 11. Its settings use the "squal" and "shutter" registers of optical finger navigation sensors (part **inferred**: Avago/PixArt OFN family) | os, boardinfo | verified |
| Wi-Fi | Broadcom BCM4334, BB10 driver `bcm_dhd` | SDIO (chip ID 0x16234334), on SDCC4 (**inferred**: the debug messages of `libsdio-msm8960.so` only name SDC4; in Linux 0x121C0000, IRQ SPI 101). The io-pkt process also maps 0x124C2000 (16 KiB, block **unknown**). Enable GPIO 79 (WLAN_EN), interrupt GPIO 42 (WLAN_INT_N). Firmware `firmware_bcm4334.bin`, calibration ini taken from the phone's NVRAM, SAR table per device | log, os | verified |
| Bluetooth | Broadcom BCM4334 | GSBI6 UART-DM at 0x16540000, IRQ 188; enable GPIO 80, wake GPIO 38, host wake GPIO 15; firmware `BCM_BCM4334_R044_Nevada.hcd` | args, hwioconfig | verified |
| Accelerometer | ST LIS3DSH | I2C bus 12, address 0x1D; interrupt GPIO **unknown** | os, log | verified |
| Magnetometer | Aichi AMI306R | I2C bus 12, address 0x0E | os, log | verified |
| Gyroscope | InvenSense MPU3050 (config also lists ST R3GD20 at 0x6A) | I2C bus 12, address 0x69 | os, log | verified |
| Light / proximity | Rohm BH1761 (ISL29028 at 0x44 on board rev 4; the board info lists proximity at 0x44) | I2C bus 12, address 0x38 | os, log | verified |
| Temperature sensors | eight sensors "tsens0" to "tsens7" | I2C bus 3, addresses 0x70 to 0x77 | boardinfo | verified (declared) |
| Fuel gauge | | I2C bus 3, address 0x36 | boardinfo | verified (declared) |
| Wireless charging | receiver | I2C bus 3, address 0x39 | boardinfo | verified (declared) |
| Camera flash | | I2C bus 8, address 0x4A | boardinfo | verified (declared) |
| "spark" | audio chip driven by the BB10 audio driver `deva-ctrl-msm` (codec, **inferred**); own regulator `spark_ldo` | I2C bus 9, address 0x40; interrupt GPIO 43; clock pad GPIO 52 | boardinfo, boot, hwioconfig | verified |
| Hall sensor | holster detection | **unknown** | log | verified |
| NFC | chip at I2C address 0x76 | I2C bus 8 | log | verified; part **inferred** Broadcom BCM2079x (usual address 0x76) |
| SlimPort | Analogix ANX7808 (video out over USB) | I2C bus 10 | log, args | verified |
| Rear camera | OmniVision OV8835 | I2C bus 4, address 0x36; camera power enable GPIO 78 | log, boardinfo, hwioconfig | verified |
| Front camera | part **unknown** | I2C bus 4, address 0x07 | boardinfo | verified (declared) |
| Vibrator | MSM8960 vibrator | BB10 driver `vib-8960` | args | verified |
| LEDs | RGB notification LED on the PMIC | colour values in `led-classic.conf` | boot | verified |
| Audio | Qualcomm audio; BB10 drives the codec through the modem's CSD layer | codec part **unknown** | log, args | verified (path) |
| Modem | Qualcomm, RIM firmware in radio0 | memory at 0x88400000 ([ram-map.md](ram-map.md)) | syspage | verified |

I2C buses opened by BB10: 2, 3, 4, 8, 9, 10, 11, 12 (log). The bus numbers are BB10's; how
they map to MSM8960 GSBI blocks is **inferred** to be one to one, not checked.

| BB10 bus | Devices |
|---|---|
| i2c2 | trackpad 0x3B |
| i2c3 | temperature sensors 0x70-0x77, fuel gauge 0x36, wireless charging 0x39 |
| i2c4 | front camera 0x07, rear camera 0x36 |
| i2c8 | camera flash 0x4A, NFC 0x76 |
| i2c9 | backlight LM3585 0x31, "spark" 0x40; also listed for audio |
| i2c10 | SlimPort ANX7808 0x38, 0x39, 0x3D, 0x3F, 0x40 |
| i2c11 | touch, Synaptics 0x67 |
| i2c12 | sensors: LIS3DSH 0x1D, AMI306R 0x0E, MPU3050 0x69, BH1761 0x38 |

"verified (declared)" means BB10 declares the device for this board; we have not seen it
answer on the bus.

## GPIOs

BB10 drivers ask for a pin by a numeric ID with `gpio_get_id()`. The ID-to-pin table is not
in any file: the bootloader leaves it in RAM (`hwioconfig`, 0x80281000), and `libhwio` maps
it. `dump.sh hwio` copies that page through the keypad driver, which maps it
(`/proc/PID/as`), and `tools/analysis/hwioconfig.py` decodes it. The page carries the
ClassicROW HW ID; 35 IDs map to MSM pins on board rev 11. A second section has 13 records
with values 0x1000xx, **inferred** to be PMIC pins.

Names come from the drivers: the ID they load right before the error message that names
the pin (`tools/analysis/strxref.py`). Checked on the touch reset, whose ID 21 gives GPIO 89,
the value BB10 logs.

| GPIO | Name in BB10 | Use | Source | Label |
|---|---|---|---|---|
| 7 | ONM_MOTION_N | trackpad motion interrupt | hwioconfig + keypad driver | verified |
| 11 | ONM_SHDN | trackpad shutdown | hwioconfig + keypad driver | verified |
| 18 | ONM_RST_N | trackpad reset | hwioconfig + keypad driver | verified |
| 42 | WLAN_INT_N | Wi-Fi interrupt | log, hwioconfig | verified |
| 67 | TSCRN_INT_N | touch interrupt | log, hwioconfig | verified |
| 79 | WLAN_EN | Wi-Fi enable | log, hwioconfig | verified |
| 89 | TSCRN_RST_N | touch reset | log, hwioconfig + touch driver | verified |
| 98 | | USB OTG supply enable | ldo config, hwioconfig (ID 429) | verified |
| 15 | BT_REQ_AP_WAKE | Bluetooth wakes the host | hwioconfig + bt-bcm.so | verified |
| 38 | BT_WAKE_GPIO | host wakes Bluetooth | hwioconfig + bt-bcm.so | verified |
| 43 | SPARK_INT_N | audio chip interrupt | hwioconfig + deva-ctrl-msm.so | verified |
| 52 | SPARK_CLOCK | audio chip clock (pad ID 281) | hwioconfig + deva-ctrl-msm.so | inferred |
| 78 | CAM_PWR_EN | camera power enable | hwioconfig + camera2-qcom | verified |
| 80 | BT_EN | Bluetooth enable | hwioconfig + bt-bcm.so | verified |

Some IDs that drivers ask for are not in the Classic's table: the camera's CAM_1V2_EN (195),
CAM_RST_N (34) and ISP_INT_N (10), and the audio chip's SPARK_POWER (282, present only for
other board revisions). On this board those signals are absent or driven another way.

Pins the board declares but whose user we have not named yet (ID -> GPIO): 11->106,
13->72, 15->10, 20->22, 23->58, 48->76, 58->69, 162->53, 192->97, 210->0, 250->2, 252->55,
394->68, 404->107, 417->24, 419->23, 420->39, 433->19, 434->3, 435->91, 436->35. The hall sensor (`PROX_SW_N`) and the backlight
supply (`LMU_VDD_PWR_EN`) are among them; their drivers load the ID in a way the script
does not follow yet.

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

Names of the remaining 21 GPIO IDs (sensor, NFC, hall and backlight-supply pins are among
them; their drivers do not name the pin next to the call); confirmation of SDCC4 for Wi-Fi;
part numbers of the trackpad, front camera, fuel gauge and the "spark" audio chip.
