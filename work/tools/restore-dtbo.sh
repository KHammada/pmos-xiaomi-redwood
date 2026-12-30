#!/usr/bin/env bash
# Put the PixelOS boot and dtbo partitions back after ram-test.sh. Works offline.
# boot too: the RAM-booted system may have flashed its own kernel there.
set -euo pipefail
kit=${KIT:-$HOME/redwood-build/test-kit}
backup=${BACKUP:-$HOME/Documents/redwood-backup}
var() { fastboot getvar "$1" 2>&1 | sed -n "s/^$1: //p"; }

echo "Waiting for the phone in fastboot (Volume Down + Power)..."
[ "$(var product)" = redwood ] || { echo "error: not a redwood" >&2; exit 1; }
(cd "$backup" && grep -E ' (boot|dtbo)_[ab]\.img$' SHA256SUMS | sha256sum -c --quiet) ||
	{ echo "error: backup images are damaged" >&2; exit 1; }
for s in a b; do
	fastboot flash "boot_$s" "$backup/boot_$s.img"
	fastboot flash "dtbo_$s" "$backup/dtbo_$s.img"
done
# also resets the retry counter if failed boots used it up
slot=$(cat "$kit/slot" 2>/dev/null || echo a)
fastboot set_active "$slot"
fastboot reboot
echo "Done. PixelOS should boot from slot $slot."
