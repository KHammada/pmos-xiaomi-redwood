#!/usr/bin/env bash
# Copy the work notes, tools, host scripts and local kernel patches into the port
# fork, branch redwood-work, and push it. The fork is public: the list is explicit.
set -euo pipefail
project=$(cd "$(dirname "$(readlink -f "$0")")/.." && pwd)
build=$HOME/redwood-build
kernel=$build/fp-kernel/linux-7.2.9-sc7280
wt=$build/fork-work

[ -d "$wt" ] || git -C "$build/port-redwood" worktree add -q -B redwood-work "$wt" modem-dual-sim
rm -rf "$wt/work" "$wt/kernel/local"
mkdir -p "$wt/work/docs" "$wt/work/tools" "$wt/work/host" "$wt/kernel/local"

# left out: tee/ and whatsapp/ (the owner decides), Android logs, everything else in the project folder
(cd "$project/docs" && cp -r --parents ./*.md audio/*.md fingerprint/*.md camera/README.md camera/analysis/*.py "$wt/work/docs/")
# the data profile belongs to the SIM, not to the port
sed -i 's/con-name mtn gsm.apn internet/con-name mobile gsm.apn <apn>/; s/nmcli con up mtn/nmcli con up mobile/' "$wt/work/docs/ram-test.md"
cp "$project"/tools/*.{py,sh} "$wt/work/tools/"
cp "$build"/{bake-image,build,export-patches,install-extra,phone}.sh "$wt/work/host/"

# the series keeps its authors; the two q6cvp commits become one patch
base=$(git -C "$kernel" log --format=%H --grep='^arm64: dts: qcom: add Xiaomi Redwood$')
last=$(git -C "$kernel" log --format=%H --grep='sm7325-xiaomi-redwood: add Goodix fingerprint sensor$')
git -C "$kernel" format-patch -q -o "$wt/kernel/local" "$base..$last"
git -C "$kernel" diff "$last" HEAD >"$wt/kernel/local/0051-q6cvp-fill-the-media-format-channel-map.patch"
cat >"$wt/kernel/local/README.md" <<'EOF'
# Kernel patches not yet wired into the package build

Apply in order on `v7.2.9-sc7280` with the redwood device tree patch.
0001-0045 add the QSEECOM TEE driver, 0046-0050 the Goodix fingerprint sensor,
0051 fixes the voice call media format (call microphone, untested on a call).
EOF

if grep -rIlE '\b09[3-9][0-9]{7}\b' "$wt/work" "$wt/kernel/local"; then
	echo "phone number found, not publishing" >&2
	exit 1
fi
git -C "$wt" add -A
git -C "$wt" diff --cached --quiet || git -C "$wt" commit -q -m "work notes, tools and local kernel patches"
git -C "$wt" push -q -u origin redwood-work
git -C "$wt" log --oneline -1
