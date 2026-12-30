#!/usr/bin/env bash
# Copy the downloaded packages to the RAM-booted phone and install them offline.
set -euo pipefail
cd "$(dirname "$0")"

# phone.sh only takes a script on stdin, so the packages travel inside it
{
	echo 'set -e; rm -rf /tmp/pkgs; base64 -d <<"END" | tar -C /tmp -xf -'
	tar -C apk-extra -cf - pkgs | base64
	echo END
	cat <<'EOF'
grep -q '^deviceinfo_flash_kernel_on_update="false"' /etc/deviceinfo ||
	echo 'deviceinfo_flash_kernel_on_update="false"' >>/etc/deviceinfo
boot=$(readlink -f /dev/disk/by-partlabel/boot_a)
before=$(sha256sum "$boot")
apk add --no-network --force-non-repository --allow-untrusted /tmp/pkgs/*.apk
[ "$before" = "$(sha256sum "$boot")" ] || { echo "WARNING: boot_a changed; run restore-dtbo.sh before PixelOS"; exit 1; }
echo "installed; boot_a unchanged"
rm -rf /tmp/pkgs
EOF
} | ./phone.sh
