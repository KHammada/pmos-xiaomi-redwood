# Dual SIM

The goal is SMS and calls on both SIM cards, with mobile data on SIM 1.
ModemManager shows one modem object per SIM.

Status (2026-12-30): built and passed the ModemManager test suite for aarch64.
First run on the phone (2026-12-30, r105): both modem objects registered on LTE
about 7 s after ModemManager starts, mobile-data off/on follows on both,
NetworkManager manages only the first, and a `*100#` sent from the second object
was answered by an SMS that reached it and Chats. Untested: calls, sending SMS,
the Chats SIM selector, a PIN-locked SIM 2.

Both branches are pushed to the forks (2026-12-30).

Sources: branch `redwood` of the [ModemManager
fork](https://github.com/KHammada/ModemManager) on upstream `2c0ecd73`; the
port fork, branch `modem-dual-sim`, carries the patches (`libqmi/`,
`modemmanager/`) and the boot service.

## Design

At boot, `redwood-dual-sim.service` activates both SIMs before ModemManager
starts: radio in low power, secondary GW session (slot 2), primary GW session
(slot 1), radio on.

ModemManager initializes the modem as before. It then adds a second modem object
if the modem is on QRTR and the card in slot 2 has an active secondary GW
session.

| | First object (SIM 1) | Second object (SIM 2) |
|---|---|---|
| `PrimarySimSlot` | 1 | 2 |
| SIM, registration, signal, USSD, calls, SMS | yes | yes |
| SMS storage | SIM and modem | SIM only |
| Data, `Simple` interface | yes | no |
| Radio power, modes, bands, SIM slots, reset, carrier config | yes | no |
| Location, time, firmware, SAR, OMA, cell broadcast, profiles | as before | no |

- The second object opens its own QMI clients on the same device. NAS, WMS and
  Voice clients are bound to the second subscription; the first object's are
  then bound to the first one, so that a call or an SMS shows up only once.
- It is enabled and disabled together with the first object.
- It has no `Simple` interface, so NetworkManager ignores it.
- With one SIM, or a modem that isn't on QRTR, there is one object and no client
  is bound.

libqmi gains Bind Subscription for NAS (`0x0045`), Voice (`0x0044`) and WMS
(`0x004C`). The IDs come from vendor headers.

## Startup time and NetworkManager (r104, r105)

- The unpatched ModemManager in the first image recreated the modem about every
  27 s with two SIMs active (see [`ram-test.md`](ram-test.md)).
- After that was fixed, the modem still took about 30 s to appear: 4 s of port
  probing timers, then three requests whose indication never arrives (carrier
  configuration 5.5 s, SUPL server 10 s, predicted orbits source 10 s). The
  `qcom-soc` plugin no longer makes them. Both objects now appear 6.9 s after
  ModemManager starts. See "To analyze" in [`port-status.md`](port-status.md).
- NetworkManager names a modem device after its primary port and removes devices
  named after any port of a new modem. The second object, listing the first
  one's ports, made it drop the first modem. It now publishes only
  `qrtr0-sim2`, which `60-redwood-second-sim.conf` leaves unmanaged.
- Verified on the phone: `nmcli radio wwan off` and `on` act on both objects.

## Limits

- Both objects report the same IMEI. The second one has no own number.
- The second object appears only if the second session is active when
  ModemManager starts. After inserting a card, reboot.
- A PIN locked SIM 2 is unlocked with `mmcli -i <sim> --pin=...`, using the SIM
  that `mmcli -m $B` lists. The slot 2 entry in the first object's SIM slots
  refuses PIN, PUK and preferred network changes.
- If the NAS bind is refused, SMS and calls still work but the second object
  shows SIM 1's registration, operator and signal. The log then says
  `couldn't bind 'nas' client`.
- Call audio does not work yet on either SIM.

## To verify on the phone

- The NAS bind is accepted. WMS and Voice binds already were.
- A bound Voice client reports only the calls of its own SIM.
- The SIM storage of the second WMS client is SIM 2's, not SIM 1's.
- Answering, placing and hanging up calls on SIM 2.
- Sending SMS from SIM 2.
- The service running from a real boot (so far only started by hand).
- NetworkManager shows one gsm device and Phosh still shows SIM 1's signal (it
  may pick either modem object).
