#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Give the manager its driver fd from do_sys_open().

Every previous attempt tried to install the fd at the moment zygote changes
the uid (syscall hook / LSM hook / task_work).  That depends on hook timing,
LSM slot layout and creds state, and on this 4.14 SUSFS build none of those
ever produced a visible fd.

This instead installs the fd the first time the manager process itself opens
a file.  By then the process is already running as uid 10247, it is in its
own context (not zygote's), and do_sys_open() is a plain sleepable syscall
path, so ksu_install_fd() can allocate freely.
"""

import os
import sys

root = sys.argv[1] if len(sys.argv) > 1 else "."
p = os.path.join(root, "fs", "open.c")
s = open(p, encoding="utf-8", errors="surrogateescape").read()

if "KSU_MANAGER_FD_ON_OPEN" in s:
    print("[=] open.c already patched")
    sys.exit(0)

helper = '''#include "internal.h"

#ifdef CONFIG_KSU
extern int ksu_install_fd(void);
extern void disable_seccomp(void);
extern struct cred init_cred;

#ifndef TIF_KSU_MANAGED
#define TIF_KSU_MANAGED 60
#endif

/* KSU_MANAGER_FD_ON_OPEN: hand the driver fd to the manager app the first
 * time it opens a file while already running under its own uid. */
static int ksu_fd_tgid = -1;

static void ksu_manager_fd_on_open(void)
{
\tstruct file *f;
\tchar path[64];
\tchar buf[128];
\tconst struct cred *saved;
\tint n, ret, uid;

\tif (current_uid().val != 10247 && current_euid().val != 10247)
\t\treturn;
\tif (ksu_fd_tgid == current->tgid)
\t\treturn;

\tret = ksu_install_fd();
\tuid = current_uid().val;
\tdisable_seccomp();
\tset_thread_flag(TIF_KSU_MANAGED);
\tksu_fd_tgid = current->tgid;

\tsnprintf(path, sizeof(path), "/data/local/tmp/ksu_probe_open.txt");
\tsaved = override_creds(&init_cred);
\tf = filp_open(path, O_WRONLY | O_CREAT | O_TRUNC, 0666);
\tif (!IS_ERR(f)) {
\t\tn = snprintf(buf, sizeof(buf), "fd=%d uid=%d euid=%d pid=%d\\n",
\t\t\t     ret, uid, current_euid().val, current->pid);
\t\tif (n > 0)
\t\t\tkernel_write(f, buf, n, &f->f_pos);
\t\tfilp_close(f, NULL);
\t}
\trevert_creds(saved);
}
#endif
'''

old = '#include "internal.h"\n'
assert old in s, "internal.h anchor missing"
s = s.replace(old, helper, 1)

anchor = """long do_sys_open(int dfd, const char __user *filename, int flags, umode_t mode)
{
\tstruct open_flags op;
"""
new = """long do_sys_open(int dfd, const char __user *filename, int flags, umode_t mode)
{
\tstruct open_flags op;
#ifdef CONFIG_KSU
\tksu_manager_fd_on_open();
#endif
"""
assert anchor in s, "do_sys_open anchor missing"
s = s.replace(anchor, new, 1)

open(p, "w", encoding="utf-8", errors="surrogateescape", newline="\n").write(s)
print("[+] manager fd on open installed")
