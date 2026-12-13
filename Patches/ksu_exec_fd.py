#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Install the KSU driver fd into ksud after execve, bypassing seccomp.

On 4.14, SukiSU's seccomp allow-cache cannot grant the `install` syscall:
`filter->cache.allow_native` only exists in 5.9+ and seccomp_run_filters() on
4.14 never reads it. So when ksud starts, its install ioctl/prctl path is
blocked and it never sees [ksu_driver].

This patch schedules a task_work callback when an authorized process execs
/data/adb/ksud. The callback runs on the return-to-user path after exec has
installed the new program; at that point we can call ksu_install_fd() in
kernel context, so the new [ksu_driver] fd is not subject to seccomp and is
already in ksud's fd table. ksud then finds it via /proc/self/fd and never
needs the blocked install syscall.
"""
import os
import sys

root = sys.argv[1] if len(sys.argv) > 1 else "."

p = os.path.join(root, "drivers", "kernelsu", "feature", "sucompat.c")
s = open(p, encoding="utf-8", errors="surrogateescape").read()

if "KSU_EXEC_FD_TASK_WORK" in s:
    print("[=] sucompat.c already patched")
    sys.exit(0)

helper_anchor = """int ksu_handle_execveat_sucompat(int *fd, struct filename **filename_ptr,
			 void *argv_user, void *envp_user, int *flags)
{
"""
if helper_anchor not in s:
    print("!! sucompat.c exec helper anchor missing")
    sys.exit(1)

helper = """/* KSU_EXEC_FD_TASK_WORK: install [ksu_driver] after exec completes. */
extern bool ksu_manager_uid_authorized(uid_t uid);
extern int ksu_install_fd(void);

static void ksu_exec_fd_tw_func(struct callback_head *cb)
{
\tksu_install_fd();
\tkfree(cb);
}

static void ksu_schedule_exec_fd_tw(void)
{
\tstruct callback_head *cb = kzalloc(sizeof(*cb), GFP_ATOMIC);

\tif (!cb)
\t\treturn;
\tcb->func = ksu_exec_fd_tw_func;
\tif (task_work_add(current, cb, true))
\t\tkfree(cb);
}

""" + helper_anchor
s = s.replace(helper_anchor, helper, 1)

# In ksu_handle_execveat_sucompat: handle a direct exec of /data/adb/ksud
# before the normal su-path allowlist gate.
call_anchor = """\tif (!ksu_handle_execveat_init(filename, (struct user_arg_ptr *)argv_user,
\t\t\t\t\t(struct user_arg_ptr *)envp_user))
\t\treturn -EINVAL;

\tif (likely(!__ksu_is_allow_uid_for_current(current_uid().val)))
\t\treturn -EINVAL;
"""
if call_anchor not in s:
    print("!! sucompat.c exec call anchor missing")
    sys.exit(1)

call_new = """\tif (!ksu_handle_execveat_init(filename, (struct user_arg_ptr *)argv_user,
\t\t\t\t\t(struct user_arg_ptr *)envp_user))
\t\treturn -EINVAL;

\t/* KSU_EXEC_FD_TASK_WORK: authorized processes execing ksud get the
\t * driver fd from task_work after exec, not from the blocked syscall. */
\tif (!memcmp(filename->name, ksud_path, sizeof(ksud_path))) {
\t\tif (ksu_manager_uid_authorized(current_uid().val) ||
\t\t    __ksu_is_allow_uid_for_current(current_uid().val))
\t\t\tksu_schedule_exec_fd_tw();
\t\treturn 0;
\t}

\tif (likely(!__ksu_is_allow_uid_for_current(current_uid().val)))
\t\treturn -EINVAL;
"""
s = s.replace(call_anchor, call_new, 1)
open(p, "w", encoding="utf-8", errors="surrogateescape", newline="\n").write(s)
print("[+] sucompat.c: ksud exec task_work fd installed")
