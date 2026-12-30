#!/system/bin/sh
# Capture the Android camera driver's CCI writes and power sequence (run as root).
#   camera-trace.sh SECONDS [OUTFILE]
# Restores the driver's debug parameters and the tracing state on exit.
secs=${1:?usage: camera-trace.sh SECONDS [OUTFILE]}
out=${2:-/data/local/tmp/camera-trace.log}
P=/sys/module/camera/parameters
T=/sys/kernel/tracing
E=$T/events/camera/cam_log_debug

mdl=$(cat $P/debug_mdl) type=$(cat $P/debug_type) prio=$(cat $P/debug_priority)
# An unexpanded buffer reads as "7 (expanded: 1408)".
buf=$(sed 's/.*expanded: \([0-9]*\).*/\1/' $T/buffer_size_kb)
on=$(cat $T/tracing_on)

restore() {
	echo $mdl > $P/debug_mdl; echo $type > $P/debug_type; echo $prio > $P/debug_priority
	echo 0 > $E/enable; echo 0 > $E/filter
	[ -n "$reader" ] && kill $reader
	echo $on > $T/tracing_on; echo > $T/trace; echo $buf > $T/buffer_size_kb
}
trap restore EXIT
trap 'exit 1' INT TERM HUP

echo 16384 > $T/buffer_size_kb; echo > $T/trace
echo 'msg ~ "*CAM-CCI*" || msg ~ "*cam_io_w_mb*" || msg ~ "*CAM-SENSOR*" || msg ~ "*regulator*" || msg ~ "*gpio*" || msg ~ "*clk*"' > $E/filter || exit 1
echo 1 > $E/enable
echo 1 > $P/debug_type; echo 0 > $P/debug_priority; echo 0xffffffff > $P/debug_mdl
echo 1 > $T/tracing_on
cat $T/trace_pipe > $out & reader=$!
sleep $secs
echo "lost events: $(cat $T/per_cpu/cpu*/stats | grep -E 'overrun|dropped' | awk '{s+=$NF} END {print s}')"
ls -l $out
