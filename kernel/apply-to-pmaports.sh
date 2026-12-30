#!/bin/sh
# Adds the redwood DTS patch and simpledrm to the local
# linux-postmarketos-qcom-sc7280 package in pmbootstrap's pmaports checkout.
# Run again after `pmbootstrap pull` resets pmaports.
set -e
here=$(cd "$(dirname "$0")" && pwd)
K="$(pmbootstrap config aports)/device/community/linux-postmarketos-qcom-sc7280"
cp "$here/0001-arm64-dts-qcom-add-xiaomi-redwood.patch" "$here"/local/*.patch "$K/"
python3 - "$K/APKBUILD" "$here"/local/*.patch <<'PY'
import os, sys
p = sys.argv[1]
s = open(p).read()
patch = "0001-arm64-dts-qcom-add-xiaomi-redwood.patch"
if patch not in s:
    s = s.replace("\t$_config\n", "\t$_config\n\t" + patch + "\n", 1)
anchor = '\tcp "$srcdir/config-$_flavor.$arch" .config\n'
if "DRM_SIMPLEDRM" not in s:
    s = s.replace(anchor, anchor +
        "\t# redwood bring-up: no panel driver yet, use the bootloader framebuffer\n"
        "\tsed -i '/CONFIG_SYSFB_SIMPLEFB/d; /CONFIG_DRM_SIMPLEDRM/d' .config\n"
        "\tprintf 'CONFIG_SYSFB_SIMPLEFB=y\\nCONFIG_DRM_SIMPLEDRM=y\\nCONFIG_DRM_PANEL_XIAOMI_M20_42_0D_0B=m\\nCONFIG_NVMEM_REBOOT_MODE=y\\nCONFIG_NVMEM_SPMI_SDAM=y\\nCONFIG_RC_CORE=m\\nCONFIG_LIRC=y\\nCONFIG_RC_DEVICES=y\\nCONFIG_IR_SPI=m\\nCONFIG_PM_DEBUG=y\\nCONFIG_PM_SLEEP_DEBUG=y\\n' >> .config\n"
        '\tmake ARCH="$_carch" LLVM=1 olddefconfig\n', 1)
# QSEECOM TEE, the Goodix fingerprint sensor and the call microphone fix (local/)
last = patch
for name in map(os.path.basename, sys.argv[2:]):
    if name not in s:
        s = s.replace("\t" + last + "\n", "\t" + last + "\n\t" + name + "\n", 1)
    last = name
if "CONFIG_TEE_QSEECOM" not in s:
    s = s.replace('\tmake ARCH="$_carch" LLVM=1 olddefconfig\n',
        "\tprintf 'CONFIG_TEE_QSEECOM=y\\nCONFIG_INPUT_GOODIX_FP_SPI=y\\n' >> .config\n"
        '\tmake ARCH="$_carch" LLVM=1 olddefconfig\n', 1)
# Bump pkgrel far above upstream so pmbootstrap builds this locally
# instead of installing the prebuilt kernel (which lacks the redwood DTB).
import re
s = re.sub(r"(?m)^pkgrel=\d+$", "pkgrel=101", s)
open(p, "w").write(s)
PY
echo "Patched $K/APKBUILD; now run: pmbootstrap checksum linux-postmarketos-qcom-sc7280"

# The device package: dual-SIM service, speaker level, no kernel flashing.
D="$(pmbootstrap config aports)/device/testing/device-xiaomi-redwood"
mkdir -p "$D"
cp "$here"/../device-xiaomi-redwood/* "$D/"

# ModemManager with the dual-SIM fixes; its pkgrel outranks Alpine's build.
M="$(pmbootstrap config aports)/temp/modemmanager"
mkdir -p "$M"
cp "$here"/../modemmanager/* "$M/"

# libqmi with the WMS Bind Subscription message ModemManager needs for SIM 2.
Q="$(pmbootstrap config aports)/temp/libqmi"
mkdir -p "$Q"
cp "$here"/../libqmi/* "$Q/"
