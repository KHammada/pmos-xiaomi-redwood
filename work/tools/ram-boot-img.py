#!/usr/bin/env python3
"""Make a boot image that opens the debug shell before looking for the rootfs.

usage: ram-boot-img.py boot.img boot-ram.img

Adds pmos.debug-shell to the header's kernel cmdline, so init_2nd.sh waits for
pmos_continue_boot before mount_subpartitions. The shell shown after a failed
boot is not usable for that: fail_halt_boot loops forever once it returns.
"""
import sys

CMDLINE = slice(64, 64 + 512)


def main(source, target):
    image = bytearray(open(source, "rb").read())
    if image[:8] != b"ANDROID!":
        raise SystemExit("not an Android boot image")
    cmdline = bytes(image[CMDLINE]).rstrip(b"\0") + b" pmos.debug-shell"
    if len(cmdline) >= 512:
        raise SystemExit("kernel cmdline too long")
    image[CMDLINE] = cmdline.ljust(512, b"\0")
    open(target, "wb").write(image)


if __name__ == "__main__":
    main(*sys.argv[1:3])
