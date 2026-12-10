#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Drop duplicate object listings that GNU ld tolerates but ld.lld rejects.

drivers/media/platform/mtk-vcu/Makefile:

    mtk-vcu-y += mtk_vcu.o \\
            mtk_vcodec_mem.o \\
    obj-$(CONFIG_VIDEO_MEDIATEK_VCU) += mtk-vcu.o mtk_vcodec_mem.o

mtk_vcodec_mem.o is both a member of the composite module mtk-vcu.o and a
standalone object of the same directory, so built-in.a carries two copies of it
and the final link fails:

    ld.lld: error: duplicate symbol: mtk_vcu_mem_init
    >>> defined at mtk_vcodec_mem.c:24 ... in archive built-in.o
    >>> defined at mtk_vcodec_mem.c:24 ... in archive built-in.o

BFD ld silently keeps the first copy, which is why the stock toolchain never
noticed. Keep the composite member (it is the one that ends up in vmlinux) and
drop the standalone listing. Idempotent.
"""
import os
import re
import sys

REL = "drivers/media/platform/mtk-vcu/Makefile"
MARK = "# [chopin-kernel-susfs] mtk_vcodec_mem.o already comes from mtk-vcu-y"


def main():
    root = sys.argv[1] if len(sys.argv) > 1 else "."
    path = os.path.join(root, REL)
    if not os.path.isfile(path):
        print("  [skip] %s not found" % REL)
        return
    txt = open(path, encoding="utf-8", errors="surrogateescape").read()
    if MARK in txt:
        print("  [ok] already patched")
        return

    pat = re.compile(r"^(obj-\$\(CONFIG_VIDEO_MEDIATEK_VCU\)\s*\+=\s*)mtk-vcu\.o\s+mtk_vcodec_mem\.o\s*$", re.M)
    new, n = pat.subn(lambda m: m.group(1) + "mtk-vcu.o\n" + MARK, txt)
    if n == 0:
        print("  [!] expected obj- line not found in %s" % REL)
        return
    open(path, "w", encoding="utf-8", errors="surrogateescape", newline="").write(new)
    print("  [fix] %s: duplicate mtk_vcodec_mem.o listing removed (%d site)" % (REL, n))


if __name__ == "__main__":
    main()
