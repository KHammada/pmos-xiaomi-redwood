# Audio and calls

Static analysis of the PixelOS audio configuration against the port's kernel
(`sc7280-mainline` `v7.2.9-sc7280`), 2026-12-29. Nothing here has been run on
a mainline boot. Android configs are copied to
`~/Documents/redwood-backup/android-configs/` (outside the repo).

The port uses the `sm8250.c` machine driver (DT `motorola,dubai-sndcard`).

## Silent call uplink: a kernel bug in the path redwood enables

The port's DTS sets `qcom,cvd-v2.3` on `&q6voicedai`, marked
`/* TEST: CVD 2.3 session (sends TX/RX port media format) */`. No other device
tree in the kernel sets it; Fairphone 5 and Motorola dubai, where calls work,
use the legacy session.

With that property, `q6cvp_send_media_format()` fills
`param_data.media_format_info` and then maps channels through the other union
member:

```c
q6dsp_map_channels(cmd.param_data.channel_info.channel_mapping,
                   cmd.param_data.channel_info.num_channels);
```

`channel_info.num_channels` overlays `port_id`, and
`channel_info.channel_mapping` overlays `sample_rate`. The DSP therefore gets
`sample_rate = 0` and an empty channel map for both ports. Compiling the two
structs and `q6dsp_map_channels` on the host gives `rate=0` as is and
`rate=48000` with the fix:

```diff
--- a/sound/soc/qcom/qdsp6/q6cvp.c
+++ b/sound/soc/qcom/qdsp6/q6cvp.c
@@ q6cvp_send_media_format
-	q6dsp_map_channels(cmd.param_data.channel_info.channel_mapping,
-			   cmd.param_data.channel_info.num_channels);
+	q6dsp_map_channels(cmd.param_data.media_format_info.channel_mapping,
+			   cmd.param_data.media_format_info.num_channels);
```

**Not proven:** that this is why the uplink is silent. It does mean the CVD 2.3
experiment never ran with a valid format. Test with the fix, and also with the
property removed.

## Speaker on PixelOS while playing (2026-12-30, mixer control dump)

Two AW882xx amps, both `Enable`, profile `Music`; `AW_L` and `AW_R`
`PCM Playback Volume` = 360 (maximum; see "Weak speakers on Linux" below). The
port loads the same `aw882xx_acf.bin`, extracted from this phone. Android's
effects processing (Dolby) is not visible in the mixer.

## Weak speakers on Linux: the port plays 22.5 dB below PixelOS (2026-12-30)

**Cause.** Mainline `aw88261` starts with 22.5 dB of attenuation in each amp,
and nothing in the port's UCM changes it. PixelOS uses 0 dB.

PixelOS does not run the Awinic vendor driver. Both amps are bound to
`snd_soc_aw88261`, a modified mainline driver (seen: driver links in sysfs and
`modinfo` of the module in `vendor_boot_a.img`, kernel
`7.3.11-android18-Suvkernel`). Its mixer value 360 therefore uses the mainline
scale.

### The mixer scale

Paths are relative to `sound/soc/codecs/` in the port's kernel.

- The control covers 0 to 360 in 0.25 dB steps; 360 is 0 dB attenuation, the
  maximum (seen: `aw88261.h:249-260`, `aw88261.c:996,1041-1046`).
- The amp register is `SYSCTRL2` (0x05), bits 9:0: bits 9:6 count 6 dB steps and
  bits 5:0 count 0.125 dB steps (seen: `aw88261.h:541`; same layout in the
  vendor header, "VOL bit 9:0").
- The driver default is `AW88261_CTL_DEFAULT_VOL` = 180 register units = 22.5 dB,
  which reads back as mixer value 270 (seen: `aw88261.h:260`,
  `aw88261.c:1302`).
- Every unmute writes that default over the ACF profile's own volume. The driver
  reads the profile value into `init_volume` and never applies it (seen:
  `aw88261.c:78,404-409`).

| Music profile, while playing | `0x05` | Attenuation | Source |
|---|---|---|---|
| Port as shipped (270) | `0x08E4` | 22.5 dB | inferred from the code and ACF |
| PixelOS (360) | `0x0800` | 0 dB | inferred from the module's code and ACF |
| ACF file itself | `0x0811` | 2.125 dB | seen in the file |

22.5 dB is 13 times less voltage, about 180 times less power.

The PixelOS module computes `0x05` as `init_volume + ctl_volume`, with `ctl`
starting at 0. `init_volume` comes from its own module parameters, not the ACF:
`music_att=0`, `receiver_att=24` (3 dB) and `receiver_step_att=32` (4 dB per
call volume step) (seen: `/sys/module/snd_soc_aw88261/parameters/`; arithmetic
read from the disassembly of `aw88261_dev_fw_update` and
`aw88261_volume_set`). The live registers were not read: the phone has no
`/dev/i2c-*` and no regmap debugfs.

### Boost, gain and speaker protection: no difference from PixelOS

Both kernels load the same ACF (sha256 of `/vendor/firmware/aw882xx_acf.bin`
matches the copy the port uses) and map the same channels (0x35 is channel 0,
0x34 is channel 1). Apart from the volume, the module handles the profile
registers as mainline does (disassembly). The Music profile, identical for both
amps except I2S slot selection, sets (values seen in the ACF; field meanings from
the vendor `aw882xx_pid_2113_reg.h`):

