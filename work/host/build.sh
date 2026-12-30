#!/bin/sh
# Build the redwood image. Must run without the "no new privileges" flag (sudo).
export PATH="$HOME/.local/bin:$PATH"
unset CI
cd "$(dirname "$0")" || exit 1
rx=/sys/class/net/enp0s20f0u4/statistics/rx_bytes
start=$(cat $rx 2>/dev/null || echo 0)
pmbootstrap checksum device-xiaomi-redwood linux-postmarketos-qcom-sc7280 &&
pmbootstrap -y install --password 147147
echo "BUILD rc=$? downloaded=$((($(cat $rx 2>/dev/null || echo 0) - start) / 1048576))MB"
