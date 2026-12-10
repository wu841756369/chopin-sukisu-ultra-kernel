#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Stop kbuild from building device trees.

MiCode's `chopin-r-oss` drop does not ship the per-project vendor dts folder
(`arch/arm64/boot/dts/mediatek/k6893v1_64/`), yet
`xiaomi-mt6893-common.dtsi` does:

    #include "k6893v1_64/cust.dtsi"

so `make dtbs` dies with a hard fatal error and takes the whole build with it.

The DTB is not ours to rebuild anyway: the stock `boot.img` for chopin carries a
pure `Image.gz` with no appended FDT (verified: no 0xd00dfeed magic anywhere in
the decompressed Image), and the single ares FDT lives in the `dtbo` partition,
which we never touch. The board file is device configuration, not kernel code,
so we only need `Image.gz`.

arch/arm64/Makefile has:

    KBUILD_DTBS := dtbs
    all: Image.gz $(KBUILD_DTBS) $(subst $",,$(CONFIG_BUILD_ARM64_APPENDED_KERNEL_IMAGE_NAME))

and `CONFIG_BUILD_ARM64_APPENDED_KERNEL_IMAGE_NAME="Image.gz-dtb"` is set in the
device defconfig, so both terms drag dtbs in. Reduce the default target to
Image.gz. Idempotent.
"""
import os
import re
import sys

srctree = sys.argv[1] if len(sys.argv) > 1 else os.path.join(
    os.environ.get("GITHUB_WORKSPACE", "."), "device_kernel")
path = os.path.join(srctree, "arch/arm64/Makefile")

MARK = "# [chopin-kernel-susfs] dtbs disabled: vendor dts folder missing; DTB lives in dtbo"

if not os.path.isfile(path):
    print("fix_build_target: %s not found" % path)
    sys.exit(0)

txt = open(path, encoding="utf-8", errors="replace").read()
if MARK in txt:
    print("fix_build_target: already patched")
    sys.exit(0)

pat = re.compile(r"^all:\s*Image\.gz.*$", re.M)
m = pat.search(txt)
if not m:
    print("fix_build_target: 'all: Image.gz ...' line not found (continuing)")
    sys.exit(0)

repl = "%s\nall:\tImage.gz" % MARK
txt = txt[:m.start()] + repl + txt[m.end():]
open(path, "w", encoding="utf-8", newline="\n").write(txt)
print("fix_build_target: all: -> Image.gz only (%s)" % m.group(0).strip())
