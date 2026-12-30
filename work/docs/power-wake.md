# Power-button wake from suspend

Static analysis, 2026-12-30, then a first test on a RAM boot the same day
(see [First test](#first-test-2026-12-30)).
**Seen** means read in a file or on the live Android system. **Inferred** means
deduced from that.

## Summary

- **No device-tree, kernel-config or driver defect was found.** The power-key
  node matches Android's, and the wake interrupt uses the same path as the RTC
  alarm, which already wakes the phone.
- **Most likely cause (inferred, medium-low confidence):** the kernel did wake,
  but the screen stayed or went dark, which looks the same as no wake. A way
  this can happen: the phone is suspended with the screen on by a method that
  bypasses logind, and Phosh treats the wake press as "turn the screen off".
- The port's only record is one line, with no method or log. One test run on
  the next boot separates the candidates (see [Test](#test)). Do that before
  changing anything.

## What the port documents

Seen, in `pmos-xiaomi-redwood`:

- `TODO.md:60-66`: deep (PSCI) suspend works on kernel r130 / device r15 and
  resumes on the RTC alarm (20 s and 60 s). Open item: "power button wake from
  deep sleep (first try: no wake)". No method, no log.
- `docs/RELEASE-NOTES.md:38,55`: "Deep suspend (RTC wake tested)";
  power-button wake listed as not yet working.
- Commit `6139de8`: every suspend aborted until wakeup was disabled on the
  Bluetooth UART (`72-redwood-bt-nowake.rules`).

## Android DT against the port DT

Android values are from the live `/sys/firmware/fdt`. Port values are from the
built `sm7325-xiaomi-redwood-ft.dtb` in the pmbootstrap rootfs (all seen).

| Item | Android | Port | Verdict |
|---|---|---|---|
| Power key node | `pmk8350@0/pon@1300/pwrkey`, `qcom,pmk8350-pwrkey` | same | match |
| Power key interrupt | `<0x0 0x13 0x7 EDGE_BOTH>`, `KEY_POWER` | same | match |
| `wakeup-source` on power key | absent | absent | not needed, the driver defaults to on |
| PON `reg` | `<0x1300 0x800>`, `hlos` / `pbs` | same | match |
| SPMI arbiter parent | PDC pin 1, level high | same | match |
| `qcom,pdc-ranges` | same triplets as the port | | match |
| Power key in `gpio_keys` | no, only `vol_up` | no | match; no key pinctrl applies |
| `vol_up` | pm7325 GPIO6, pull-up, `gpio-key,wakeup` | same GPIO and pull, **no** `wakeup-source` | differs, not the power key |

Android also has a legacy `pm7325@1/qcom,power-on@800` node with `KEY_POWER`.
Android's input device list shows only the pmk8350 `pmic_pwrkey`, so the port
is right not to copy it.

The fingerprint sensor inside the button is a separate device in Android's DT
(`fingerprint_goodix`, IRQ on TLMM GPIO34, reset GPIO43). The key itself goes
to the PMIC, so the missing fingerprint driver should not affect wake
(inferred).

Port sources: `dts/sm7325-xiaomi-redwood.dts:919` enables `&pon_pwrkey`;
`pmk8350.dtsi:38-43` defines it. The DTS copy inside
`fp-kernel/linux-7.2.9-sc7280` differs from the port's (fingerprint and voice
nodes), but not in the key nodes.

## The wake path in mainline

Kernel 7.2.9-sc7280:

1. `pm8941-pwrkey.c:452` sets `wakeup_source_default = true` for the pmk8350
   key, `:410` registers it, and `:228` calls `enable_irq_wake()` at suspend.
2. `spmi-pmic-arb.c:918` forwards wake to the arbiter's summary interrupt
   (`kodiak.dtsi:5859`, PDC pin 1).
3. `kernel/irq/pm.c:70` never disables a chained interrupt during suspend, so
   that line stays enabled. `qcom-pdc.c:256` wrote the PDC enable bit when the
   line was set up, and `:263` marks the chip `IRQCHIP_SKIP_SET_WAKE`.
4. The RTC alarm is another peripheral on the same PMIC and the same summary
   line. It wakes the phone from deep suspend (`TODO.md:60-62`), so steps 2 and
   3 work (inferred).
5. On a short press the key is already released when the handler runs, so the
   driver reports a press and a release back to back (`:175`, inferred for the
   resume case).

The port config has `INPUT_PM8941_PWRKEY=y`, `QCOM_PDC=y` and
`PM_SLEEP_DEBUG=y`.

## Candidate causes

1. **Screen dark after a successful wake (most likely).**
   - Phosh owns the power key here: `power-button-action='nothing'` in
     `00_mobi.Phosh.gschema.override:26`, and Phosh 0.59.0 grabs
     `XF86PowerOff` (`src/screen-saver-manager.c:886`).
   - On release, if the screen was on at press time, Phosh blanks it
     (`:212-240`). If it was blanked, the press unblanks it.
   - Phosh reacts to resume only on logind's `PrepareForSleep(false)`
     (`:549-566`). `echo mem > /sys/power/state` and `rtcwake -m mem` send no
     such signal.
   - So: suspend that way with the screen lit, press once, and the screen turns
     off. The phone looks asleep. SSH over USB may also be dead at that point
     because of the known USB PHY problem (inferred, not observed after resume).
2. **Panel or display does not come back.** "Resumed cleanly" may have been
   judged from logs only. The panel driver already needs an init retry
   ("panel still asleep, resending init"). Not verified either way.
3. **Deep-suspend firmware path.** Android never uses it: its
   `/sys/power/mem_sleep` reads `[s2idle]` only (seen). Mainline defaults to
   `deep` when PSCI offers it (`kernel/power/suspend.c:236`). The RTC result
   argues against this one.

## Fix

Pick by test result. None of these is tested.

| Result | Fix |
|---|---|
| Woke, `wakeirq` is `pmic_pwrkey`, screen dark, second press lights it | No patch: suspend through logind, or press twice |
| Woke by the button in `s2idle`, but slept until the RTC alarm in `deep` | s2idle drop-in, below |
| Woke by the button, screen never comes back | Display resume bug. Keep the log, debug the panel and DPU |
| Slept until the alarm in both modes, button works while awake | Not explained by this analysis. Keep both logs |
| Button produces no interrupt while awake | PON interrupt problem, not suspend |

No DTS change is required for the power key.

### Screen dark after wake (candidate 1)

No patch. The trigger is a suspend that Phosh does not hear about, with the
screen lit. Use `systemctl suspend`, the power menu or idle suspend. After a
direct `echo mem`, press the button a second time.

Whether a logind suspend started with the screen lit can also end dark is not
known: Phosh only emits a `WakeUpScreen` signal on resume
(`src/screen-saver-manager.c:454-470`), and its effect on the wake press was not
traced. [Step 4](#4-the-logind-path) checks it.

### Wakes in s2idle only: use s2idle, as Android does

Try it on the running system first:

```sh
sudo mkdir -p /etc/systemd/sleep.conf.d
printf '[Sleep]\nMemorySleepMode=s2idle\n' |
  sudo tee /etc/systemd/sleep.conf.d/10-redwood.conf
```

To ship it, add `device-xiaomi-redwood/10-redwood-sleep.conf` with those two
lines, then:

```diff
--- a/device-xiaomi-redwood/APKBUILD
+++ b/device-xiaomi-redwood/APKBUILD
@@ source=
 	72-redwood-bt-nowake.rules
+	10-redwood-sleep.conf
@@ package()
+	install -Dm644 "$srcdir"/10-redwood-sleep.conf \
+		"$pkgdir"/usr/lib/systemd/sleep.conf.d/10-redwood.conf
```

Bump `pkgrel` and run `pmbootstrap checksum device-xiaomi-redwood`. Measure
battery drain afterwards: s2idle may use more than deep. The setting applies to
`systemctl suspend`, not to a direct write to `/sys/power/state`.

### Optional: volume-up as a second wake key

Matches Android and gives a second button to compare with. It is a parity
change, not the power-key fix.

```diff
--- a/dts/sm7325-xiaomi-redwood.dts
+++ b/dts/sm7325-xiaomi-redwood.dts
@@ gpio-keys
 			linux,code = <KEY_VOLUMEUP>;
+			wakeup-source;
 		};
```

## First test (2026-12-30)

RAM boot, device package r20, `/var/tmp/wake-test.sh` from [Test](#test) run as
a systemd unit (a plain `nohup` child died with the SSH session and never
suspended). SSH over Wi-Fi.

- Awake, the key works: `pmic_pwrkey` (IRQ 116) rose from 29 to 31 for one
  press, and its `power/wakeup` is `enabled`. `mem_sleep` defaults to `deep`.
- `deep`, USB cable plugged in: the phone slept 13 s by the wall clock
  (`slept=13s`, all non-boot CPUs down) and woke on its own, before the planned
  press. `pm_wakeup_irq` was empty. The kernel timestamps do not advance in
  deep sleep, so they show under 1 s for both runs. The wake source is unknown.
- `deep`, cable unplugged: woke with `wakeirq=116` (`pmic_pwrkey`) and the screen
  came on normally. The panel was already off when it suspended, so this was
  the `blank` case, and it slept 3 s, earlier than the planned press.
- So the power button does wake the phone from deep suspend.

Runs with no button press, the RTC alarm 120 s ahead:

| Mode | Slept | Woken by |
|---|---|---|
| `deep` | 36 s | unknown; only `qcom-battmgr-usb` rose in `wakeup_sources` |
| `deep` | 83 s | unknown; no wakeup source rose |
| `deep`, `pm_debug_messages` on | 31 s | unknown; no "Triggering wakeup" line |
| `s2idle`, `pm_debug_messages` on | 121 s | IRQ 115, `pm8xxx_rtc_alarm` |

- With the 13 s run above, all four `deep` runs without a button wake ended
  early, and Linux saw no wakeup IRQ. Inferred: the firmware ends PSCI system
  suspend on remote-processor or other activity (`glink-smem`, `ipcc`,
  `aoss-qmp` fired across the sleep), and Linux resumes fully. In `s2idle`, the
  kernel only resumes for an armed wakeup source.
- The USB cable state was not logged and was not confirmed by the owner for
  these runs, so the earlier cable-in and cable-out labels are unconfirmed.
  The finding is about the mode, not the cable.
- `s2idle` and the power key: suspended directly, it woke on IRQ 116
  (`pmic_pwrkey`). Through `systemctl suspend` with the drop-in below and the
  screen lit, the first press lit the screen and the second turned it off.
- Fix shipped in `device-xiaomi-redwood` r21: `MemorySleepMode=s2idle` in
  `/usr/lib/systemd/sleep.conf.d/10-redwood.conf`.
- Not done yet: battery drain in `s2idle` against `deep`, and a long idle
  suspend from Phosh itself. Future runs should log
  `/sys/class/power_supply/*usb*/online`.

## Test

Run over SSH. Each suspend below arms an RTC alarm 120 s ahead, so the phone
comes back even if the button does nothing.

### 1. Awake: does the key work, and is it a wake source

```sh
cat /sys/power/mem_sleep /proc/cmdline
grep . /sys/bus/platform/devices/*pwrkey*/power/wakeup      # expect: enabled
grep -E 'pmic_pwrkey|pmic_resin|rtc_alarm' /proc/interrupts
# press the power button once, then:
grep pmic_pwrkey /proc/interrupts                           # count must rise
```

### 2. Suspend test script

```sh
cat > /var/tmp/wake-test.sh <<'EOF'
#!/bin/sh
# usage: wake-test.sh s2idle|deep lit|blank
sleep 10	# time to set the screen; also survives a closing SSH session
echo "mode=$1 screen=$2"
state() {
	grep -E 'pmic_pwrkey|pmic_resin|rtc_alarm' /proc/interrupts
	grep . /sys/class/drm/card*-DSI-1/enabled /sys/class/drm/card*-DSI-1/dpms \
		/sys/class/backlight/*/brightness /sys/class/backlight/*/bl_power
}
echo "$1" > /sys/power/mem_sleep
cat /sys/power/mem_sleep
echo "--- before"; state
echo 0 > /sys/class/rtc/rtc0/wakealarm
echo +120 > /sys/class/rtc/rtc0/wakealarm
t0=$(date +%s)
echo mem > /sys/power/state
echo "rc=$? slept=$(($(date +%s) - t0))s"
echo "wakeirq=$(cat /sys/power/pm_wakeup_irq)"
echo 0 > /sys/class/rtc/rtc0/wakealarm
sleep 3
echo "--- after"; state
cat /sys/power/suspend_stats/success /sys/power/suspend_stats/fail
dmesg | grep -iE 'PM:|wakeup|panel|dsi|dpu' | tail -40
EOF
```

Run all four combinations, one at a time. `lit` or `blank` is the screen state
at the moment of suspend, which you set by hand in the first 10 s:

- `lit`: touch or press until the screen is on, then leave it.
- `blank`: press the power button until the screen is off.

```sh
sudo sh -c 'nohup sh /var/tmp/wake-test.sh s2idle lit >/var/tmp/wake-s2idle-lit.log 2>&1 &'
sudo sh -c 'nohup sh /var/tmp/wake-test.sh s2idle blank >/var/tmp/wake-s2idle-blank.log 2>&1 &'
sudo sh -c 'nohup sh /var/tmp/wake-test.sh deep lit >/var/tmp/wake-deep-lit.log 2>&1 &'
sudo sh -c 'nohup sh /var/tmp/wake-test.sh deep blank >/var/tmp/wake-deep-blank.log 2>&1 &'
```

Time from pressing Enter: set the screen within 10 s, press the power button
**once** at 30 s and note what the screen does, then press again at 45 s. Check
the `before` block in each log: `dpms` and the backlight values must show the
state you meant to test, otherwise repeat the run.

Unplug and replug USB if SSH does not return.

### 3. Read the result

```sh
head -n 100 /var/tmp/wake-*.log
```

- `slept` well under 120 and `wakeirq` equal to the `pmic_pwrkey` number (first
  column of `/proc/interrupts`): the button wakes the phone.
- `slept` about 120 and `wakeirq` equal to the `rtc_alarm` number: the button
  did not wake it.
- `slept` of a few seconds with another `wakeirq`: something else woke it. Look
  that number up in `/proc/interrupts` and repeat.
- Candidate 1 is confirmed if both `lit` and `blank` runs woke by `pmic_pwrkey`,
  but in `lit` the first press left the screen dark and the second lit it, while
  in `blank` the first press lit it.

### 4. The logind path

This is a separate check from candidate 1: here Phosh is told about the suspend.

```sh
sudo sh -c 'echo 0 >/sys/class/rtc/rtc0/wakealarm; echo +120 >/sys/class/rtc/rtc0/wakealarm; nohup sh -c "sleep 10; systemctl suspend" >/dev/null 2>&1 &'
```

Run it once with the screen lit and once blanked, with the same timing as step 2.
If the first press leaves the screen dark here, a logind suspend has the problem
too, and Phosh's resume handling needs tracing.
