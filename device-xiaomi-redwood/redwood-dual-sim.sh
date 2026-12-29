#!/bin/sh
# Bring both SIMs into service, in the order Android uses: with the radio off,
# activate the secondary subscription, then the primary one. Activating the
# second SIM with the radio already on leaves it without service.

q() { qmicli -p -d qrtr://0 "$@" 2>/dev/null; }

# application id of the first application on the card in slot $1
aid() {
	printf '%s\n' "$status" | awk -v s="Slot [$1]" \
		'/Slot \[/ {f = index($0, s)} f && /Application ID:/ {getline; gsub(/[[:space:]]/, ""); print; exit}'
}

# the modem and its cards take a while to appear after boot
for i in $(seq 30); do
	status=$(q --uim-get-card-status)
	a1=$(aid 1)
	a2=$(aid 2)
	[ -n "$a1" ] && [ -n "$a2" ] && break
	sleep 2
done
if [ -z "$a1" ] || [ -z "$a2" ]; then
	echo "two SIM cards not found, leaving the modem alone"
	exit 0
fi

session() { q --uim-change-provisioning-session="session-type=$1-gw-provisioning,$2" >/dev/null; }

q --dms-set-operating-mode=low-power >/dev/null || exit 1
# whatever happens next, do not leave the radio off
trap 'q --dms-set-operating-mode=online >/dev/null' EXIT
session secondary activate=no
session primary activate=no
session secondary "activate=yes,slot=2,aid=$a2"
rc=$?
session primary "activate=yes,slot=1,aid=$a1" || rc=1
exit $rc
