# Fingerprint: reverse-engineering detail

Technical detail extracted from the phone's libraries and live tests. Method and
general protocol reference:
[goodix-fp-spi-linux/docs](https://github.com/wrobelda/goodix-fp-spi-linux/tree/master/docs).

## Components on the phone

| File | Role |
|---|---|
| `/dev/goodix_fp` | Kernel driver: power, `reset`, interrupt. Never touches SPI |
| `/vendor/lib64/libgf_ca.so` | QSEECom client: loads `gfred`, sends commands via ION |
| `/vendor/lib64/libgf_hal.so` | Fingerprint logic: picks class and command id (316 exported symbols) |
| `/vendor/lib64/hw/fingerprint.goodix.default.so` | Android AIDL HAL |
| `/vendor/firmware_mnt/image/gfred.{mdt,b00..b07}` | The trusted app, signed by Xiaomi |
| `/data/vendor_de/0/fpdata/` | Fingerprint templates and calibration (`finger_0_*.so`) |

## Kernel driver (`goodix_fp.c`)

- Device tree: `compatible = "goodix,fingerprint"`, `irq-gpios = <&tlmm 34 0>`,
  `reset-gpios = <&tlmm 43 0>`, `l3c_vdd-supply = <&L3C>`.
- Sends finger events over `netlink` protocol number 25 (`NETLINK_TEST`), a
  two-byte message.
- `ioctl`: `GF_IOC_MAGIC='g'`; `INIT`=0, `RESET`=2, `ENABLE_IRQ`=3, `DISABLE_IRQ`=4.
- Opening `/dev/goodix_fp` runs `gpio_reset` and enables the `l3c_vdd` regulator
  (powers the sensor).

## Loading the trusted app (`gf_ca_open_session` in `libgf_ca.so`)

1. `QSEECom_start_app("/vendor/firmware_mnt/image", "gfred", buf=0x1000)`.
   The name `gfred` is stored in the `ta_name` symbol.
2. `get_key_from_keymaster`: loads the `keymaster64` app (no such file is in
   `gfred`'s directory; how it is resident is unverified) and requests an HMAC key via `QSEECom_send_cmd`, opcode `0x2_00000205`.
3. Sends the key to `gfred` via `gf_ca_invoke_command(class=2, id=109, buf, 256)`.

### Request header (128 bytes), from disassembling `gf_ca_invoke_command`

| Offset | Size | Field |
|---|---|---|
| 8 | 4 | token (caller-incremented) |
| 12 | 4 | command class |
| 16 | 8 | timestamp, ms since midnight |
| 32 | 4 | command id |
| 36 | 4 | payload length |
| +128 | 4 | status in the response (0 = `GF_SUCCESS`) |
| +132 | 4 | TA exception flag (non-zero → `libgf_ca` returns `1049 TA_DEAD`) |

Each command body starts at payload `+100`.

## Command classes (offset 12 in the header)

| Class | Table |
|---|---|
| 1 | Normal path: enroll, authenticate, interrupts |
| 2 | Client level / key provisioning |
| 3 | Factory test |
| 4 | Image and template dump |

## Message sizes: redwood vs reference

Measured from `malloc`/`memset` sites in `libgf_hal.so`. **They differ from the
reference platform**, which forces any ported client to adapt.

| Command | Id | redwood (bytes) | Reference (bytes) |
|---|---|---|---|
| `DETECT_SENSOR` | 1000 | 544 | 520 |
| `INIT` | 1001 | 344 | 348 |
| `INIT_FINISHED` | 1005 | 100 | 104 |
| `PRE_ENROLL` | 1006 | 104 | 112 |
| `ENROLL` | 1007 | 176 | 180 |
| `SET_ACTIVE_GROUP` | 1014 | 612 | 104 |
| `ENUMERATE` | 1015 | 180 | 184 |
| `IRQ` | 1016 | 327592 (`0x4ffa8`) | 327624 |
| `AUTHENTICATE` | 1010 | 120 | — |
| `AUTHENTICATE_FINISH` | 1086 | 120 | 124 |
| `GET_DEV_INFO` | 1089 | 5496 | 5500 |

Our command-body header is 96 bytes (reference 100), so field offsets shift.

## Enrollment token (`ENROLL`, 1007)

- Carries a 69-byte `hw_auth_token_t` at payload `+110`: version, challenge
  (`PRE_ENROLL` nonce), user id, authenticator id, type, timestamp, HMAC (32 bytes).
- **Live test:** sending `ENROLL` with a valid challenge and the rest (HMAC)
  zeroed returned `status=0`, not `1057 GF_ERROR_UNTRUSTED_ENROLL`. So `gfred`
  does not verify the signature, like the reference platform. No Gatekeeper
  service needed.

## Authentication (series `milan_an`)

- `hal_milan_an_series_irq` in `libgf_hal.so` arms the `IRQ` buffer (`0x4ffa8`
  bytes) and reads the results. Base `x25 = buf + 0x4fcc0` (= buf+326848).
- Arm offsets (from `buf`): `+327013` = `0x02000000`, `+327060` = 512,
  `+327580` = 1.
- Interrupt bits: `0x2` finger down, `0x4` finger up, `0x80` image,
  `0x400` one frame done.
- On the image bit `0x80`, payload `+12` is the verdict (0 = match).
- **Live test:** arming succeeded and a touch gave `mask=0x3` (finger present),
  but no image was produced. Producing an image needs the capture-mode setup via
  `function_customize` (load `fw`/`cfg`, switch mode) that `libgf_hal` does
  before the `IRQ` pump. This is the remaining `libfprint` work.

## Service start sequence (from `service-start.log`)

```
open → DETECT_SENSOR(1000) → INIT(1001) → INIT_FINISHED(1005)
     → DOWNLOAD(1109/1111) → IRQ(1016) → SET_ACTIVE_GROUP(1014) → AUTHENTICATE(1010)
chip_series = 5, CHIP_TYPE = GF_CHIP_3956, PACKAGE_VERSION = V00.04.06.22
```

## Secure-storage paths (strings in `libgf_hal.so`)

- `/data/vendor_de/0/fpdata/`: templates (`finger_0_N.so`), calibration
  (`gf_calibration.so`), tokens (`auth_token_0.so`), module info.
- The app reads/writes through listener services (numbers 10 and 28672 in the
  reference).

## How to reproduce

The probe tools in [`probes/`](probes/) compile with the Android NDK for
`aarch64`, and run as root with `LD_LIBRARY_PATH=/vendor/lib64` after temporarily
stopping `vendor.fingerprint-default`. All are read-only.
