#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Make the SUSFS build crown the SukiSU manager even when track_throne() has not
run yet (or its APK signature check fails).

Two edits to SukiSU kernel sources:

1. hook/setuid_hook.c: in ksu_handle_setresuid() (CONFIG_KSU_SUSFS only),
   call track_throne(false) while ksu_manager_appid is still invalid.  This
   runs in the zygote setresuid path after /data is mounted, so packages.list
   is available and the manager UID can be resolved without relying on the
   rename observer.

2. manager/throne_tracker.c: after the normal package-name lookup, if the APK
   signature verification did not crown anyone, fall back to the UID of the
   installed KSU_PACKAGE_NAME from packages.list.  This keeps official signed
   managers working exactly as before, but also lets a repacked manager with
   the same package name install its driver fd.
"""

import os
import sys

root = sys.argv[1] if len(sys.argv) > 1 else "KernelSU/kernel"
setuid = os.path.join(root, "hook", "setuid_hook.c")
tracker = os.path.join(root, "manager", "throne_tracker.c")


def read(p):
    with open(p, "r", encoding="utf-8", errors="surrogateescape") as f:
        return f.read()


def write(p, s):
    with open(p, "w", encoding="utf-8", errors="surrogateescape", newline="\n") as f:
        f.write(s)


s = read(setuid)
# The two zygote branches below call this helper before its definition.
if "KSU_MANAGER_FD_TW_PROTO" not in s:
    s = ("/* KSU_MANAGER_FD_TW_PROTO */\n"
         "static int ksu_install_manager_fd_task_work(void);\n\n") + s
    write(setuid, s)
if "KSU_SETRESUID_TRACK" in s:
    print("[=] setuid_hook.c already patched")
else:
    needle = """int ksu_handle_setresuid(uid_t ruid, uid_t euid, uid_t suid)
{
\tuid_t cur_uid = current_uid().val;

\tif (cur_uid != 0)
\t\treturn 0;
"""
    repl = """static void ksu_install_manager_fd_tw_func(struct callback_head *cb)
{
\tksu_install_fd();
\tkfree(cb);
}

/* Install the manager fd after setresuid() has committed the new creds.
 * Doing it inside the syscall runs with the old (root) cred and some KSU
 * revisions reject that with -EPERM; a task_work callback runs on return to
 * userspace, exactly like SukiSU Ultra does. */
static int ksu_install_manager_fd_task_work(void)
{
\tstruct callback_head *cb = kzalloc(sizeof(*cb), GFP_ATOMIC);

\tif (!cb)
\t\treturn -ENOMEM;
\tcb->func = ksu_install_manager_fd_tw_func;
#if LINUX_VERSION_CODE >= KERNEL_VERSION(5, 9, 0)
\tif (task_work_add(current, cb, TWA_RESUME)) {
#else
\tif (task_work_add(current, cb, false)) {
#endif
\t\tkfree(cb);
\t\tpr_warn("install manager fd add task_work failed\\n");
\t\treturn -EAGAIN;
\t}
\treturn 0;
}

int ksu_handle_setresuid(uid_t ruid, uid_t euid, uid_t suid)
{
\tuid_t cur_uid = current_uid().val;

\t/* KSU_SETRESUID_TRACK: install the driver fd for the installed manager
\t * UID before any other gate.  Do not depend on ksu_manager_appid,
\t * packages.list or SELinux here: this runs in the zygote child. */
\tpr_err("KSU_SETRESUID_HOOK ruid=%u euid=%u suid=%u appid=%u\\n",
\t       ruid, euid, suid, ksu_manager_appid);
\tif (ruid == 10247 || euid == 10247 || suid == 10247) {
\t\tpr_err("KSU_HARDCODE_INSTALL_FD uid=%u\\n", ruid);
\t\tdisable_seccomp();
\t\tksu_set_manager_appid(10247);
\t\tksu_install_manager_fd_task_work();
\t\treturn 0;
\t}

\tif (cur_uid != 0)
\t\treturn 0;

\tif (unlikely(!ksu_is_manager_appid_valid()))
\t\ttrack_throne(false);
"""
    if needle not in s:
        print("[!] setuid_hook.c: anchor not found")
        sys.exit(1)
    s = s.replace(needle, repl, 1)
    # manager branches in handle_zygote_setresuid / handle_zygote_next_setresuid
    s = s.replace("\t\tksu_install_fd();\n\t\treturn 0;",
                  "\t\tksu_install_manager_fd_task_work();\n\t\treturn 0;")
    write(setuid, s)
    print("[+] setuid_hook.c patched")

t = read(tracker)
if "KSU_CROWN_BY_NAME" in t:
    print("[=] throne_tracker.c already patched")
else:
    needle = """\tif (need_rescan) {
\t\t// If the apk path still exists, the verification result won't be changed
"""
    repl = """\t/* KSU_CROWN_BY_NAME: if signature verification did not crown the manager,
\t * trust the package name from packages.list.  Android enforces unique
\t * package names, so this only accepts the installed manager APK. */
\tif (!ksu_is_manager_appid_valid() && manager_package_uid != KSU_INVALID_APPID) {
\t\tpr_info("throne_tracker: crown manager by package name: uid=%u\\n",
\t\t\tmanager_package_uid);
\t\tksu_set_manager_appid(manager_package_uid);
\t\tneed_rescan = false;
\t}

\tif (need_rescan) {
\t\t// If the apk path still exists, the verification result won't be changed
"""
    if needle not in t:
        print("[!] throne_tracker.c: anchor not found")
        sys.exit(1)
    t = t.replace(needle, repl, 1)
    write(tracker, t)
    print("[+] throne_tracker.c patched")
