# Cameras on redwood

Investigated 2026-12-29 on PixelOS (root via KernelSU), plus web research.
No partition was written. Nothing was run on a mainline kernel.

## Hardware

Sources: live device tree, `com.qti.sensormodule.*.bin`, and the Android kernel
log while each lens was open ([`csiphy-runtime.log`](csiphy-runtime.log)).

| | Main | Front | Ultrawide | Macro |
|---|---|---|---|---|
| Sensor | S5KHM2SD | OV16A1Q | S5K4H7 | OV02B10 |
| CCI bus / master | cci0 / 1 | cci0 / 0 | cci1 / 1 | cci1 / 0 |
| I2C address (7-bit) | `0x10` | `0x10` | `0x2d` | `0x3c` |
| ID register = value | `0x0000` = `0xfad2` | `0x300b` = `0x1641` | `0x0000` = `0x487b` | `0x0203` = `0x2b` |
| PHY | **C-PHY, 3 trios** | D-PHY, 4 lanes | D-PHY, 4 lanes | D-PHY, 1 lane |
| CSIPHY | 1 | 0 | 3 | 2 |
| Rate per lane/trio, Mbit/s | 3110 | 768 | 672 | 665.6 |
| MCLK | 19.2 MHz, gpio65 | 19.2 MHz, gpio64 | 24 MHz, gpio67 | 19.2 MHz, gpio66 |
| Reset GPIO | 21 | 20 | 78 | 77 |
| vio 1.8 V | PM8008 L5 | PM8008 L5 | PM8008 L5 | none listed |
| vdig | PM8008 L1, 1.0 V | PM8008 L2, 1.2 V | fixed, gpio108, 1.2 V | PM8008 L6, 1.8 V |
| vana 2.8 V | fixed, gpio106 | PM8008 L3 | PM8008 L4 | PM8008 L7 |
| Focus motor | DW9800, PM8350C L9 | none | none | none |
| EEPROM | P24C128E | GT24P64E | GT24P64E | P24C64F |
| DT `sensor-position-roll` | 90 | 270 | 90 | 90 |

The camera PMIC is a `qcom,pm8008` at `0x8` on the I2C bus at `0x984000`
(mainline `i2c1`), reset on PM8350C gpio3.

Link rate = `opclk * 10 / lanes` of the running mode, which matches all four
measurements. This cross-checks the `.bin` parser.

### Stock modes (all RAW10)

| Sensor | Modes (size @ fps) | Init registers |
|---|---|---|
| S5KHM2SD | 12000x9000@10, 4000x3000@30, 4000x2252@30/60, 1920x1080@120/240 | 1441 |
| OV16A1Q | 4608x3456@30, 2304x1728@30, 2304x1296@60, 1920x1080@120 | 557 |
| S5K4H7 | 3264x2448@30, 3264x1836@30 | 34 |
| OV02B10 | 1600x1200@30 | 108 |

## Upstream state

