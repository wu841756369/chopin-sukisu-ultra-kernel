#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
SukiSU-Nova (builtin branch) minimal manual hooks for Linux 4.14 (arm64).

SukiSU-Nova only exports these entry points:
  ksu_handle_execveat(), ksu_handle_faccessat(), ksu_handle_stat(),
  ksu_handle_sys_reboot()

The legacy KernelSU v0.9.5 variables (ksu_execveat_hook, ksu_vfs_read_hook,
...) do not exist, so the old normal/syscall patch scripts cannot be used.
This script wires the 4.14 call sites directly and is idempotent.
"""

import os
import sys

HOOKS = {
    "fs/exec.c": {
        "extern": """#ifdef CONFIG_KSU
extern int ksu_handle_execveat(int *fd, struct filename **filename_ptr, void *argv,
\t\t\tvoid *envp, int *flags);
#endif
""",
        "anchor": "static int do_execveat_common(",
        "call": """\t#ifdef CONFIG_KSU
\tksu_handle_execveat(&fd, &filename, &argv, &envp, &flags);
\t#endif
""",
        "call_anchor": "\tif (IS_ERR(filename))\n\t\treturn PTR_ERR(filename);",
        "marker": "ksu_handle_execveat(&fd",
    },
    "fs/open.c": {
        "extern": """#ifdef CONFIG_KSU
extern int ksu_handle_faccessat(int *dfd, const char __user **filename_user, int *mode,
\t\t\tint *flags);
#endif
""",
        "anchor": "SYSCALL_DEFINE3(faccessat, int, dfd, const char __user *, filename, int, mode)",
        "call": """\t#ifdef CONFIG_KSU
\tksu_handle_faccessat(&dfd, &filename, &mode, NULL);
\t#endif
""",
        "call_anchor": "\tif (mode & ~S_IRWXO)",
        "marker": "ksu_handle_faccessat(&dfd",
    },
    "fs/stat.c": {
        "extern": """#ifdef CONFIG_KSU
extern int ksu_handle_stat(int *dfd, const char __user **filename_user, int *flags);
#endif
""",
        "anchor": "SYSCALL_DEFINE4(newfstatat, int, dfd, const char __user *, filename,",
        "call": """\t#ifdef CONFIG_KSU
\tksu_handle_stat(&dfd, &filename, &flag);
\t#endif
""",
        "call_anchor": "\terror = vfs_fstatat(dfd, filename, &stat, flag);",
        "marker": "ksu_handle_stat(&dfd",
    },
    "kernel/reboot.c": {
        "extern": """#ifdef CONFIG_KSU
extern int ksu_handle_sys_reboot(int magic1, int magic2, unsigned int cmd,
\t\t\tvoid __user **arg);
#endif
""",
        "anchor": "SYSCALL_DEFINE4(reboot, int, magic1, int, magic2, unsigned int, cmd,",
        "call": """\t#ifdef CONFIG_KSU
\tksu_handle_sys_reboot(magic1, magic2, cmd, &arg);
\t#endif
""",
        "call_anchor": "\tif (!ns_capable(pid_ns->user_ns, CAP_SYS_BOOT))",
        "marker": "ksu_handle_sys_reboot(magic1",
    },
}


def read(path):
    with open(path, "r", encoding="utf-8", errors="surrogateescape") as f:
        return f.read()


def write(path, text):
    with open(path, "w", encoding="utf-8", errors="surrogateescape", newline="\n") as f:
        f.write(text)


def insert_extern(text, hook):
    idx = text.find(hook["anchor"])
    if idx < 0:
        raise RuntimeError("function anchor not found: %s" % hook["anchor"])
    head = text[:idx]
    if "extern int ksu_handle" in head:
        return text, False
    return head + hook["extern"] + text[idx:], True


def insert_call(text, hook):
    if hook["marker"] in text:
        return text, False
    start = text.find(hook["anchor"])
    if start < 0:
        start = 0
    idx = text.find(hook["call_anchor"], start)
    if idx < 0:
        alt = hook["call_anchor"].replace("\n", "\r\n")
        idx = text.find(alt, start)
        if idx < 0:
            raise RuntimeError("call anchor not found: %r" % hook["call_anchor"])
    return text[:idx] + hook["call"] + text[idx:], True


def main():
    failed = []
    for path, hook in HOOKS.items():
        if not os.path.exists(path):
            print("[!] %s: missing, skipped" % path)
            failed.append(path)
            continue
        text = read(path)
        if hook["marker"] in text:
            print("[=] %s: already hooked" % path)
            continue
        try:
            text, added_extern = insert_extern(text, hook)
            text, added_call = insert_call(text, hook)
        except RuntimeError as err:
            print("[!] %s: %s" % (path, err))
            failed.append(path)
            continue
        write(path, text)
        print("[+] %s: hook inserted (extern=%s, call=%s)" %
              (path, added_extern, added_call))

    if failed:
        print("[!] hook insertion failed for: %s" % ", ".join(failed))
        return 1
    print("[+] SukiSU 4.14 hooks are in place")
    return 0


if __name__ == "__main__":
    sys.exit(main())
