#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Fix clang integrated-assembler incompatibility in arch/arm64/kernel/vdso/gettimeofday.S

clang IAS rejects the GNU-as-only syntax:
    .macro clock_gettime_return, shift=0      (comma before first param + default value)
and the call sites that use keyword syntax:
    clock_gettime_return, shift=1

GNU as accepts both; clang IAS reports:
    error: too many positional arguments

Rewrite to plain positional form, which both assemblers accept:
    .macro clock_gettime_return shift
    clock_gettime_return 1
    clock_gettime_return 0
"""
import os
import re
import sys

CANDIDATES = [
    "arch/arm64/kernel/vdso/gettimeofday.S",
]

MACRO = "clock_gettime_return"


def fix_text(txt):
    changed = []
    out_lines = []
    for line in txt.split("\n"):
        stripped = line.lstrip()

        # 1) macro definition: drop the comma and the default value
        if stripped.startswith(".macro") and MACRO in stripped:
            new = re.sub(
                r"\.macro\s+" + MACRO + r"\s*,\s*shift\s*=\s*\d+",
                ".macro\t" + MACRO + " shift",
                line,
            )
            if new != line:
                changed.append("macro-def")
                line = new
            out_lines.append(line)
            continue

        # 2) keyword-style call sites: foo, shift=1  ->  foo 1
        if MACRO in line and not stripped.startswith("#"):
            new = re.sub(
                r"\b" + MACRO + r"\s*,\s*shift\s*=\s*(\d+)",
                MACRO + r" \1",
                line,
            )
            # 3) bare call sites that relied on the default: foo -> foo 0
            new = re.sub(
                r"\b" + MACRO + r"\s*$",
                MACRO + " 0",
                new,
            )
            if new != line:
                changed.append("call-site")
                line = new
        out_lines.append(line)

    return "\n".join(out_lines), changed


def main():
    root = sys.argv[1] if len(sys.argv) > 1 else "."
    total = 0
    for rel in CANDIDATES:
        path = os.path.join(root, rel)
        if not os.path.isfile(path):
            print("  [skip] missing: %s" % rel)
            continue
        with open(path, "r", encoding="utf-8", errors="surrogateescape") as f:
            txt = f.read()
        new, changed = fix_text(txt)
        if new == txt:
            print("  [ok] already fixed: %s" % rel)
            continue
        with open(path, "w", encoding="utf-8", errors="surrogateescape", newline="") as f:
            f.write(new)
        total += len(changed)
        print("  [fix] %s  (%d edits: %s)" % (rel, len(changed), ",".join(sorted(set(changed)))))

    # verify
    for rel in CANDIDATES:
        path = os.path.join(root, rel)
        if not os.path.isfile(path):
            continue
        with open(path, "r", encoding="utf-8", errors="surrogateescape") as f:
            txt = f.read()
        bad = []
        if re.search(r"\.macro\s+" + MACRO + r"\s*,", txt):
            bad.append("macro-def still has comma")
        if re.search(MACRO + r"\s*,\s*shift\s*=", txt):
            bad.append("call site still keyword-style")
        print("  [verify] %s -> %s" % (rel, "CLEAN" if not bad else "STILL BAD: " + "; ".join(bad)))

    print("=== vdso-asm fix done (%d edits) ===" % total)


if __name__ == "__main__":
    main()
