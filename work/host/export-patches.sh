#!/bin/sh
# Refresh the ModemManager dual SIM patch of the port fork from the worktree and
# copy both packages into pmaports.
set -eu
cd "$(dirname "$0")"
patch=port-redwood/modemmanager/0003-qmi-second-modem-object-for-the-second-SIM.patch
idx=$(mktemp -u)
GIT_INDEX_FILE=$idx git -C mm-redwood read-tree HEAD
GIT_INDEX_FILE=$idx git -C mm-redwood add -A
header=$(sed '/^---$/q' "$patch")
{ printf '%s\n\n' "$header"; GIT_INDEX_FILE=$idx git -C mm-redwood diff --cached --stat --patch fd7977e9; } >"$patch.new"
mv "$patch.new" "$patch"
rm "$idx"
aports=$HOME/.local/var/pmbootstrap/cache_git/pmaports/temp
for p in libqmi modemmanager; do
	rm -rf "${aports:?}/$p"
	cp -r "port-redwood/$p" "$aports/$p"
done