- SIM 2 keeps delivering SMS with its own SMS routes (ModemManager doesn't set
  them on the second object).

## Test

Run as root. Call the object of SIM 1 `$A` and the one of SIM 2 `$B`:

```sh
systemctl status redwood-dual-sim
for m in $(mmcli -L | grep -o 'Modem/[0-9]*' | cut -d/ -f2); do
  echo "modem $m: slot $(mmcli -m $m -K | awk -F': *' '/primary-sim-slot/ {print $2}')"
done
A=... B=...
mmcli -m $A; mmcli -m $B    # both registered, each with its own operator
journalctl -b -u ModemManager | grep -iE 'second SIM|bind|subscription'
```

`mmcli -G DEBUG` shows the bind requests from then on. If `$B` is not enabled
while `$A` is: `mmcli -m $B -e`.

Chats deletes messages from ModemManager once it has stored them, so quit it
(`pkill chatty`) before the SMS tests.

SMS in: send one to SIM 2, then one to SIM 1. Each must be listed by its own
object only.

```sh
mmcli -m $B --messaging-list-sms
mmcli -m $A --messaging-list-sms
mmcli -s <sms>
```

SMS out, from each SIM; the receiving phone shows which number sent it:

```sh
mmcli -m $B --messaging-create-sms="text='from SIM 2',number='<number>'"
mmcli -s <sms> --send
```

Call in: ring SIM 2. `$A` must list no call.

```sh
mmcli -m $B --voice-list-calls
mmcli -m $A --voice-list-calls
mmcli -o <call> --accept
mmcli -o <call> --hangup
```

Repeat by ringing SIM 1, with `$A` and `$B` swapped.

Call out, from each SIM:

```sh
mmcli -m $B --voice-create-call="number=<number>"
mmcli -o <call> --start
mmcli -o <call> --hangup
```

USSD, with each operator's balance code (SIM 2: `*100#`):

```sh
mmcli -m $A --3gpp-ussd-initiate='<code>'
mmcli -m $B --3gpp-ussd-initiate='*100#'
mmcli -m $B --3gpp-ussd-cancel    # if a session stays open
```

SIM 1 data (needs a data bundle and the data profile):

```sh
nmcli device                      # one gsm device, not two
mmcli -m $A                       # state: connected, one bearer
mmcli -b <bearer>                 # interface name
ping -c 3 -I <interface> 1.1.1.1
mmcli -m $B --simple-connect="apn=x"    # must fail
```

Then turn mobile data off and on, and suspend and resume: data reconnects and
both objects come back.

Single SIM: with SIM 2 removed and the phone rebooted, `mmcli -L` lists one
modem and calls, SMS and data work as before.

## Measurements behind the design (2026-12-30)

- The modem binds slot 1 to the primary GW session and slot 2 to the secondary.
  It came up with no secondary session, and SIM 2 was unreachable.
- Activating the second session with the radio on left SIM 2 without service.
  With the order above both subscriptions reported full service, SIM 2 on LTE.
  Android uses the same order and also binds each QMI client to a subscription.
  Its manual provisioning preference is not needed.
- WMS and Voice binds to the second subscription succeeded. SMS to SIM 2 reached
  the bound WMS client as a transfer-route indication, and a USSD from SIM 2
  returned the balance.
- A call to SIM 2 was also reported by an unbound Voice client.

Upstream ModemManager drives the first subscription only
([issue 761](https://gitlab.freedesktop.org/mobile-broadband/ModemManager/-/issues/761)).
