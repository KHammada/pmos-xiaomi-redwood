#!/usr/bin/env bash
# Copy the work notes, tools and host scripts into the port fork, branch
# redwood-work, and push it. The fork is public: the list is explicit.
set -euo pipefail
project=$(cd "$(dirname "$(readlink -f "$0")")/.." && pwd)
build=$HOME/redwood-build
wt=$build/fork-work

[ -d "$wt" ] || git -C "$build/port-redwood" worktree add -q -B redwood-work "$wt" modem-dual-sim
git -C "$wt" merge -q --no-edit modem-dual-sim
rm -rf "$wt/work"
mkdir -p "$wt/work/docs" "$wt/work/tools" "$wt/work/host"

# left out: tee/ and whatsapp/ (the owner decides), Android logs, everything else in the project folder
(cd "$project/docs" && cp -r --parents ./*.md audio/*.md fingerprint/*.md camera/README.md camera/analysis/*.py "$wt/work/docs/")
# the data profile belongs to the SIM, not to the port
sed -i 's/con-name mtn gsm.apn internet/con-name mobile gsm.apn <apn>/; s/nmcli con up mtn/nmcli con up mobile/' "$wt/work/docs/ram-test.md"
cp "$project"/tools/*.{py,sh} "$wt/work/tools/"
cp "$build"/{bake-image,build,export-patches,install-extra,phone}.sh "$wt/work/host/"

if grep -rIlE '\b09[3-9][0-9]{7}\b' "$wt/work"; then
	echo "phone number found, not publishing" >&2
	exit 1
fi
git -C "$wt" add -A
git -C "$wt" diff --cached --quiet || git -C "$wt" commit -q -m "work notes, tools and local kernel patches"
git -C "$wt" push -q -u origin redwood-work
git -C "$wt" log --oneline -1
