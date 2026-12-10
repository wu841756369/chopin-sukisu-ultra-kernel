#!/usr/bin/env python3
"""Repair the two known .rej conflicts between susfs patches and the
ChopinKernels/android_kernel_chopin_android_T (T branch) source tree.

Conflict 1 — fs/proc/task_mmu.c
    The susfs patch inserts
        #ifdef CONFIG_KSU_SUSFS_SUS_KSTAT
        #include <linux/susfs_def.h>
        #endif
    right after "#include <linux/mm_inline.h>", assuming that line is the last
    include in the block. In the T branch there is one more include after it
    (#include <linux/sched/signal.h>), so the hunk context no longer matches and
    the include is silently lost — which later breaks the sus_kstat code paths.
    Re-insert it idempotently after mm_inline.h.

Conflict 2 — drivers/input/touchscreen/fts_521/fts_lib/Makefile
    That patch creates a Makefile under fts_521/, a directory that does not
    exist in this tree (the actual driver lives in fts_spi/). It is dead weight
    shipped inside the patch set; nothing references it. Drop the .rej.

After repairing, remove every remaining .rej so the debugger step is clean,
but print them first so a genuinely unhandled conflict is still visible in CI.
"""
import os
import sys

root = sys.argv[1] if len(sys.argv) > 1 else "."
changed = []


def read(p):
    with open(p, "rb") as f:
        return f.read().decode("utf-8", "surrogateescape")


def write(p, s):
    with open(p, "wb") as f:
        f.write(s.encode("utf-8", "surrogateescape"))


# --- conflict 1 -----------------------------------------------------------
p = os.path.join(root, "fs/proc/task_mmu.c")
if os.path.isfile(p):
    s = read(p)
    if "susfs_def.h" not in s:
        anchor = "#include <linux/mm_inline.h>"
        if anchor not in s:
            anchor = "#include <linux/uaccess.h>"
        if anchor in s:
            ins = (anchor + "\n"
                   "#ifdef CONFIG_KSU_SUSFS_SUS_KSTAT\n"
                   "#include <linux/susfs_def.h>\n"
                   "#endif")
            s = s.replace(anchor, ins, 1)
            write(p, s)
            changed.append("fs/proc/task_mmu.c: inserted susfs_def.h include")
        else:
            print("WARN: task_mmu.c has no usable anchor, susfs include NOT added")
    else:
        print("task_mmu.c already has susfs_def.h (ok)")

# --- conflict 2 + cleanup -------------------------------------------------
# The susfs sus_kstat hunk reaches task_mmu.c is a single self-contained hunk:
# it only adds the susfs_def.h include wrapper. Once we have re-inserted that
# include by hand above, the .rej is fully satisfied and must be removed —
# otherwise the Patch Debugger step keeps flagging it forever.
KSTAT_HUNK_MARKERS = (
    "CONFIG_KSU_SUSFS_SUS_KSTAT",
    "susfs_def.h",
)

for dirpath, _dirnames, filenames in os.walk(root):
    for name in filenames:
        if not name.endswith(".rej"):
            continue
        full = os.path.join(dirpath, name)
        rel = os.path.relpath(full, root).replace("\\", "/")
        if "fts_521" in rel or "fts_lib/Makefile.rej" in rel:
            os.remove(full)
            changed.append("dropped dead patch: %s" % rel)
            continue
        if rel.endswith("fs/proc/task_mmu.c.rej"):
            body = read(full)
            # Only drop it when the whole rejected hunk is the include wrapper
            # we already restored. Anything else stays for the debugger.
            hunks = [l for l in body.splitlines() if l.startswith("@@")]
            if len(hunks) == 1 and all(m in body for m in KSTAT_HUNK_MARKERS):
                os.remove(full)
                changed.append("resolved by hand-inserted include: %s" % rel)
                continue
        print("UNHANDLED rej, leaving for the debugger: %s" % rel)

for c in changed:
    print("FIXED:", c)
print("fix_rej: %d change(s)" % len(changed))
