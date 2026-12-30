# Nura port status for redwood

Status of each function on the community port
([pmos-xiaomi-redwood](https://github.com/astartes-gaming/pmos-xiaomi-redwood)),
and a note on whether Android's drivers help. This is the overall picture; the
fingerprint has its own detailed workup in [`fingerprint/`](fingerprint/).

## State of our build (2026-12-30, RAM boot)

| Function | State | Detail |
|---|---|---|
| Display, touch, Wi-Fi, Bluetooth | Work | [`ram-test.md`](ram-test.md) |
| Screen rotation | Works (seen by the owner) | |
| Internal speaker | Works only after a manual UCM fix, not in the build; weak | [`ram-test.md`](ram-test.md), [`audio/`](audio/) |
| Mobile data, SIM 1 | Works with a connection profile added by hand | [`ram-test.md`](ram-test.md) |
| SMS | Received on both SIMs; sent from SIM 1. Sending from SIM 2 untested | [`dual-sim.md`](dual-sim.md) |
| Calls | SIM 2 rang once; answering and audio untested. Uplink fix in the kernel package | [`dual-sim.md`](dual-sim.md), [`audio/`](audio/) |
| Fingerprint | Enrollment and matching work with `tools/gf-probe.py` (18 of 20 touches matched, 0 of 5 from another finger); libfprint adaptation in progress, no unlock yet | [`fingerprint/linux-port.md`](fingerprint/linux-port.md) |
| Power-button wake | Works. `deep` suspend woke on its own within 13-83 s; `s2idle` sleeps until the power key or RTC. s2idle is the default from device r21. Battery drain not measured | [`power-wake.md`](power-wake.md) |
| Cameras | Front, ultrawide and macro work in the camera app (rotation fixed, colours flat); main lens probes but does not stream | [`camera/`](camera/) |
| NFC, USB-C video | Not started on Linux | |

## Working on the reference port

Display (120Hz DSC), touch, GPU (freedreno / Turnip), Wi-Fi, Bluetooth, speakers
and microphones, battery and charging, vibration, IR blaster, sensors
(accelerometer, light, proximity, magnetometer), USB networking, USB-C host
mode (OTG), modem (LTE/5G registration, mobile data, SMS), deep suspend,
reboot-to-bootloader.

Exception seen on our RAM boot: speakers and microphones do not work in the
built image (UCM packaging fault, see [`ram-test.md`](ram-test.md)).

## Broken

| Issue | Confidence | Can Android drivers / DT help? |
|---|---|---|
| Power-button wake from suspend | High | DT reference |
| Call audio (uplink silent) | Medium–high | Kernel bug found in the enabled voice path, see [`audio/`](audio/) |
| Fingerprint | High | See `fingerprint/`; Android libs reverse-engineered |
| NFC (NXP SN1xx) | Medium | Generic mainline driver exists, pins documented |
| USB reset / compass calibration | Medium | Kernel-side fixes |
| Cameras (4 sensors) | Basic only | Hardware mapped, see [`camera/`](camera/). Community drivers exist for 3 of 4 sensors; main needs C-PHY |
| USB-C video out | None | No DP found in kernel; likely hardware (inferred) |

## The Android device tree and drivers

Android's kernel drivers do not drop into mainline Linux as-is; the kernel
interfaces differ. But the Android device tree and sources are an excellent
reference for addresses, pins, and audio routes. The reference port already used
it (battery mapping, for example). For the fingerprint we went further and
reverse-engineered the Android libraries to recover the trusted-app protocol.

## Alternatives considered

Full detail of these was in the planning discussion; recorded here in brief so
the decision is traceable.

- **Replace Android (chosen path): Nura / postmarketOS.** Mainline kernel, the
  most "pure" Linux. The community port boots with most hardware working.
- **Droidian (Debian over Android drivers via Halium).** Camera, fingerprint,
  NFC, and calls go through Android's own blobs, so they are easier to get
  working; the cost is an initial port. VoLTE not
  guaranteed. A fallback if the mainline gaps prove too costly.
- **Droidspaces (a full distro in a container on the Android kernel).** Keeps
  the phone fully functional; needs a kernel rebuild with its options
  (`PID_NS`, `SYSVIPC`, `DEVTMPFS`, currently off). Good for trying Linux with
  zero risk to the phone, but it is not a replacement OS.
- **Custom Android ROMs (Evolution X, crDroid, etc.).** Official `redwood`
  builds exist on Android 17 if the owner wants a maintained daily driver rather
  than a Linux experiment.

## TEE / hardware keystore / banking apps

Reaching the TrustZone TEE (keymaster included) from mainline Linux is possible
and partly proven on redwood. Banking "Strong" integrity and Widevine L1 do not
use the real TEE at all; they are forged in software with a valid keybox, so
they ride on a full Android runtime (Waydroid), not on the bootloader state.
Detail, the trick, and the runtime comparison: [`tee/`](tee/).

## Apps: a native WhatsApp client

The owner wants a native WhatsApp client (sign-up by phone number, a real primary
device), not Waydroid-primary with a companion link. Open crates cover the daily
protocol but only link companion devices; new-account registration is the mobile
attestation surface. The registration key attestation is the same primitive
AlwaysStrong already forges; Play Integrity is the one open gate. Detail, the
attestation breakdown, and the plan: [`whatsapp/`](whatsapp/).

## To analyze: how Android gets the replies Linux never receives (2026-12-30)

ModemManager took about 30 s to publish the modem on redwood. 4 s are its port
probing timers; the rest were three QMI requests whose indication never arrived:

| Request | Service | Wait |
|---|---|---|
| Carrier configuration | PDC | 5.5 s |
| SUPL server | LOC | 10 s |
| Predicted orbits data source | LOC | 10 s |

The `qcom-soc` plugin in our ModemManager fork no longer asks for them. That
avoids the wait and does not explain it: a LOC request made with `qmicli`
(operation mode) does get its indication. Next: find what Android's RIL and
location HAL send around the same requests (event registration, client setup),
then restore them if they can work.

Seen on PixelOS (`tools/qmi-trace.py`, GNSS HAL, location toggled): it sends
`SET_SERVER` (`0x42`, SUPL) and gets the indication. Its LOC client, named
`MHAL`, also sends `REG_EVENTS` (`0x21`, event mask `0x6060a248`). The server
and orbit-source "get" requests never appeared. Untested guess: on Linux the
indication needs the client to register events first. PDC was not traced:
attaching Frida kills `qcrilNrd` (it restarts).

Static analysis of ModemManager, the open GPS HAL and the vendor libraries:
[`modem-indications.md`](modem-indications.md). The cause is still unknown; it
lists the Linux tests that decide it.

## Current blockers / open questions

- Call audio uplink: the hardest "make it a phone" item; medium–high confidence.
- Cameras: needs device-tree work first, then per-sensor drivers; raw capture with
  software ISP, not stock quality.
- USB-C video out: believed unsupported in hardware (inferred, not verified).
