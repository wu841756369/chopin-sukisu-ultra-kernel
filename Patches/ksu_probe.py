#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Add a world-readable /proc/ksu_probe counter to the SUSFS setuid hook."""
import os
import sys

root = sys.argv[1] if len(sys.argv) > 1 else "KernelSU/kernel"
p = os.path.join(root, "hook", "setuid_hook.c")
s = open(p, encoding="utf-8", errors="surrogateescape").read()

if "ksu_probe_hits" in s:
    print("[=] ksu_probe already present")
    sys.exit(0)

defs = '''
static unsigned long ksu_probe_hits;
static unsigned long ksu_probe_fd_calls;
static unsigned long ksu_probe_last_ruid;
static int ksu_probe_last_fd_ret = -9999;
static bool ksu_probe_created;

static int ksu_probe_show(struct seq_file *m, void *v)
{
\tseq_printf(m, "hits=%lu fd_calls=%lu last_ruid=%lu last_fd_ret=%d appid=%u\\n",
\t\t   ksu_probe_hits, ksu_probe_fd_calls, ksu_probe_last_ruid,
\t\t   ksu_probe_last_fd_ret, ksu_manager_appid);
\treturn 0;
}

static int ksu_probe_open(struct inode *inode, struct file *file)
{
\treturn single_open(file, ksu_probe_show, NULL);
}

static const struct file_operations ksu_probe_fops = {
\t.open = ksu_probe_open,
\t.read = seq_read,
\t.llseek = seq_lseek,
\t.release = single_release,
};

''' + s
s = defs

anchor = "\tuid_t cur_uid = current_uid().val;\n"
assert anchor in s, "cur_uid anchor missing"
probe = anchor + '''
\tksu_probe_hits++;
\tksu_probe_last_ruid = ruid;
\tif (unlikely(!ksu_probe_created)) {
\t\tproc_create("ksu_probe", 0444, NULL, &ksu_probe_fops);
\t\tksu_probe_created = true;
\t}
'''
s = s.replace(anchor, probe, 1)

old = '''\tif (ruid == 10247 || euid == 10247 || suid == 10247) {
\t\tpr_err("KSU_HARDCODE_INSTALL_FD uid=%u\\n", ruid);
\t\tdisable_seccomp();
\t\tksu_set_manager_appid(10247);
\t\tksu_install_manager_fd_task_work();
\t\treturn 0;
\t}'''
new = '''\tif (ruid == 10247 || euid == 10247 || suid == 10247) {
\t\tpr_err("KSU_HARDCODE_INSTALL_FD uid=%u\\n", ruid);
\t\tdisable_seccomp();
\t\tksu_probe_fd_calls++;
\t\tksu_probe_last_fd_ret = ksu_install_manager_fd_task_work();
\t\treturn 0;
\t}'''
assert old in s, "hardcode block missing"
s = s.replace(old, new, 1)

open(p, "w", encoding="utf-8", errors="surrogateescape", newline="\n").write(s)
print("[+] ksu_probe added")
