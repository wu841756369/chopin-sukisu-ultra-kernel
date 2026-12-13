#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Install the KSU driver fd for the manager app without SUSFS SID dependency.

SukiSU-Nova's manager finds the kernel driver by scanning /proc/self/fd for a
`[ksu_driver]` link. On 4.14 the fd is normally installed from the setresuid
hook when zygote spawns the manager process. With SUSFS, that path is gated
behind susfs_zygote_sid / susfs_zygote_next_sid comparisons which can be zero
on vendor SELinux policies, so the manager never gets the fd and reports
"not installed" while the kernel itself is fine.

Two policy-independent triggers are added:
  1. ksu_handle_setresuid(): if the new uid is the tracked manager uid,
     install the fd before any SUSFS SID logic.
  2. ksu_handle_faccessat(): late safety net for an already-running manager
     process (for example restored at boot before boot_completed). The first
     path lookup of that pid installs the fd, then scan_driver_fd sees it.

No hardcoded uid, no diagnostics.
"""
import os
import sys

root = sys.argv[1] if len(sys.argv) > 1 else "device_kernel"


def read(path):
    return open(path, encoding="utf-8", errors="surrogateescape").read()


def write(path, text):
    open(path, "w", encoding="utf-8", errors="surrogateescape", newline="\n").write(text)


# ---------- setuid hook: primary trigger ----------
p = os.path.join(root, "drivers", "kernelsu", "hook", "setuid_hook.c")
text = read(p)

anchor = "int ksu_handle_setresuid(uid_t ruid, uid_t euid, uid_t suid)\n{\n"
if "ksu_manager_fd_bootstrap" in text:
    print("[=] setuid_hook.c already patched")
elif anchor not in text:
    print("!! setuid_hook.c anchor missing")
    sys.exit(1)
else:
    inject = anchor + """\t/* ksu_manager_fd_bootstrap: give the manager its driver fd without
\t * depending on SUSFS zygote SID caching. Only the tracked manager uid
\t * can take this branch. */
\t{
\t\tuid_t __ksu_target = (ruid != (uid_t)-1) ? ruid :
\t\t\t\t\t((euid != (uid_t)-1) ? euid : suid);
\t\tif (__ksu_target != (uid_t)-1 &&
\t\t    ksu_is_manager_appid_valid() && is_uid_manager(__ksu_target)) {
\t\t\tdisable_seccomp();
\t\t\tksu_install_fd();
\t\t\treturn 0;
\t\t}
\t}
"""
    text = text.replace(anchor, inject, 1)
    write(p, text)
    print("[+] setuid_hook.c: manager fd bootstrap inserted")

# ---------- faccessat hook: late safety net ----------
p = os.path.join(root, "drivers", "kernelsu", "feature", "sucompat.c")
text = read(p)

anchor = ("int ksu_handle_faccessat(int *dfd, struct filename **filename_ptr, int *mode, "
          "int *__unused_flags)\n{\n")
if "ksu_manager_fd_try" in text:
    print("[=] sucompat.c already patched")
elif anchor not in text:
    print("!! sucompat.c anchor missing (kernel-filename ABI build required)")
    sys.exit(1)
else:
    inject = ("extern int ksu_install_fd(void);\n\n" + anchor + """\t/* ksu_manager_fd_try: late safety net when the manager process was
\t * started before its uid was tracked. One install per pid. */
\t{
\t\tstatic pid_t __ksu_mgr_pid = -1;
\t\tuid_t __ksu_uid = current_uid().val;
\t\tif (ksu_is_manager_appid_valid() && is_uid_manager(__ksu_uid) &&
\t\t    __ksu_mgr_pid != current->pid) {
\t\t\t__ksu_mgr_pid = current->pid;
\t\t\tksu_install_fd();
\t\t}
\t}
""")
    text = text.replace(anchor, inject, 1)
    write(p, text)
    print("[+] sucompat.c: manager fd late safety net inserted")
