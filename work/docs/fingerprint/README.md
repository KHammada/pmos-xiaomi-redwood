# Fingerprint reader on redwood

Summary of what we found about porting the Goodix fingerprint to Linux on this
phone.

- `README.md` (this file): findings and next steps.
- [`linux-port.md`](linux-port.md): current progress and next steps of the
  Linux port. Read this first when resuming.
- [`reverse-engineering.md`](reverse-engineering.md): technical detail, the
  protocol, offsets extracted from the libraries.
- [`probes/`](probes/): the probe tools run on the phone (read-only).
- [`service-start.log`](service-start.log): fingerprint service start log; the
  command sequence and chip type were extracted from it.

## Hardware

| | |
|---|---|
| Sensor | Side-mounted Goodix, built into the power button |
| Chip | `GF_CHIP_3956`, series `milan_an` |
| Pins | `irq` = `tlmm 34`, `reset` = `tlmm 43`, supply `L3C` |
| Transport | SPI owned by the secure world (TrustZone); the kernel sees only power and the interrupt |
| Trusted app | `gfred`, in `/vendor/firmware_mnt/image/`, signed by Xiaomi's cert chain |

## Why fingerprint is hard in general

Imaging and matching run inside a closed, signed trusted application (`gfred`)
in TrustZone. Linux never touches the sensor data. The only way in is to
reproduce what the Android stack does to talk to that application over the
`QSEECom` interface, which is not available in the mainline Linux kernel.

## What we proved live on the phone

A standalone client (not the Android service) that reuses the phone's own
`libgf_ca.so`:

| Test | Result | Meaning |
|---|---|---|
| Load `gfred` (`gf_ca_open_session`) | `session=0` | The hardest step works from outside Android |
| `keymaster64` key exchange | within the session | Crypto is provisioned automatically |
| `INIT` (read calibration) | `status=0` | Secure storage is readable |
| `GET_DEV_INFO` | `status=0` | The app is alive and answers |
| **`ENROLL` with a zeroed HMAC** | **`status=0`, not `1057`** | **No signed Gatekeeper token required** |
| `SET_ACTIVE_GROUP` + arm `AUTHENTICATE` | `status=0` | The match path arms |
| Finger-presence via interrupts | `mask=0x3` on touch | Interrupts arrive and react |
| Live match verdict | not produced | Needs capture-mode setup |

The key conclusion: the whole TEE stack (load, keys, storage, send, interrupts)
works from outside Android. And `gfred` does not enforce a Gatekeeper token for
enrollment, same as the
[reference platform](https://github.com/wrobelda/goodix-fp-spi-linux).

## The boundary we reached

Everything up to arming the match and detecting finger presence works. What did
not complete: producing an image and a match verdict. That needs the full
`milan_an` capture-mode setup (load `fw`/`cfg`, switch mode via
`function_customize`) that `libgf_hal` does before the `IRQ` pump. **This is the
`libfprint` porting work itself, not a barrier in the trusted app.**

## What remains for the port

The reference project already has the kernel drivers, the loader and listener
services, and a `libfprint` driver; see [`linux-port.md`](linux-port.md) for
what is ported and what is left. A Gatekeeper token is not required (proven).

Confidence is high: the trusted-app path is proven, and only the capture-mode
setup remains, which is ordinary `libfprint` work.

## Safety

Every test above was read-only: it stopped the fingerprint service for a few
seconds and restarted it, never sent `SAVE` or `REMOVE`, and wrote no fingerprint
or partition. The owner's two enrolled fingerprints are intact.
