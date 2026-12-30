#!/bin/sh
# Run the shell script read from stdin as root on the RAM-booted phone.
d=$(dirname "$(readlink -f "$0")")
{ echo 147147; cat; } | SSH_ASKPASS=$d/askpass.sh SSH_ASKPASS_REQUIRE=force timeout 90 ssh \
	-o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null -o LogLevel=ERROR \
	user@172.16.42.1 "sudo -S -p '' sh -s"
