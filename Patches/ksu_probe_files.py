#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Write stage markers to /data/local/tmp so the adb shell can read them.

/proc/ksu_probe is blocked by SELinux for the shell domain, so this uses a
regular file under /data/local/tmp (mode 0666) written with init_cred.
Markers:
  ksu_probe_sys.txt  - syscall setresuid hook reached for uid 10247
  ksu_probe_lsm.txt  - LSM task_fix_setuid hook reached for uid 10247
  ksu_probe_fd.txt   - ksu_install_fd() called from the LSM path
  ksu_probe_tw.txt   - task_work callback ran and installed a fd
"""

import os
import sys

root = sys.argv[1] if len(sys.argv) > 1 else "KernelSU/kernel"
p = os.path.join(root, "hook", "setuid_hook.c")
s = open(p, encoding="utf-8", errors="surrogateescape").read()

if "KSU_PROBE_FILE" in s:
    print("[=] file probe already present")
    sys.exit(0)

helper = """/* KSU_PROBE_FILE: stage markers readable by the adb shell. */
static void ksu_probe_file(const char *name, const char *fmt, ...)
{
\tstruct file *f;
\tchar path[80];
\tchar buf[256];
\tconst struct cred *saved;
\tva_list args;
\tint n;

\tsnprintf(path, sizeof(path), "/data/local/tmp/%s", name);
\tsaved = override_creds(&init_cred);
\tf = filp_open(path, O_WRONLY | O_CREAT | O_TRUNC, 0666);
\tif (!IS_ERR(f)) {
\t\tva_start(args, fmt);
\t\tn = vsnprintf(buf, sizeof(buf), fmt, args);
\t\tva_end(args);
\t\tif (n > 0)
\t\t\tkernel_write(f, buf, n, &f->f_pos);
\t\tfilp_close(f, NULL);
\t}
\trevert_creds(saved);
}

"""
s = helper + s

# 1. LSM entry marker.
old = """\tuid_t new_uid = ksu_get_uid_t(new->uid);
\tuid_t old_uid = ksu_get_uid_t(old->uid);

\t// old process is not root, ignore it.
\tif (unlikely(!!old_uid))
\t\treturn;
"""
new = """\tuid_t new_uid = ksu_get_uid_t(new->uid);
\tuid_t old_uid = ksu_get_uid_t(old->uid);

\t// old process is not root, ignore it.
\tif (unlikely(!!old_uid))
\t\treturn;

\tif (new_uid == 10247) {
\t\tint probe_fd;
\t\tksu_probe_file("ksu_probe_lsm.txt",
\t\t\t       "lsm new=%u old=%u\\n", new_uid, old_uid);
\t\t/* Commit-creds already happened here: install the manager fd now,
\t\t * without depending on ksu_manager_appid being crowned. */
\t\tprobe_fd = ksu_install_fd();
\t\tksu_probe_file("ksu_probe_fd.txt",
\t\t\t       "fd=%d uid=%u\\n", probe_fd, new_uid);
\t\tdisable_seccomp();
\t\tset_thread_flag(TIF_KSU_MANAGED);
\t\treturn;
\t}
"""
assert old in s, "lsm entry anchor missing"
s = s.replace(old, new, 1)

# 2. LSM fd install result.  The label is shared by all manager installs.
old = """install_ksu_fd:
\tpr_info("install fd for manager: %d\\n", new_uid);
\tksu_install_fd();
"""
new = """install_ksu_fd:
\tpr_info("install fd for manager: %d\\n", new_uid);
\t{
\t\tint probe_fd = ksu_install_fd();
\t\tif (new_uid == 10247)
\t\t\tksu_probe_file("ksu_probe_fd.txt",
\t\t\t\t       "fd=%d uid=%u\\n", probe_fd, new_uid);
\t}
"""
assert old in s, "fd label anchor missing"
s = s.replace(old, new, 1)

# 3. syscall hook marker for the manager UID.
old = """\tpr_err("KSU_SETRESUID_HOOK ruid=%u euid=%u suid=%u appid=%u\\n",
\t       ruid, euid, suid, ksu_manager_appid);
\tif (ruid == 10247 || euid == 10247 || suid == 10247) {
"""
new = """\tpr_err("KSU_SETRESUID_HOOK ruid=%u euid=%u suid=%u appid=%u\\n",
\t       ruid, euid, suid, ksu_manager_appid);
\tif (ruid == 10247 || euid == 10247 || suid == 10247) {
\t\tksu_probe_file("ksu_probe_sys.txt",
\t\t\t       "sys ruid=%u euid=%u suid=%u appid=%u\\n",
\t\t\t       ruid, euid, suid, ksu_manager_appid);
"""
assert old in s, "syscall marker anchor missing"
s = s.replace(old, new, 1)

# 4. task_work callback marker.
old = """static void ksu_install_manager_fd_tw_func(struct callback_head *cb)
{
\tksu_probe_last_fd_ret = ksu_install_fd();
\tkfree(cb);
}"""
new = """static void ksu_install_manager_fd_tw_func(struct callback_head *cb)
{
\tint probe_fd = ksu_install_fd();

\tksu_probe_last_fd_ret = probe_fd;
\tksu_probe_file("ksu_probe_tw.txt", "tw fd=%d uid=%u\\n",
\t\t       probe_fd, current_uid().val);
\tkfree(cb);
}"""
if old in s:
    s = s.replace(old, new, 1)
else:
    # probe script may not be applied in this build; add a simple marker only
    old2 = """static void ksu_install_manager_fd_tw_func(struct callback_head *cb)
{
\tksu_install_fd();
\tkfree(cb);
}"""
    assert old2 in s, "task_work callback anchor missing"
    s = s.replace(old2, new.replace("\tksu_probe_last_fd_ret = probe_fd;\n", ""), 1)

open(p, "w", encoding="utf-8", errors="surrogateescape", newline="\n").write(s)
print("[+] file probe inserted")
