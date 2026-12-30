#!/usr/bin/env bash
# Put our packages, the dual-SIM service and the fingerprint tools into a copy of
# the RAM-boot image, so nothing has to be installed after booting. Run as root.
set -euo pipefail
cd "$(dirname "$(readlink -f "$0")")"
src=test-kit/xiaomi-redwood.raw
out=test-kit/xiaomi-redwood-baked.raw
port=port-redwood/device-xiaomi-redwood
qemu_apk=$(ls -t /home/karam/.local/var/pmbootstrap/cache_apk_x86_64/qemu-aarch64-*.apk | head -1)
mnt=$(mktemp -d)
loop=

cleanup() {
	mountpoint -q "$mnt" && umount -R "$mnt"
	[ -n "$loop" ] && losetup -d "$loop"
	rmdir "$mnt"
}
trap cleanup EXIT

cp --reflink=auto "$src" "$out"
truncate -s +512M "$out"
loop=$(losetup -b 4096 -P -f --show "$out")
sfdisk -q --relocate gpt-bak-std "$loop"
echo ', +' | sfdisk -q --no-reread -N 2 "$loop"
partx -u "$loop"
e2fsck -fp "${loop}p2"
resize2fs "${loop}p2"

mount "${loop}p2" "$mnt"
mount "${loop}p1" "$mnt/boot"
for d in dev proc sys; do
	mount --rbind "/$d" "$mnt/$d"
	mount --make-rslave "$mnt/$d"
done
mount -t tmpfs tmpfs "$mnt/tmp"

# binfmt_misc looks the interpreter up inside the chroot
tar -xzf "$qemu_apk" -C "$mnt/tmp" usr/bin/qemu-aarch64 2>/dev/null
install -m755 "$mnt/tmp/usr/bin/qemu-aarch64" "$mnt/usr/bin/qemu-aarch64-static"

# set before apk runs, so no trigger can flash a kernel over Android's
grep -q '^deviceinfo_flash_kernel_on_update="false"' "$mnt/etc/deviceinfo" ||
	echo 'deviceinfo_flash_kernel_on_update="false"' >>"$mnt/etc/deviceinfo"
mkdir "$mnt/tmp/pkgs"
cp apk-extra/pkgs/*.apk "$mnt/tmp/pkgs/"
chroot "$mnt" /bin/sh -c 'apk add --no-network --force-non-repository --allow-untrusted /tmp/pkgs/*.apk'
rm "$mnt/usr/bin/qemu-aarch64-static"

install -Dm755 "$port/redwood-dual-sim.sh" "$mnt/usr/libexec/redwood-dual-sim"
install -Dm644 "$port/redwood-dual-sim.service" "$mnt/usr/lib/systemd/system/redwood-dual-sim.service"
mkdir -p "$mnt/usr/lib/systemd/system/multi-user.target.wants"
ln -sfn ../redwood-dual-sim.service "$mnt/usr/lib/systemd/system/multi-user.target.wants/redwood-dual-sim.service"
install -Dm644 "$port/60-redwood-second-sim.conf" "$mnt/usr/lib/NetworkManager/conf.d/60-redwood-second-sim.conf"

install -Dm755 -t "$mnt/opt/fp" fp-bin/qsee-supplicant fp-bin/qsee-app-loader
install -m644 -t "$mnt/opt/fp" "$port/squash_mdt.py" /home/karam/Projects/redwood-linux/tools/gf-probe.py
cat >"$mnt/opt/fp/start.sh" <<'EOF'
#!/bin/sh
# Load the Goodix trusted app (run as root). The app comes from the phone's modem partition.
set -e
mkdir -p /tmp/modem /var/lib/qsee-supplicant
chmod 700 /var/lib/qsee-supplicant
mount -o ro,nodev,noexec /dev/disk/by-partlabel/modem_a /tmp/modem
python3 /opt/fp/squash_mdt.py /tmp/modem/image/gfred.mdt /lib/firmware/gfred.mbn
umount /tmp/modem
systemd-run -q --unit=fp-supp /opt/fp/qsee-supplicant --state-dir /var/lib/qsee-supplicant
sleep 3
systemd-run -q --unit=fp-gfred /opt/fp/qsee-app-loader gfred
sleep 12
systemctl is-active fp-supp fp-gfred
EOF
chmod 755 "$mnt/opt/fp/start.sh"

df -m "$mnt" | tail -1
chroot_versions=$(grep -A1 -E '^P:(modemmanager|libqmi|chatty)$' "$mnt"/{,usr/}lib/apk/db/installed 2>/dev/null | grep '^.*V:' || true)
echo "$chroot_versions"
cleanup
trap - EXIT
chown karam: "$out"
echo "baked: $out"
