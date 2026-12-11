#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
SukiSU-Nova (builtin branch) minimal manual hooks for Linux 4.14 (arm64).

Two modes:

* default (CONFIG_KSU_SUSFS=n):
  SukiSU exports the "user pointer" ABI (const char __user **), so the hooks
  are placed at the syscall entry points (SYSCALL_DEFINE3(faccessat),
  SYSCALL_DEFINE4(newfstatat)).

* --susfs (CONFIG_KSU_SUSFS=y):
  SukiSU compiles the "kernel struct filename" ABI (struct filename **) and
  expects the calls to happen after getname().  The faccessat/stat hooks are
  therefore placed once in filename_lookup(), which every user path lookup
  goes through, and the syscall-entry hooks must NOT be inserted (passing a
  user pointer there is a guaranteed data abort, seen as
  ksu_handle_faccessat / SyS_access / kernel_init_freeable panic).

Idempotent: existing markers are detected and skipped.
"""

import os
import sys

EXEC = {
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
}

REBOOT = {
    "kernel/reboot.c": {
        "extern": """#ifdef CONFIG_KSU
extern int ksu_handle_sys_reboot(int magic1, int magic2, unsigned int cmd,
\t\t\tvoid __user **arg);
#endif
""",
        "anchor": "SYSCALL_DEFINE4(reboot, int, magic1, int, magic2, unsigned int, cmd,",
        "call": """\t#ifdef CONFIG_KSU
\tif (!ksu_handle_sys_reboot(magic1, magic2, cmd, &arg))
\t\treturn 0;
\t#endif
""",
        "call_anchor": "\tif (!ns_capable(pid_ns->user_ns, CAP_SYS_BOOT))",
        "marker": "ksu_handle_sys_reboot(magic1",
    },
}

HOOKS_USER = dict(EXEC)
HOOKS_USER.update({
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
})
HOOKS_USER.update(REBOOT)

HOOKS_SUSFS = dict(EXEC)
HOOKS_SUSFS.update({
    "fs/namei.c": {
        "extern": """#ifdef CONFIG_KSU
extern int ksu_handle_faccessat(int *dfd, struct filename **filename_ptr, int *mode,
\t\t\tint *flags);
#endif
""",
        "anchor": "static int filename_lookup(",
        "call": """\t#ifdef CONFIG_KSU
\t{
\t\tint __ksu_dfd = dfd;
\t\tint __ksu_mode = 0;
\t\tksu_handle_faccessat(&__ksu_dfd, &name, &__ksu_mode, NULL);
\t}
\t#endif
""",
        "call_anchor": "\tif (IS_ERR(name))\n\t\treturn PTR_ERR(name);",
        "marker": "ksu_handle_faccessat(&__ksu_dfd",
    },
    "kernel/sys.c": {
        "extern": """#ifdef CONFIG_KSU_SUSFS
extern int ksu_handle_setresuid(uid_t ruid, uid_t euid, uid_t suid);
#endif
""",
        "anchor": "SYSCALL_DEFINE3(setresuid, uid_t, ruid, uid_t, euid, uid_t, suid)",
        "call": """\t#ifdef CONFIG_KSU_SUSFS
\tksu_handle_setresuid(ruid, euid, suid);
\t#endif
""",
        "call_anchor": "\tif ((ruid != (uid_t) -1) && !uid_valid(kruid))",
        "marker": "ksu_handle_setresuid(ruid",
    },
})
HOOKS_SUSFS.update(REBOOT)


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
    mode = "susfs" if "--susfs" in sys.argv[1:] else "user"
    hooks = HOOKS_SUSFS if mode == "susfs" else HOOKS_USER
    print("[*] hook mode: %s" % mode)

    failed = []
    for path, hook in hooks.items():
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
    print("[+] SukiSU 4.14 hooks are in place (%s mode)" % mode)
    return 0


if __name__ == "__main__":
    sys.exit(main())
