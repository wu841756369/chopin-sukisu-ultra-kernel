#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Keep the post-commit_creds LSM setuid hook alive under SUSFS.

SUSFS builds used to skip LSM task_fix_setuid, leaving only the syscall hook
which runs *before* commit_creds.  The manager fd therefore had to be deferred
with task_work, and on 4.14 that is fragile.  The diagnostic (non-SUSFS) kernel
proves that the LSM hook is the reliable path: it runs after commit_creds, so
current_uid() is already the manager UID when ksu_install_fd() is called.

This patch registers the LSM hook unconditionally and restricts
ksu_handle_setresuid_cred() to the fd/seccomp part when SUSFS is enabled
(SUSFS own syscall hook handles the mount namespace work).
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


# 1. lsm_hooks_list.c: register task_fix_setuid even with SUSFS.
p = os.path.join(root, "hook", "lsm_hooks_list.c")
if os.path.exists(p):
    s = read(p)
    old = """#ifndef CONFIG_KSU_SUSFS
\tLSM_HACK_INIT(task_fix_setuid, ksu_task_fix_setuid);
#endif"""
    new = """\t/* KSU_LSM_SETUID: keep the post-commit_creds setuid hook under SUSFS.
\t * The syscall hook runs before commit_creds; this one runs after it. */
\tLSM_HACK_INIT(task_fix_setuid, ksu_task_fix_setuid);"""
    if "KSU_LSM_SETUID" not in s:
        if old not in s:
            print("[!] lsm_hooks_list.c anchor missing")
            sys.exit(1)
        s = s.replace(old, new, 1)
        write(p, s)
        changed += 1
        print("[+] lsm_hooks_list.c patched")
    else:
        print("[=] lsm_hooks_list.c already patched")

# 2. lsm_hooks_manual.c: call the cred hook even with SUSFS.
p = os.path.join(root, "hook", "lsm_hooks_manual.c")
if os.path.exists(p):
    s = read(p)
    old = """int ksu_task_fix_setuid(struct cred *new, const struct cred *old, int flags)
{
#ifndef CONFIG_KSU_SUSFS
\t// see sys_setresuid
\tif (flags == LSM_SETID_RES)
\t\tksu_handle_setresuid_cred(new, old);
#endif
\treturn 0;
}"""
    new = """int ksu_task_fix_setuid(struct cred *new, const struct cred *old, int flags)
{
\t/* KSU_LSM_SETUID: run after commit_creds, where the manager UID is live. */
\tif (flags == LSM_SETID_RES)
\t\tksu_handle_setresuid_cred(new, old);
\treturn 0;
}"""
    if "KSU_LSM_SETUID" not in s:
        if old not in s:
            print("[!] lsm_hooks_manual.c anchor missing")
            sys.exit(1)
        s = s.replace(old, new, 1)
        write(p, s)
        changed += 1
        print("[+] lsm_hooks_manual.c patched")
    else:
        print("[=] lsm_hooks_manual.c already patched")

# 3. setuid_hook.c: under SUSFS only do fd/seccomp here, not kernel umount.
p = os.path.join(root, "hook", "setuid_hook.c")
s = read(p)
old = """\t// Handle kernel umount
\tksu_handle_umount(new, old);
\treturn;

install_ksu_fd:"""
new = """#ifndef CONFIG_KSU_SUSFS
\t// Handle kernel umount
\tksu_handle_umount(new, old);
#endif
\treturn;

install_ksu_fd:"""
if "KSU_LSM_SETUID_UMOUNT" not in s:
    if old not in s:
        print("[!] setuid_hook.c umount anchor missing")
        sys.exit(1)
    s = s.replace(old, new.replace("#ifndef CONFIG_KSU_SUSFS", "/* KSU_LSM_SETUID_UMOUNT */\n#ifndef CONFIG_KSU_SUSFS"), 1)
    write(p, s)
    changed += 1
    print("[+] setuid_hook.c umount guarded")
else:
    print("[=] setuid_hook.c already patched")

print("[+] ksu_lsm_setuid done, files changed:", changed)