| Field | Value | Meaning |
|---|---|---|
| `0x04` SPK_GAIN, bits 13:12 | `0x3240`, field 3 | 12 Av, the highest setting |
| `0x04` HAGCE, bit 10 | 0 | hardware AGC off |
| `0x60` BST_MODE, bits 7:6 | `0x0FCD`, field 3 | class H boost |
| `0x61` BST_IPEAK, bits 15:12 | `0x796C`, field 7 | 3.25 A |
| `0x61` VOUT_VREFSET, bits 6:0 | `0x6C` | 10.25 V (3.5 V + 108 × 62.5 mV) |

The AW88261 driver loads no DSP firmware, so there is no amp DSP to bypass. The
UCM leaves the bottom amp on profile index 0, which is `Music` in this ACF.

The vendor driver (public copy:
[rockchip-linux/kernel `aw882xx`](https://github.com/rockchip-linux/kernel/tree/develop-6.1/sound/soc/codecs/aw882xx),
not necessarily Xiaomi's version) does apply the ACF volume and adds the mixer
value to it as attenuation (`aw882xx_device.c:618,666`). It also has controls
for an Awinic algorithm in the ADSP (`aw882xx.c:1418-1422`). The PixelOS audio
HAL asks for those controls and they do not exist (seen in `boot.log`).

### Fix: two UCM lines

In `device-xiaomi-redwood/ucm-HiFi.conf`, `SectionDevice."Speaker"`, append to
`EnableSequence`:

```
cset "name='Speaker Top PCM Playback Volume' 352"
cset "name='Speaker Bottom PCM Playback Volume' 352"
```

352 is 2 dB attenuation, about the ACF's own 2.125 dB. It is 20.5 dB louder than
now and 2 dB below PixelOS; use 360 for exact parity. No driver patch is needed.

The mainline control keeps its value across profile changes, so calls need their
own lines in `ucm-VoiceCall.conf`:

- `Speaker` `EnableSequence`: the same two lines.
- `Earpiece` `EnableSequence`, after `Profile Set' Receiver`:
  `cset "name='Speaker Top PCM Playback Volume' 332"` (7 dB, one PixelOS call
  volume step below its maximum of 348). The HiFi and speakerphone lines restore
  352 afterwards.

Call audio goes from the ADSP straight to the amps, and this UCM defines no call
volume control, so the system volume slider is not expected to change it
(inferred). The earpiece value is therefore the level of every call, against the
ear. Start at 332; change it with `amixer` during a call if needed.

Then run `abuild checksum` for the device package, because the `APKBUILD` pins
the UCM files by sha512.

### Verify on the next Linux boot

Before installing the fix, confirm the cause without rebuilding:

```sh
amixer -c0 cget name='Speaker Top PCM Playback Volume'     # expect 270
amixer -c0 cget name='Speaker Bottom PCM Playback Volume'  # expect 270
# play music at a low system volume, then raise the amps in steps
for v in 312 328 344 352; do
  amixer -c0 cset name='Speaker Top PCM Playback Volume' $v
  amixer -c0 cset name='Speaker Bottom PCM Playback Volume' $v
  sleep 10
done
# while still playing (debugfs mounted):
sudo grep -E '^(04|05|60|61):' /sys/kernel/debug/regmap/*-003[45]/registers
```

Expect `05: 0810` at 352 (`08e4` before), `60: 0fcd` and `61: 796c` on both
amps. After installing the UCM, restart the audio session and expect `cget` to
return 352.

If it is still quieter, check the software volume with
`wpctl get-volume @DEFAULT_AUDIO_SINK@`. WirePlumber commonly starts a new sink
at 40 %, a further 24 dB down (inferred from its defaults, not checked on this
port).

### Safety: nothing protects the speakers

Neither the port nor this PixelOS build runs excursion or temperature
protection: no ADSP algorithm, no hardware AGC, and no monitor (the ACF has
monitor tables that neither driver reads). Linux also lacks whatever equaliser
or limiter Android's effects apply (not checked). At 352 or 360 the amps run at
the highest gain the profile allows.

- Raise the level in steps with ordinary music.
- Do not play sine sweeps, sustained bass tones, square waves or full-scale
  noise.
- Keep the system volume at or below 100 %; software boost clips the signal.
- Stop at once on rattling, crackling or distortion, and lower the value.

## Android against the port

| Item | PixelOS | Port |
|---|---|---|
| Call TX backend | `TX_CDC_DMA_TX_3` to `VoiceMMode1` | same |
| Call RX, headphones | `RX_CDC_DMA_RX_0_Voice Mixer VoiceMMode1` | that mixer is missing in `q6routing` (port TODO) |
| Handset mic | two mics, ADC1 (AMIC1) and ADC4 (AMIC5), 2 channels | one mic per UCM device |
| Handset capture width | 24 bit (`audio_platform_info`), mixer default `S16_LE` | backend forced to `S16_LE`, 2 channels |
| Default `TX_DEC0 Volume` | 84 | 84 |

The 24 against 16 bit difference is a lead for the capture level being about
48 dB low, not a diagnosis.

## Other basics read from the phone

- **VoLTE:** telephony reports `mImsRegistered=false` while the SIM is
  registered on LTE, so calls on this SIM appear to use circuit-switched
  fallback, not VoLTE (inferred).
- **NFC:** NXP SN100U (`libsn100u_fw.so` in `libnfc-nxp.conf`).
- **Compass:** the factory calibration in `persist` is a zero bias and an
  identity matrix, so there is no factory offset to reuse; Android calibrates
  at run time.
