#!/usr/bin/env python3
"""Boot the full system from the phone's RAM, without installing it.

Run while the phone sits in the early debug shell that ram-test.sh boots into.
Sends the rootfs image over USB into a tmpfs, attaches it as a loop device and
lets the initramfs continue booting. Nothing is written to phone storage, and
everything is lost on reboot.

usage: ram-rootfs.py [IMAGE]
"""
import hashlib
import os
import socket
import subprocess
import sys
import time

HOST = "172.16.42.1"
PORT = 9999


def usb_socket():
    for name in os.listdir("/sys/class/net"):
        driver = os.path.realpath(f"/sys/class/net/{name}/device/driver")
        if driver.rsplit("/", 1)[-1] in ("cdc_ncm", "rndis_host"):
            s = socket.socket()
            s.setsockopt(socket.SOL_SOCKET, socket.SO_BINDTODEVICE, name.encode())
            return s
    raise SystemExit("phone USB network not found")


shell = usb_socket()
shell.settimeout(600)  # hashing the image on the phone can take minutes
shell.connect((HOST, 23))
time.sleep(1)
seq = 0


def run(command):
    """Run a command in the phone shell, return its output; exit if it fails."""
    global seq
    seq += 1
    mark = f"@@{seq}:".encode()
    # the quotes keep the echoed command line from matching the marker
    shell.sendall(f"{command}; echo @''@{seq}:$?:\n".encode())
    out = b""
    while True:
        at = out.find(mark)
        if at >= 0 and out.find(b":", at + len(mark)) >= 0:
            break
        chunk = shell.recv(65536)
        if not chunk:
            raise SystemExit("phone shell closed")
        out += chunk
    status = out[at + len(mark) :].split(b":")[0]
    text = out[:at].decode(errors="replace")
    if status != b"0":
        raise SystemExit(f"failed ({status.decode()}): {command}\n{text[-600:]}")
    return text


image = sys.argv[1] if len(sys.argv) > 1 else os.path.expanduser("~/redwood-build/test-kit/xiaomi-redwood.img")
with open(image, "rb") as f:
    if f.read(4) == b"\x3a\xff\x26\xed":  # Android sparse, only fastboot unpacks it
        raw = image.removesuffix(".img") + ".raw"
        subprocess.run(["simg2img", image, raw], check=True)
        image = raw
size = os.path.getsize(image)

# PMOS_LOGS only exists in the shell shown after a failed boot, which never continues
run("! blkid | grep -q PMOS_LOGS")
run("mkdir -p /ramimg && { grep -q ' /ramimg ' /proc/mounts || mount -t tmpfs -o size=5G tmpfs /ramimg; }")
run(f"(nc -l -p {PORT} > /ramimg/root.img &)")
time.sleep(1)

digest = hashlib.sha256()
data = usb_socket()
data.connect((HOST, PORT))
start = time.time()
with open(image, "rb") as f:
    while chunk := f.read(1 << 20):
        digest.update(chunk)
        data.sendall(chunk)
data.shutdown(socket.SHUT_WR)
data.close()
print(f"sent {size >> 20} MB in {time.time() - start:.0f} s")

run(f"for i in $(seq 60); do [ $(stat -c %s /ramimg/root.img) = {size} ] && break; sleep 1; done")
run("pkill -f 'nc -l -p' || true")
if digest.hexdigest() not in run("sha256sum /ramimg/root.img"):
    raise SystemExit("checksum mismatch after transfer")
print("checksum ok")

run("losetup -P -b 4096 -f /ramimg/root.img && sleep 2")
# continuing without both filesystems leaves the phone searching forever
run("blkid | grep -q pmOS_boot && blkid | grep -q pmOS_root")
print("both partitions visible")

# A kernel built by make-kit.py needs its own modules in the rootfs.
modules = os.environ.get("MODULES_TAR")
if modules:
    with open(modules, "rb") as f:
        payload = f.read()
    run(f"(nc -l -p {PORT} > /ramimg/modules.tar &)")
    time.sleep(1)
    with usb_socket() as data:
        data.connect((HOST, PORT))
        data.sendall(payload)
    run(f"for i in $(seq 60); do [ $(stat -c %s /ramimg/modules.tar) = {len(payload)} ] && break; sleep 1; done")
    if hashlib.sha256(payload).hexdigest() not in run("sha256sum /ramimg/modules.tar"):
        raise SystemExit("module checksum mismatch after transfer")

# First boot copies the firmware from the phone's partitions (mounted read-only)
# and then reboots, which would discard the RAM system. Run that step here so the
# service finds the firmware present and skips itself.
run(
    "mkdir -p /ramroot && mount $(blkid -L pmOS_root) /ramroot && "
    "for d in dev proc sys; do mount --rbind /$d /ramroot/$d && mount --make-rslave /ramroot/$d; done && "
    "mount -t tmpfs tmpfs /ramroot/tmp"
)
if modules:
    run("tar -C /ramroot/usr -xf /ramimg/modules.tar && rm /ramimg/modules.tar")
# keep package installs on the RAM system from flashing its kernel over Android's
run("echo 'deviceinfo_flash_kernel_on_update=\"false\"' >>/ramroot/etc/deviceinfo")
print(run("chroot /ramroot /usr/libexec/redwood-firmware-setup 2>&1")[-300:])
run("test -s /ramroot/lib/firmware/qcom/sm7325/xiaomi/redwood/modem.mbn")
run("umount /ramroot/tmp && for d in dev proc sys; do umount -l /ramroot/$d; done && umount /ramroot")

# continue_boot removes the USB serial function, which blocks init for as long as
# the debug shell's ttyGS0 getty keeps that port open
print(
    run(
        "for p in /proc/[0-9]*; do ls -l $p/fd 2>/dev/null | grep -q ttyGS0 && "
        "{ echo holder: $(tr '\\0' ' ' <$p/cmdline); kill -9 ${p#/proc/}; }; done; true"
    )[-400:]
)
# if the USB gadget still does not come back, rebind it and reopen a shell to look
rescue = (
    "sleep 20; g=/config/usb_gadget/g1; [ -d $g ] || g=/sys/kernel/config/usb_gadget/g1; "
    '[ -n "$(cat $g/UDC)" ] && exit; '
    "echo ram-rootfs: gadget left unbound, init stack: $(cat /proc/1/stack) >/dev/kmsg; "
    "ls /sys/class/udc >$g/UDC; telnetd -b 172.16.42.1:23 -l /bin/sh"
)
run(f"(setsid sh -c '{rescue}' >/dev/null 2>&1 &)")
shell.sendall(b"pmos_continue_boot\n")
time.sleep(2)
print("continuing boot; watch the screen")

for _ in range(60):
    time.sleep(5)
    try:
        probe = usb_socket()
    except SystemExit:
        continue  # the gadget is being set up again
    probe.settimeout(3)
    with probe:
        if probe.connect_ex((HOST, 22)) == 0:
            print("system is up: SSH answers")
            break
else:
    raise SystemExit("no SSH after 5 minutes; report what the screen shows")

# personal settings (SIM profile and the like) live outside the repo
hook = os.path.expanduser("~/redwood-build/on-boot.sh")
if os.access(hook, os.X_OK):
    print("on-boot.sh rc =", subprocess.call([hook]))
