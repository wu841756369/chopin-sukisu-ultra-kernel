#!/usr/bin/env python3
"""
Fix up SUSFS 4.14 patch rejects on vendor-modified files (Xiaomi chopin-r-oss).

Two files fail to receive the upstream 50_add_susfs_in_kernel-4.14.patch hunks:

  1. fs/readdir.c  -> compat_fillonedir() has no verify_dirent_name() call in the
     vendor tree, so the upstream hunk context does not match. We insert the
     SUS_PATH filldir hook right after the `if (buf->result)` guard.

  2. fs/notify/fdinfo.c -> the vendor inotify_fdinfo() has no `struct file *file`
     parameter (that was added in newer kernels), so the upstream SUS_MOUNT hunk
     which calls d_path(&file->f_path, ...) cannot compile on 4.14. We use a
     simpler equivalent: if the inode is a SUS_KSTAT inode, emit nothing at all.

The script is idempotent: it skips anything already patched, and it removes the
corresponding .rej files only when the fix was actually applied.
"""

import os
import sys

ROOT = os.getcwd()

READDIR_HOOK = """#ifdef CONFIG_KSU_SUSFS_SUS_PATH
\tif (likely(current->susfs_task_state & TASK_STRUCT_NON_ROOT_USER_APP_PROC) && susfs_sus_ino_for_filldir64(ino)) {
\t\treturn 0;
\t}
#endif
"""

FDINFO_HOOK = """#ifdef CONFIG_KSU_SUSFS_SUS_MOUNT
\t\tif (likely(current->susfs_task_state & TASK_STRUCT_NON_ROOT_USER_APP_PROC) &&
\t\t\t\tunlikely(inode->i_state & INODE_STATE_SUS_KSTAT)) {
\t\t\tiput(inode);
\t\t\treturn;
\t\t}
#endif
"""


def read(path):
    with open(os.path.join(ROOT, path), "r", encoding="utf-8", errors="surrogateescape") as f:
        return f.read()


def write(path, text):
    with open(os.path.join(ROOT, path), "w", encoding="utf-8",
              errors="surrogateescape", newline="\n") as f:
        f.write(text)


def function_span(text, signature):
    """Return (start, end) offsets of the function starting at `signature`."""
    start = text.find(signature)
    if start < 0:
        return None
    end = text.find("\n}\n", start)
    if end < 0:
        return None
    return start, end + 3


def fix_readdir():
    path = "fs/readdir.c"
    text = read(path)
    span = function_span(text, "static int compat_fillonedir(")
    if span is None:
        print("[!] fs/readdir.c: compat_fillonedir() not found, skipped")
        return False
    start, end = span
    body = text[start:end]
    if "susfs_sus_ino_for_filldir64" in body:
        print("[=] fs/readdir.c: compat_fillonedir already hooked")
        return True
    anchor = "\tif (buf->result)\n\t\treturn -EINVAL;\n"
    if anchor not in body:
        print("[!] fs/readdir.c: anchor not found, skipped")
        return False
    body = body.replace(anchor, anchor + READDIR_HOOK, 1)
    write(path, text[:start] + body + text[end:])
    print("[+] fs/readdir.c: SUS_PATH hook inserted into compat_fillonedir()")
    return True


def fix_fdinfo():
    path = "fs/notify/fdinfo.c"
    text = read(path)
    span = function_span(text, "static void inotify_fdinfo(")
    if span is None:
        print("[!] fs/notify/fdinfo.c: inotify_fdinfo() not found, skipped")
        return False
    start, end = span
    body = text[start:end]
    if "INODE_STATE_SUS_KSTAT" in body:
        print("[=] fs/notify/fdinfo.c: inotify_fdinfo already hooked")
        return True
    anchor = "\tif (inode) {\n"
    if body.count(anchor) != 1:
        print("[!] fs/notify/fdinfo.c: anchor not unique (%d), skipped" % body.count(anchor))
        return False
    body = body.replace(anchor, anchor + FDINFO_HOOK, 1)
    write(path, text[:start] + body + text[end:])
    print("[+] fs/notify/fdinfo.c: SUS_MOUNT hook inserted into inotify_fdinfo()")
    return True


def drop_rej(path, ok):
    rej = os.path.join(ROOT, path + ".rej")
    if ok and os.path.exists(rej):
        os.remove(rej)
        print("[-] removed %s.rej" % path)


def main():
    results = {
        "fs/readdir.c": fix_readdir(),
        "fs/notify/fdinfo.c": fix_fdinfo(),
    }
    for path, ok in results.items():
        drop_rej(path, ok)

    remaining = []
    for dirpath, _dirnames, filenames in os.walk(ROOT):
        for name in filenames:
            if name.endswith(".rej"):
                remaining.append(os.path.relpath(os.path.join(dirpath, name), ROOT))

    if remaining:
        print("[!] %d reject file(s) still present:" % len(remaining))
        for r in remaining:
            print("    " + r)
        return 1

    print("[+] no reject files remain")
    return 0


if __name__ == "__main__":
    sys.exit(main())
