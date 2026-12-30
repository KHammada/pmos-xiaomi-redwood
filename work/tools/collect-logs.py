#!/usr/bin/env python3
"""Wait for the initramfs debug shell and save the device logs.

usage: collect-logs.py OUTFILE [WAIT_SECONDS]
Binds to the phone's USB interface so a VPN on the host cannot capture the traffic.
"""
import os
import socket
import sys
import time

HOST = "172.16.42.1"
MARK = b"__END__\r"


def usb_interface():
    for name in os.listdir("/sys/class/net"):
        driver = os.path.realpath(f"/sys/class/net/{name}/device/driver")
        if driver.rsplit("/", 1)[-1] in ("cdc_ncm", "rndis_host"):
            return name
    return None


def connect(deadline):
    while time.time() < deadline:
        iface = usb_interface()
        if iface:
            s = socket.socket()
            s.setsockopt(socket.SOL_SOCKET, socket.SO_BINDTODEVICE, iface.encode())
            s.settimeout(5)
            if s.connect_ex((HOST, 23)) == 0:
                return s
            s.close()
        time.sleep(3)
    raise SystemExit("no debug shell before the deadline")


s = connect(time.time() + (int(sys.argv[2]) if len(sys.argv) > 2 else 420))
time.sleep(2)
s.sendall(
    b"uname -a; cat /proc/cmdline; dmesg; echo ==LOG; cat /pmOS_init.log; echo ==DEV; "
    b"ls /sys/class/drm /sys/class/net /dev/input; cat /proc/partitions; "
    b'echo ==PSTORE; head -n 2000 /sys/fs/pstore/*; echo __END""__\n'
)
out, end = b"", time.time() + 60
try:
    while MARK not in out and time.time() < end:
        chunk = s.recv(65536)
        if not chunk:
            break
        out += chunk
except socket.timeout:
    pass
open(sys.argv[1], "wb").write(out)
print(f"saved {len(out)} bytes to {sys.argv[1]}")
