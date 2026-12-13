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
import re
import sys

root = sys.argv[1] if len(sys.argv) > 1 else "."

p = os.path.join(root, "drivers", "kernelsu", "feature", "sucompat.c")
s = open(p, encoding="utf-8", errors="surrogateescape").read()

if "KSU_EXEC_FD_TASK_WORK" in s:
    print("[=] sucompat.c already patched")
    sys.exit(0)

# Locate the function by name, not by exact whitespace.
m = re.search(r"int\s+ksu_handle_execveat_sucompat\s*\(", s)
if not m:
    print("!! sucompat.c exec helper anchor missing")
    sys.exit(1)
fn_start = m.start()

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

"""
s = s[:fn_start] + helper + s[fn_start:]

# Insert the ksud check after ksu_handle_execveat_init() succeeds, before the
# su-path allowlist gate. Match the actual call/return block with regex so
# tabs vs spaces do not matter.
body_start = fn_start + len(helper)
body = s[body_start:]
dm = re.search(r"\tif \(!ksu_handle_execveat_init\(.*?\)\n\t\treturn -EINVAL;\n", body, re.S)
if not dm:
    print("!! sucompat.c exec call anchor missing")
    sys.exit(1)

insert_at = body_start + dm.end()
call_new = """\t/* KSU_EXEC_FD_TASK_WORK: authorized processes execing ksud get the
\t * driver fd from task_work after exec, not from the blocked syscall. */
\tif (!memcmp(filename->name, ksud_path, sizeof(ksud_path))) {
\t\tif (ksu_manager_uid_authorized(current_uid().val) ||
\t\t    __ksu_is_allow_uid_for_current(current_uid().val))
\t\t\tksu_schedule_exec_fd_tw();
\t\treturn 0;
\t}

"""
s = s[:insert_at] + call_new + s[insert_at:]

# Also cover the su -> ksud rewrite path: the process execs `su`, the hook
# rewrites the filename to /data/adb/ksud. Schedule the same task_work here.
su_anchor = '\tpr_info("ksu_handle_execveat_sucompat: su->ksud!\\n");'
if su_anchor in s:
    s = s.replace(
        su_anchor,
        "\tksu_schedule_exec_fd_tw();\n" + su_anchor,
        1,
    )
    print("[+] sucompat.c: su->ksud task_work fd installed")
else:
    print("[!] su->ksud anchor not found, direct ksud path only")

open(p, "w", encoding="utf-8", errors="surrogateescape", newline="\n").write(s)
print("[+] sucompat.c: ksud exec task_work fd installed")
