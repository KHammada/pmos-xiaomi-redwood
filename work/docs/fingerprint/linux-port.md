# Fingerprint: Linux port progress

State on 2026-12-30. Nothing here has run on the phone with the new kernel.

## Reference stack

[goodix-fp-spi-linux](https://github.com/wrobelda/goodix-fp-spi-linux) already
provides the whole stack for another phone (SM8250, app `gfenu`), so redwood
needs a port, not new drivers:

- kernel branches
  [`qcom-qseecom-tee`](https://github.com/wrobelda/linux/tree/qcom-qseecom-tee)
  and [`goodix-fp-spi`](https://github.com/wrobelda/linux/tree/goodix-fp-spi)
  (both on 7.1);
- [`qsee-supplicant`](https://github.com/wrobelda/qsee-supplicant), the
  secure-storage listener services and app loader;
- [`libfprint`, branch `goodix-qsee`](https://github.com/wrobelda/libfprint/tree/goodix-qsee).

## Read-only checks on the RAM-booted system (kernel 7.2.9)

| Item | Result |
|---|---|
| QSEECOM | TrustZone answers, version `0x1402000`; dmesg: `untested machine, skipping` |
| Trusted app | `gfred.mdt`, `gfred.b00` to `.b07` in `modem_a`, directory `image/` |
| `keymaster64` | no file in that directory |
| GPIO 34 / 43 | unclaimed |
| `vreg_l3c_3p0` | unused; stock Android DT also starts it at 2.8 V |
| Config | `TEE=y`, `QCOM_SCM=y`, `QCOM_MDT_LOADER=y`, no `/dev/tee*` |

The machine does **not** need to be added to `qcom_scm_qseecom_allowlist`: the
reference series creates the TEE devices before that check. The list only gates
in-kernel clients.

## Kernel

Tree: `~/redwood-build/fp-kernel/linux-7.2.9-sc7280`, branch `fingerprint`
(base: `v7.2.9-sc7280` plus the port's redwood DTS patch).

- The 49 reference commits applied without conflicts.
- One commit added: `fingerprint` node in `sm7325-xiaomi-redwood.dts`
  (`goodix,gf3956`, IRQ GPIO 34, reset GPIO 43, `vreg_l3c_3p0`,
  `firmware-name = "gfred"`), and the compatible in the driver and binding.
- Exported series (50 patches): `~/redwood-build/fp-kernel/series/`. It is
  **not yet** in the port fork; the plan is its `kernel/` directory.
- Config: the pmaports config with the APKBUILD's changes, plus
  `CONFIG_TEE_QSEECOM=y` and `CONFIG_INPUT_GOODIX_FP_SPI=y`. Already set in
  `../build/.config`.

The full `Image modules dtbs` build passes (2026-12-30, release
`7.2.9-gfacaf0d43b28`), with the `q6cvp.c` call-uplink fix committed on top.
It has not been booted. Its modules are not in the RAM rootfs yet, and the
running image's modules will not load into it. To rebuild (`bc` is not
installed on the host, a local copy is in `tools/`):

```sh
cd ~/redwood-build/fp-kernel/linux-7.2.9-sc7280
PATH=$PWD/../tools/usr/bin:$PATH nice make ARCH=arm64 LLVM=1 O=../build -j16 Image modules dtbs
```

## Local material

- `~/redwood-build/src/`: `qsee-supplicant`, `libfprint` (`goodix-qsee`),
  `goodix-fp-spi-linux`; for other functions also `libssc` (compass),
  `linux-perpetua` (sparse, `drivers/media/i2c`, plus local branch
  `perpetua-v7.3`) and `xiaomi-lisa-mainline` (cameras). No new forks were
  created; none of these has been built.
- `~/Documents/redwood-backup/fingerprint-libs/`: `libgf_hal.so`, `libgf_ca.so`,
  `fingerprint.goodix.default.so` with `SHA256SUMS`. The first two match the
  hashes in [`analysis/README.md`](analysis/README.md).
- `~/Documents/redwood-backup/fpdata.tar`: calibration and templates from
  PixelOS.
- `waydroid-stack/` in the project directory already holds the Waydroid system
  and vendor images and `waydroid_script`.

## First boot of the new kernel (2026-12-30)

- `/dev/goodix_fp`, `/dev/tee0` and `/dev/teepriv0` exist.
- `qsee-supplicant` (cross-built with host clang against Alpine musl headers,
  `~/redwood-build/fp-bin/`) registers listeners 10 and 28672.
- `gfred` **loads** (app id 5) once its split image is joined into
  `gfred.mbn` with the port's `squash_mdt.py`. The split form fails with
  `EINVAL`: `gfred.mdt` is ELF64 and `qcom_mdt_get_image_size()` only reads
  ELF32.
- `tools/gf-probe.py` sends `DETECT_SENSOR`, `INIT`, `INIT_FINISHED` and
  `GET_DEV_INFO` with the redwood sizes: all return status 0, no reboot.
  `GET_DEV_INFO` reports `GF_CHIP_3956`, `V00.04.06.22`. The body address goes
  at request offset 0, 4 bytes, as `libgf_ca.so` does it.
- The driver needs `GF_IOC_ENABLE_POWER` before `RESET`/`ENABLE_IRQ`.
- Touch test (`gf-probe.py --touch`): touches raise the `gf` interrupt on GPIO 34
  (none while idle), so the sensor is powered and reacts to a finger.
  `SET_ACTIVE_GROUP` and `AUTHENTICATE` return 0, but that run of the probe only
  printed `mask`/`op` (offsets 100/104), which are constant on Android too. It
  could not have shown a touch. See "HAL trace" below.
- Run the probe with `systemd-run`: a `nohup` child dies with the SSH session.
- Untested: image capture, enrollment.

## HAL trace on Android (2026-12-30)

`tools/fp-trace.py` hooks `gf_ca_invoke_command(_, cmd, buffer, size)` in the
fingerprint HAL with Frida and saves every message before and after the call.
The traces hold biometric data and stay in `~/Documents/redwood-backup/fp-trace/`.

- `IRQ` (1016, 327592 bytes), reply: `irq_type` at offset 96 (`0x2`, then `0x80`
  with a non-zero word at 12, later `0x4`); offset 8 is `2` while authenticating
  and `9` once finished. Offset 100 is the operation, offset 104 is unknown.
- Static proof from `libgf_hal.so`: `hal_milan_an_series_irq` (0x48778) sends
  1016 and passes `[reply+0x60]` to `gf_strirq` and `[reply+0x64]` to
  `gf_stroperation`. `gf_strirq` (0x50c88): bit 1 `FINGER_DOWN`, bit 2
  `FINGER_UP`, bit 7 `IMAGE`. Operation table (0x39b888): `2` is
  `OPERATION_AUTHENTICATE_FF`.
- For each interrupt the HAL sends a zeroed request (bytes 327013, 327060,
  327580 set). Replaying the trace: after a finger-down reply whose word at
  327580 is `2` it sends the same buffer again and gets the image (9 of 9). A
  second image resend follows 5 replies; its condition is unknown, as is the
  2-byte value the HAL writes at 326936.
- After a `0x80` event the HAL sends `1086` (120 bytes), then `1079`
  (1572876 bytes). When offset 8 is `9` it sends `AUTHENTICATE` (1010) again.
- The HAL wraps every command in `ioctl` 5/6 (SPI clock on/off). The mainline
  driver ignores both, saying the secure world owns the clocks.
- `gf-probe.py --touch` now prints offsets 96, 8 and 12.

## Finger events and image capture work on Linux (2026-12-30)

With the corrected `gf-probe.py --touch` on the RAM-booted system, one touch
produced `event=0x2` (finger down), then `event=0x80` (image) with status and
word 12 `1064`, then `event=0x4` (finger up). `1064` is
`GF_ERROR_MATCH_FAIL_AND_RETRY` (`gf_strerror` table in `libgf_hal.so`), so the
trusted app captured an image and tried to match it; no finger is enrolled on
this system. The `ioctl` 5/6 SPI clock calls were not needed.

Next: trace an enrollment on Android, then send the same sequence from Linux.

## Next steps

1. Put the new kernel's modules into the RAM rootfs and initramfs.
2. RAM-boot it (ends the running RAM system; coordinate with other work on the
   phone).
3. Check `/dev/goodix_fp` and `/dev/tee*`; load `gfred` and `keymaster64` with
   `qsee-supplicant`.
4. Adapt `libfprint` to the `gfred` message sizes and the `milan_an` capture
   mode (see [`reverse-engineering.md`](reverse-engineering.md)).

Risk for step 3: per the reference documentation, a wrong address patch in an
invoke makes TrustZone reset the phone.
