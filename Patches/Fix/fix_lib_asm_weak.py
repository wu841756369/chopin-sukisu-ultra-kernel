#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Fix duplicate/conflicting symbol binding in arch/arm64/lib asm helpers.

MiCode 4.14 declares the public entry point weak and then re-declares it global
through ENTRY():

    .weak memcpy
ENTRY(__memcpy)
ENTRY(memcpy)

GNU as tolerates the silent weak->global upgrade; LLVM's MCELFStreamer does not:

    /tmp/memcpy-xxxx.s:613:1: error: memcpy changed binding to STB_GLOBAL
    .globl memcpy ; .align 2 ; memcpy:

Nothing in-tree provides a competing strong definition of memcpy/memmove/memset
(lib/string.c is guarded by __HAVE_ARCH_*, which arm64 selects), so the `.weak`
line can be dropped and ENTRY() keeps its normal global binding. Idempotent.
"""
import os
import re
import sys

TARGETS = {
    "arch/arm64/lib/memcpy.S": "memcpy",
    "arch/arm64/lib/memmove.S": "memmove",
    "arch/arm64/lib/memset.S": "memset",
}

MARK = "# [chopin-kernel-susfs] drop .weak %s (binds to global in ENTRY, breaks LLVM MC)"


def main():
    root = sys.argv[1] if len(sys.argv) > 1 else "."
    for rel, sym in TARGETS.items():
        path = os.path.join(root, rel)
        if not os.path.isfile(path):
            print("  [skip] missing: %s" % rel)
            continue
        with open(path, "r", encoding="utf-8", errors="surrogateescape") as f:
            txt = f.read()
        if MARK % sym in txt:
            print("  [ok] already patched: %s" % rel)
            continue

        pat = re.compile(r"^(\s*)\.weak\s+%s\s*$" % re.escape(sym), re.M)
        if not pat.search(txt):
            print("  [skip] no '.weak %s' in %s" % (sym, rel))
            continue
        txt, n = pat.subn(lambda m: "%s%s" % (m.group(1), MARK % sym), txt)
        with open(path, "w", encoding="utf-8", errors="surrogateescape", newline="") as f:
            f.write(txt)
        print("  [fix] %s: %d .weak line(s) neutralised" % (rel, n))


if __name__ == "__main__":
    main()
