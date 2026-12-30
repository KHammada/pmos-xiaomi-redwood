# First test: RAM boot without installing

Status (2026-12-29, unmodified port, kernel `7.2.9`): **the full system boots
from RAM** to Phosh. Seen over SSH: DSI panel connected, touch (`fts_ts`), sound
card, battery, `wlan0`, and the modem, ADSP and WPSS processors running, no
failed units. Touch, Wi-Fi and Bluetooth work (owner). `ram-rootfs.py` runs the
first-boot firmware copy before continuing, because the service reboots
afterwards and that would discard the RAM system.

## Faults seen on the first full boot (2026-12-29)

- **No internal speaker or microphone.** `device-xiaomi-redwood/APKBUILD` does
  not install `ucm-VoiceCall.conf`, which `redwood.conf` includes. With the file
  added by hand, PipeWire still logs `Failed to get the verb Voice Call` and
  drops the whole UCM profile. Removing that use case from `redwood.conf` gives
  `HiFi` with speaker, headphones and Mic1 sinks and sources (running system
  only, not in any build). The port was tested with PulseAudio.
- **Modem appears and vanishes about every 27 s with two SIMs.** ModemManager
  `1.25.95_git20261117` (commit `2c0ecd73`) logs `SIM identifier has changed`
  and recreates the modem. Both slots report `active`; `mm-shared-qmi.c`
  (slot loading, about line 3413) lets the last active slot win, so it takes
  the SIM object from slot 2. The swap check reads the ICCID through the
  primary GW session, which is slot 1, and sees a mismatch.
  - Verified: after `qmicli -p -d qrtr://0 --uim-sim-power-off=2` and a
    ModemManager restart, 70 s passed with no change event; slot 1 registered
    on LTE.
  - Fixed and verified on the phone (`modemmanager` r100, branch
    `modem-dual-sim` of the port fork): among active slots prefer one with a
    card, then the lowest logical id. With both SIMs on, slot 1 is primary and
    no change event appeared. With slot 1 powered off
    (`--uim-sim-power-off=1`), slot 2 became primary and registered, so this
    also switches SIMs by hand.
  - Open: only one SIM is served at a time. See `dual-sim.md`.
- **No mobile data until a connection profile exists.** The image has no `gsm`
  profile, so Firefox reports `NS_ERROR_OFFLINE` while LTE is registered. After
  `nmcli con add type gsm ifname '*' con-name mobile gsm.apn <apn> ipv6.method
  disabled` and `nmcli con up mobile`, ping, DNS and an HTTPS fetch of
  `youtube.com` work (slot 1, IPv4 only, IPv6 untested). NetworkManager warns
  that it cannot set the MTU; no effect seen. The profile is specific to the
  owner's SIM and does not belong in the port: `ram-rootfs.py` runs
  `~/redwood-build/on-boot.sh`, if present, once SSH answers.
- **Screen off events were not a fault.** The owner turned the screen off twice;
  `systemd-logind` logged the matching power-key presses.

## Host workflow

The build scripts live in `~/redwood-build/`, outside this folder and the port
fork, and are not under version control.

| Script | Use |
|---|---|
| `build.sh` | Build the image with `pmbootstrap` |
| `export-patches.sh` | Refresh the ModemManager patch of the port fork from the worktree |
| `bake-image.sh` (root) | Copy the image to `test-kit/xiaomi-redwood-baked.raw`, grow it by 512 MB and add our packages (`apk-extra/pkgs/`), the dual-SIM service and `/opt/fp` |
| `install-extra.sh` | Install `apk-extra/pkgs/` on the running phone |
| `phone.sh` | Run a script from stdin as root on the phone over SSH |
| `grant-sudo.sh` | Temporary `sudo` for the build |

Boot with the fingerprint kernel and the baked image (the baked image has not
been booted yet):

```sh
KIT=~/redwood-build/test-kit-fp tools/ram-test.sh
MODULES_TAR=~/redwood-build/test-kit-fp/modules.tar \
  tools/ram-rootfs.py ~/redwood-build/test-kit/xiaomi-redwood-baked.raw
```

On the phone, as root: `/opt/fp/start.sh` loads the fingerprint app, then
`systemd-run --unit=fp-probe python3 /opt/fp/gf-probe.py --touch` watches the
sensor for 5 minutes (`journalctl -u fp-probe`).

The speaker and microphone UCM fix below is still not in the build.

## Why it keeps PixelOS data

`ram-test.sh` adds `pmos.debug-shell` to a copy of the boot image, so the
initramfs opens a shell (telnet on `172.16.42.1`) before it looks for the
rootfs. `ram-rootfs.py` then copies the rootfs image into a tmpfs on the phone,
attaches it as a loop device and continues the boot. Phone storage is not
written.

Do not use the shell that appears after a failed boot: `fail_halt_boot` loops
forever once `pmos_continue_boot` returns. The exported image is Android sparse
and must be unpacked with `simg2img` first (the script does both checks).

The scripts only erase `dtbo_a` and `dtbo_b`, which the port's README says
the bootloader needs. PixelOS does not boot until they are restored.

**The booted system can also write `boot_a`.** With
`deviceinfo_flash_kernel_on_update="true"` (the port's setting),
postmarketOS flashes its kernel into `boot` on package updates. This happened
on 2026-12-30: PixelOS stopped booting until `boot_a` was restored from the
backup, which `restore-dtbo.sh` now does too. Set the option to `false` before
building an image for RAM tests.

## Steps

Needs: phone above 50 % battery, USB cable. No internet.

```sh
tools/ram-test.sh       # logs end up in ~/redwood-build/test-kit/logs/
tools/ram-rootfs.py     # optional: boot the full system from RAM
tools/restore-dtbo.sh   # always run this afterwards
```

After Linux, the fastboot USB device may not enumerate until the cable is
replugged. A VPN on the host must exclude `172.16.42.0/24`.

If the phone hangs or reboots on its own, hold Volume Down + Power until the
fastboot screen appears, then run `restore-dtbo.sh`.

If restoring the dtbo is not enough, the full PixelOS reinstall is
`~/OS/redwood-pixelos/flash.sh`, which **wipes the phone**.

## Unknown

- Why the screen stays black in the initramfs (no panel module there; output
  relies on the bootloader framebuffer through `simpledrm`).
