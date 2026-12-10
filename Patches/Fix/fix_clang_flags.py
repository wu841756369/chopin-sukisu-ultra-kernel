#!/usr/bin/env python3
"""Neutralise clang driver flags that push Xiaomi's 4.14 kernel onto an
external GNU assembler, force clang's integrated assembler, and silence the
-Werror= diagnostics that vendor sources were never written to pass.

1) The vendor Makefile does, inside `ifeq ($(cc-name),clang)`:

       CLANG_FLAGS += -no-integrated-as
       KBUILD_CFLAGS += $(CLANG_FLAGS)
       KBUILD_AFLAGS += $(CLANG_FLAGS)

   With an external assembler, clang hands it the endianness flag `-EL`
   (derived from `-mlittle-endian`), and the aarch64 GNU `as` shipped in
   proton-clang rejects it:

       clang-custom/bin/as: unrecognized option '-EL'

   Every `-c` invocation then fails, which makes *every* kbuild probe that
   compiles a file (`cc-option`, `as-instr`, `try-run`) return empty. The first
   option kbuild tests happens to be `-fstack-protector-strong`, so the build
   dies with the misleading:

       Cannot use CONFIG_CC_STACKPROTECTOR_STRONG: -fstack-protector-strong
       not supported by compiler

2) Pin `-integrated-as` explicitly so every clang invocation assembles
   in-process (no external `as` in the way for the whole tree).

3) Makefile:936-948 promotes several warnings to hard errors via
   `-Werror=<name>`. Those specific promotions are NOT cancelled by a later
   `-Wno-error` (verified on clang 13), so the MTK vendor sources die on
   `mtk_dsi.c: this old-style function definition is not preceded by a
   prototype`. Disable the diagnostics themselves instead.

Idempotent: each step checks its own marker.
"""

import os
import re
import sys

srctree = sys.argv[1] if len(sys.argv) > 1 else os.path.join(
    os.environ.get("GITHUB_WORKSPACE", "."), "device_kernel")
path = os.path.join(srctree, "Makefile")

WARN_MARK = "# [chopin-kernel-susfs] vendor sources never compiled clean under clang-13"
AFLAGS = re.compile(r"^\s*KBUILD_AFLAGS\s*\+=\s*\$\(CLANG_FLAGS\)\s*$")

if not os.path.isfile(path):
    print("fix_clang_flags: Makefile not found at %s" % path)
    sys.exit(1)

text = open(path, encoding="utf-8", errors="replace").read()
lines = text.splitlines(True)

did_drop = "dropped -no-integrated-as" in text
did_force = "KBUILD_CFLAGS += -integrated-as" in text
did_warn = WARN_MARK in text

if did_drop and did_force and did_warn:
    print("fix_clang_flags: already patched")
    sys.exit(0)

DROP = re.compile(r"^(\s*)CLANG_FLAGS\s*\+=\s*-no-integrated-as\s*$")

out = []
dropped = forced = False
for line in lines:
    s = line.rstrip("\n")

    if not did_drop and not dropped and DROP.match(s):
        indent = DROP.match(s).group(1)
        out.append(
            "%s# [chopin-kernel-susfs] dropped -no-integrated-as: external as in\n"
            "%s# proton-clang rejects '-EL', which broke every kbuild cc-option probe.\n"
            % (indent, indent))
        dropped = True
        continue

    out.append(line)

    if not did_force and not forced and AFLAGS.match(s):
        out.append("KBUILD_CFLAGS += -integrated-as\n")
        out.append("KBUILD_AFLAGS += -integrated-as\n")
        forced = True

body = "".join(out)

if not did_warn:
    body += (
        "\n" + WARN_MARK + "\n"
        "# Makefile:936-948 promotes these to -Werror=<name>; a later -Wno-error does\n"
        "# not cancel a per-diagnostic promotion on clang 13, so disable the\n"
        "# diagnostics themselves. Each flag is probed with cc-option: clang rejects\n"
        "# unknown -Wno-* names outright (still fatal via -Werror=unknown-warning-option).\n"
        "KBUILD_CFLAGS += $(call cc-option,-Wno-error)\n"
        "KBUILD_CFLAGS += $(call cc-option,-Wno-strict-prototypes)\n"
        "KBUILD_CFLAGS += $(call cc-option,-Wno-implicit-int)\n"
        "KBUILD_CFLAGS += $(call cc-option,-Wno-incompatible-pointer-types)\n"
        "KBUILD_CFLAGS += $(call cc-option,-Wno-unused-but-set-variable)\n"
    )

open(path, "w", encoding="utf-8", newline="\n").write(body)

if not did_drop and not dropped:
    print("fix_clang_flags: no '-no-integrated-as' line found (continuing)")
if not did_force and not forced:
    print("fix_clang_flags: KBUILD_AFLAGS += $(CLANG_FLAGS) not found (continuing)")
print("fix_clang_flags: dropped=%s forced-integrated-as=%s warn-flags=%s"
      % (did_drop or dropped, did_force or forced, True))
