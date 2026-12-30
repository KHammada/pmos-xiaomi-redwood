#!/usr/bin/env bash
# RAM-boot the built kernel on redwood and collect its logs. Works offline.
# Writes to the phone: erases dtbo_a and dtbo_b only (restore-dtbo.sh undoes it).
# userdata and boot are not touched. The booted image opens a debug shell before
# looking for the rootfs (telnet 172.16.42.1); ram-rootfs.py continues from it.
set -euo pipefail
kit=${KIT:-$HOME/redwood-build/test-kit}
backup=${BACKUP:-$HOME/Documents/redwood-backup}
log=$kit/logs/$(date +%F-%H%M%S)
die() { echo "error: $*" >&2; exit 1; }
var() { fastboot getvar "$1" 2>&1 | sed -n "s/^$1: //p"; }

"$(dirname "$0")/ram-boot-img.py" "$kit/boot.img" "$kit/boot-ram.img" || die "cannot prepare boot-ram.img"
for s in a b; do
	f=dtbo_$s.img
	grep " $f\$" "$backup/SHA256SUMS" | (cd "$backup" && sha256sum -c --quiet -) || die "bad backup $f"
done

echo "Waiting for the phone in fastboot (Volume Down + Power)..."
[ "$(var product)" = redwood ] || die "not a redwood"
[ "$(var unlocked)" = yes ] || die "bootloader is locked"
slot=$(var current-slot)
echo "Active slot: $slot. PixelOS will NOT boot until you run restore-dtbo.sh."
read -rp "Type yes to continue: " a
[ "$a" = yes ] || die "cancelled, nothing was written"

mkdir -p "$log"
echo "$slot" >"$kit/slot"
fastboot erase dtbo_a
fastboot erase dtbo_b
fastboot reboot bootloader
sleep 5
fastboot boot "$kit/boot-ram.img" || die "RAM boot refused; run restore-dtbo.sh now"

echo "Booting. Watch the screen. Waiting up to 150 s for USB networking..."
for _ in $(seq 75); do
	ping -c1 -W1 172.16.42.1 >/dev/null 2>&1 && break
	sleep 1
done
ping -c1 -W1 172.16.42.1 >/dev/null 2>&1 ||
	die "no network. Note what the screen shows, then run restore-dtbo.sh"

echo "Phone is up. Collecting logs from the debug shell..."
"$(dirname "$0")/collect-logs.py" "$log/device.log" || echo "log collection failed; try: telnet 172.16.42.1"
echo "When done: hold Volume Down + Power until fastboot, then run restore-dtbo.sh"
