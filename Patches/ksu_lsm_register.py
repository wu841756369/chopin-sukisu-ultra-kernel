#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Register task_fix_setuid by appending to security_hook_heads directly.

The stock SukiSU slot hack replaces the function pointer inside an existing
security_hook_list node.  On this 4.14 SUSFS build that replacement does not
take effect, so the post-commit_creds setuid hook never runs and the manager
fd is never installed.  Appending a normal security_hook_list node is the same
thing security_add_hooks() does at boot and does not depend on slot layout.
"""

import os
import sys

root = sys.argv[1] if len(sys.argv) > 1 else "KernelSU/kernel"
changed = 0


def read(p):
    with open(p, encoding="utf-8", errors="surrogateescape") as f:
        return f.read()


def write(p, s):
    with open(p, "w", encoding="utf-8", errors="surrogateescape", newline="\n") as f:
        f.write(s)


for fname in ("hook/lsm_hooks_list.c", "hook/lsm_hooks_manual.c"):
    p = os.path.join(root, fname)
    if not os.path.exists(p):
        continue
    s = read(p)
    if "KSU_LSM_DIRECT_REGISTER" in s:
        print("[=] %s already direct-registered" % fname)
        continue

    # Make the chained original optional: if the slot hack did not capture it,
    # do not call a NULL pointer.
    s = s.replace(
        "\treturn task_fix_setuid_fn(new, old, flags);",
        "\tif (task_fix_setuid_fn)\n\t\treturn task_fix_setuid_fn(new, old, flags);\n\treturn 0;",
        1,
    )

    if fname.endswith("lsm_hooks_list.c"):
        old = """\t/* KSU_LSM_SETUID: keep the post-commit_creds setuid hook under SUSFS.
\t * The syscall hook runs before commit_creds; this one runs after it. */
\tLSM_HACK_INIT(task_fix_setuid, ksu_task_fix_setuid);
"""
        new = """\t/* KSU_LSM_DIRECT_REGISTER: append a real hook node instead of
\t * patching an existing slot; the slot layout differs on this kernel. */
\tksu_register_task_fix_setuid();
"""
        if old not in s:
            # tolerate the unpatched original registration
            old = """\tLSM_HACK_INIT(task_fix_setuid, ksu_task_fix_setuid);
"""
        if old not in s:
            print("[!] %s registration anchor missing" % fname)
            sys.exit(1)
        s = s.replace(old, new, 1)

        # static hook node + ro-safe list append after the hook definition
        anchor = """\tif (task_fix_setuid_fn)
\t\treturn task_fix_setuid_fn(new, old, flags);
\treturn 0;
}
"""
        node = anchor + """static struct security_hook_list ksu_task_fix_setuid_hook = {
\t.hook.task_fix_setuid = ksu_task_fix_setuid,
\t.lsm = "ksu",
};

static void ksu_register_task_fix_setuid(void)
{
\tstruct list_head *head = &security_hook_heads.task_fix_setuid;
\tstruct list_head *prev = head->prev;

\tksu_task_fix_setuid_hook.list.next = head;
\tksu_task_fix_setuid_hook.list.prev = prev;
\tpatch_ro_slot((uintptr_t)&prev->next,
\t\t      (uintptr_t)&ksu_task_fix_setuid_hook.list);
\tpatch_ro_slot((uintptr_t)&head->prev,
\t\t      (uintptr_t)&ksu_task_fix_setuid_hook.list);
\tpr_info("KSU_LSM_DIRECT_REGISTER: task_fix_setuid appended\\n");
}
"""
        if "struct security_hook_list ksu_task_fix_setuid_hook" not in s:
            if anchor not in s:
                print("[!] %s node anchor missing" % fname)
                sys.exit(1)
            s = s.replace(anchor, node, 1)

    else:
        # manual file: add a hook node and register it in its init
        if "extern struct security_hook_heads security_hook_heads;" not in s:
            s = "extern struct security_hook_heads security_hook_heads;\n" + s
        old = """static void __init ksu_lsm_hook_init(void)
{
\tpr_info("%s: Automated LSM hooking disabled. Make sure manual security hooks are implemented!\\n", __func__);
}"""
        new = """static struct security_hook_list ksu_task_fix_setuid_hook = {
\t.hook.task_fix_setuid = ksu_task_fix_setuid,
\t.lsm = "ksu",
};

static void ksu_register_task_fix_setuid(void)
{
\tstruct list_head *head = &security_hook_heads.task_fix_setuid;
\tstruct list_head *prev = head->prev;

\tksu_task_fix_setuid_hook.list.next = head;
\tksu_task_fix_setuid_hook.list.prev = prev;
\tpatch_ro_slot((uintptr_t)&prev->next,
\t\t      (uintptr_t)&ksu_task_fix_setuid_hook.list);
\tpatch_ro_slot((uintptr_t)&head->prev,
\t\t      (uintptr_t)&ksu_task_fix_setuid_hook.list);
\tpr_info("KSU_LSM_DIRECT_REGISTER: manual task_fix_setuid appended\\n");
}

static void __init ksu_lsm_hook_init(void)
{
\t/* KSU_LSM_DIRECT_REGISTER */
\tksu_register_task_fix_setuid();
}"""
        if old not in s:
            print("[!] %s init anchor missing" % fname)
            sys.exit(1)
        s = s.replace(old, new, 1)

    write(p, s)
    changed += 1
    print("[+] %s direct-registered" % fname)

print("[+] ksu_lsm_register done, files changed:", changed)
