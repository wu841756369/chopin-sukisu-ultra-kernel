#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Finish applying susfs4ksu's KernelSU integration patch (10_enable_susfs_for_ksu).

On tiann/KernelSU v0.9.5 every hunk of that patch applies except
`kernel/selinux/selinux.c` hunk #7: the patch was cut against a tree whose
devpts context string is

    #define DEVPTS_DOMAIN "u:object_r:ksu_file:s0"

while v0.9.5 has

    #define DEVPTS_DOMAIN "u:object_r:devpts:s0"

so the trailing context does not match and the whole SUSFS sid block (the
susfs_set_sid / susfs_is_sid_equal / susfs_*_sid helpers that sucompat and
setuid_hook call into) is left in a .rej file.

The rejected hunk is a self-contained `#ifdef CONFIG_KSU_SUSFS ... #endif`
block, so we can splice its added lines back in front of the DEVPTS_DOMAIN
definition. Idempotent, and it removes the .rej so later steps do not trip
over it.
"""
import os
import sys

REL = "KernelSU/kernel/selinux/selinux.c"
ANCHOR = "#define DEVPTS_DOMAIN"
MARK = "/* [chopin-kernel-susfs] susfs sid helpers, spliced from selinux.c.rej */"


def main():
    root = sys.argv[1] if len(sys.argv) > 1 else "."
    path = os.path.join(root, REL)
    if not os.path.isfile(path):
        print("  [skip] %s not found" % REL)
        return

    txt = open(path, encoding="utf-8", errors="surrogateescape").read()
    if "susfs_is_current_ksu_domain" in txt:
        print("  [ok] susfs sid helpers already present")
        if os.path.isfile(path + ".rej"):
            os.remove(path + ".rej")
            print("  [-] removed stale selinux.c.rej")
        return

    rej = path + ".rej"
    if not os.path.isfile(rej):
        print("  [!] no .rej and no helpers: integration patch may not have applied")
        return

    added = []
    for line in open(rej, encoding="utf-8", errors="surrogateescape").read().splitlines():
        if line.startswith("+++") or line.startswith("---") or line.startswith("@@"):
            continue
        if line.startswith("+"):
            added.append(line[1:])

    # keep only the CONFIG_KSU_SUSFS block
    try:
        start = added.index("#ifdef CONFIG_KSU_SUSFS")
    except ValueError:
        print("  [!] no '#ifdef CONFIG_KSU_SUSFS' in reject, refusing to splice")
        return
    block = added[start:]
    while block and not block[-1].strip():
        block.pop()

    lines = txt.split("\n")
    idx = None
    for i, l in enumerate(lines):
        if l.lstrip().startswith(ANCHOR):
            idx = i
            break
    if idx is None:
        print("  [!] anchor '%s' not found" % ANCHOR)
        return

    payload = [MARK] + block + [""]
    lines[idx:idx] = payload
    open(path, "w", encoding="utf-8", errors="surrogateescape", newline="").write("\n".join(lines))
    os.remove(rej)
    print("  [fix] %s: spliced %d lines of susfs sid helpers, .rej removed" % (REL, len(block)))


if __name__ == "__main__":
    main()
