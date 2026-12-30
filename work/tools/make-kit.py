#!/usr/bin/env python3
"""Make a RAM-test kit for a locally built kernel, without sudo or pmbootstrap.

usage: make-kit.py BASE_KIT BUILD_DIR STAGE_DIR OUT_KIT DTB_NAME

The initramfs gets new builds of only the modules it already had: a driver
loaded from there runs before the rootfs, so before its firmware exists.

Takes the header and initramfs of BASE_KIT/boot.img, swaps in the kernel and
DTB from BUILD_DIR, appends the modules in STAGE_DIR to the initramfs, and
packs those modules as OUT_KIT/modules.tar for ram-rootfs.py.
"""
import gzip
import os
import struct
import subprocess
import sys
from pathlib import Path


def main(base, build, stage, out, dtb_name):
    base, build, stage, out = map(Path, (base, build, stage, out))
    out.mkdir(parents=True, exist_ok=True)
    image = (base / "boot.img").read_bytes()
    if image[:8] != b"ANDROID!" or struct.unpack_from("<I", image, 40)[0] != 2:
        raise SystemExit("base boot.img is not a header v2 image")
    _, kernel_addr, _, ramdisk_addr, _, second_addr, tags, page = struct.unpack_from("<8I", image, 8)
    dtb_addr = struct.unpack_from("<Q", image, 1652)[0]
    cmdline = image[64:576].rstrip(b"\0").decode()

    dtb = build / "arch/arm64/boot/dts/qcom" / f"{dtb_name}.dtb"
    kernel = out / "kernel"
    kernel.write_bytes(gzip.compress((build / "arch/arm64/boot/Image").read_bytes(), 9) + dtb.read_bytes())

    releases = os.listdir(stage / "lib/modules")
    if len(releases) != 1:
        raise SystemExit(f"expected one module release in {stage}, found {releases}")
    mods = f"lib/modules/{releases[0]}"
    names = subprocess.run(
        ["find", mods, "(", "-type", "f", "-o", "-type", "d", ")"],
        cwd=stage, check=True, capture_output=True, text=True,
    ).stdout.split()
    # only new builds of what the base initramfs has, plus the depmod indexes
    plain = subprocess.run(["zstdcat", base / "initramfs"], check=True, capture_output=True).stdout
    had = subprocess.run(["cpio", "-t", "--quiet"], input=plain, check=True, capture_output=True).stdout
    wanted = {Path(n).name for n in had.decode().split() if ".ko" in n}
    names = [n for n in names if (stage / n).is_dir() or ".ko" not in n or Path(n).name in wanted]
    missing = wanted - {Path(n).name for n in names}
    if missing:
        raise SystemExit(f"not in the new build: {sorted(missing)}")
    # the initramfs has /lib -> usr/lib, so unpack under usr/
    listing = "usr\nusr/lib\nusr/lib/modules\n" + "".join(f"usr/{n}\n" for n in names)
    root = out / "cpio-root"
    subprocess.run(["rm", "-rf", root], check=True)
    (root / "usr/lib").mkdir(parents=True)
    subprocess.run(["cp", "-a", stage / "lib/modules", root / "usr/lib/"], check=True)
    cpio = subprocess.run(
        ["cpio", "-o", "-H", "newc", "--owner=0:0", "--quiet"],
        cwd=root, input=listing.encode(), check=True, capture_output=True,
    ).stdout
    extra = subprocess.run(["zstd", "-q", "-19"], input=cpio, check=True, capture_output=True).stdout
    ramdisk = out / "initramfs"
    ramdisk.write_bytes((base / "initramfs").read_bytes() + extra)
    subprocess.run(["tar", "--owner=0", "--group=0", "-C", root / "usr", "-cf", out / "modules.tar", "lib"], check=True)
    subprocess.run(["rm", "-rf", root], check=True)

    subprocess.run(
        ["mkbootimg", "--header_version", "2", "--base", "0", "--pagesize", str(page),
         "--kernel", kernel, "--ramdisk", ramdisk, "--dtb", dtb, "--cmdline", cmdline,
         "--kernel_offset", hex(kernel_addr), "--ramdisk_offset", hex(ramdisk_addr),
         "--second_offset", hex(second_addr), "--tags_offset", hex(tags),
         "--dtb_offset", hex(dtb_addr), "-o", out / "boot.img"],
        check=True,
    )
    print(f"{releases[0]}: boot.img {(out / 'boot.img').stat().st_size >> 20} MB")


if __name__ == "__main__":
    main(*sys.argv[1:6])