The port has no camera nodes: no CAMSS, CCI, PM8008 or sensors, only the
reserved memory region
([DTS](https://github.com/astartes-gaming/pmos-xiaomi-redwood/blob/HEAD/dts/sm7325-xiaomi-redwood.dts)).

| Piece | State |
|---|---|
| CAMSS, CCI, camcc for SC7280 | Upstream |
| C-PHY in CAMSS | Not upstream. [sc7280-mainline 7.2.y](https://github.com/sc7280-mainline/linux/tree/sc7280-7.2.y/drivers/media/platform/qcom/camss) accepts it; capture unverified. [linux-perpetua](https://github.com/denialwm/linux-perpetua/tree/perpetua/v7.4) has an SM7325 C-PHY table |
| PM8008 regulators | Upstream (`qcom-pm8008-regulator.c`) |
| Sensor drivers | None upstream |
| S5K4H7 | [linux-perpetua `s5k4h7.c`](https://github.com/denialwm/linux-perpetua/blob/perpetua/v7.4/drivers/media/i2c/s5k4h7.c): same ID, 24 MHz, 4 lanes, 672 Mbit/s as stock here |
| OV16A1Q | [linux-perpetua `ov16a1q.c`](https://github.com/denialwm/linux-perpetua/blob/perpetua/v7.3/drivers/media/i2c/ov16a1q.c): same ID, 19.2 MHz, 4 lanes; 800 Mbit/s against stock 768 |
| S5KHM2 | [linux-perpetua `s5khm2.c`](https://github.com/denialwm/linux-perpetua/blob/perpetua/v7.4/drivers/media/i2c/s5khm2.c): C-PHY, but ID `0x1ad2` and another phone's tables. Needs the redwood tables |
| OV02B10 | No Qualcomm mainline driver. Candidate base: `ov02b1b.c` in linux-perpetua (inferred, not compared) |
| DW9800 | Mainline `dw9719.c` lists `dw9800k`; compatibility with DW9800 unverified |
| libcamera | Raw capture plus software ISP. No sensor helpers for these four |

The sibling SM7325 phone `lisa` reports all four cameras working on mainline,
with two drivers written from the same `.bin` format
([xiaomi-lisa-mainline](https://github.com/mateusseiboth/xiaomi-lisa-mainline)).

## Image quality

The vendor tuning files (`com.qti.tuned.*.bin`) use the same container as the
sensor modules, so `dump-sensormodule.py` reads them. In the ultrawide file it
finds colour correction matrices (`mod_cc13`, 42 3x3 matrices by a value
search: rows sum to 1), lens shading tables (`mod_lsc34`), gamma, black level
and noise-reduction modules (`mod_anr10`, `mod_hnr10`). The meaning of most
fields, the table layouts and the trigger ranges are not decoded yet.

- libcamera's GPU software ISP gained lens shading correction in
  [0.8.0](https://lists.libcamera.org/pipermail/libcamera-devel/2026-November/063223.html);
  its [TODO](https://github.com/libcamera-org/libcamera/blob/master/src/libcamera/software_isp/TODO.md)
  lists denoise and dead-pixel correction as in progress.
- The upstream Qualcomm
  [OPE ISP series](https://kernelthread.org/t/20261222-camss-isp-ope-v15-0-ad8c9aa52cef@oss.qualcomm.com)
  targets Agatti, not SC7280.

Like the register tables, extracted tuning values must not be committed.

## Hardware ISP (IPE/BPS)

Mainline has no driver for these blocks on SC7280. Two routes.

### A. Qualcomm's own Linux CamX for `kodiak` (QCS6490)

Public prebuilt packages `camx-kodiak`, `chicdk-kodiak`, `camxlib-kodiak`
1.0.63 ([recipe](https://github.com/qualcomm-linux/meta-qcom/blob/master/dynamic-recipes/meta-oe/recipes-multimedia/camx/camxlib-kodiak_1.0.63.bb)),
with the open kernel driver
[qualcomm-linux/camera-driver](https://github.com/qualcomm-linux/camera-driver)
(has a `qcm6490` config). Copies are in
`~/Documents/redwood-backup/camx-kodiak/`; SHA-256 matches the recipe.

- Same ISP firmware family as the phone's Android DT (`CAMERA_ICP_170.elf`).
- The licence allows use on Qualcomm chipsets and binary-only redistribution,
  and **forbids reverse engineering** these packages.
- Needs glibc 2.43; Nura uses musl.
- Replaces mainline CAMSS with the CamX driver. Build against a 7.x kernel is
  untested.
- None of the four redwood sensors is included.
- Their sensor and tuning `.bin` files are parser V7.4.1; the phone's are
  V3.0.1 and our parser cannot read V7. Whether their engine loads V3 is
  unknown.
- The per-sensor `.so` on the phone is built for Android, so four small glibc
  replacements are needed; no header for that interface was found in the
  packages.

### B. Own userspace from the phone's libraries

`camera.qcom.so` carries `.gnu_debugdata`, which recovers about 15,500 symbol
names. IPE/BPS code is about 1.5 MB (1,075 functions); the part for the image
path on this Titan generation is roughly 1 MB (550 functions, name-based
filter), plus `libipebpsstriping.so` (270 KB). The ICP firmware is reused
as is, and the kernel packet interface is open source.

## Plan

1. Device tree: PM8008, two fixed regulators, `cci0`/`cci1`, `camss`.
2. Ultrawide (S5K4H7): existing driver, everything measured matches.
3. Front (OV16A1Q): existing driver.
4. Macro (OV02B10): small new driver, one mode.
5. Main (S5KHM2SD): C-PHY support, stock tables in the driver, then focus.

Testing needs a mainline boot on the phone, which is not set up yet and is
subject to the partition rules in `AGENTS.md`.

## Reproducing

Vendor blobs are copied to `~/Documents/redwood-backup/camera/` (outside the
repo). Register tables are vendor property: **do not commit them**.

```sh
python3 analysis/summarize-sensor.py FILE.bin          # identity, power order, modes
python3 analysis/summarize-sensor.py FILE.bin init     # init registers
python3 analysis/summarize-sensor.py FILE.bin mode 0   # one mode
python3 analysis/dump-sensormodule.py FILE.bin         # every symbol
python3 analysis/dump-dtb.py live.dtb 'cci|csiphy'     # device-tree nodes
```
