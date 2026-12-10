#!/usr/bin/env python3
"""Make SukiSU-Nova (builtin/builtin-new) build against SUSFS v1.5.5 for kernel 4.14.

susfs4ksu's kernel-4.14 branch is frozen at SUSFS v1.5.5 (Feb 2025) and is the
only branch that supports Linux 4.14.  Newer SukiSU kernels reference SUSFS 2.x
entry points that simply do not exist in 1.5.5, so the integration fails to
compile.  This script adds a small compatibility layer:

  1. include/linux/susfs_def.h : define SUSFS_MAGIC (missing in 1.5.5)
  2. include/linux/susfs.h     : add inline shims for the 2.x helpers
  3. drivers/kernelsu/supercall/supercall.c : drop the SUSFS 2.x commands

Everything SUSFS 1.5.5 can really do (sus_path, sus_mount, sus_kstat, uname /
cmdline spoofing, open_redirect, try_umount) stays fully functional.
"""
import os
import re
import sys

ROOT = os.getcwd()
DEF_H = os.path.join(ROOT, 'include/linux/susfs_def.h')
SUS_H = os.path.join(ROOT, 'include/linux/susfs.h')
SUPERCALL = os.path.join(ROOT, 'drivers/kernelsu/supercall/supercall.c')

UNSUPPORTED_CMDS = [
    'CMD_SUSFS_ADD_SUS_PATH_LOOP',
    'CMD_SUSFS_SET_SUS_PATH_UID_FILTER',
    'CMD_SUSFS_HIDE_SUS_MNTS_FOR_NON_SU_PROCS',
    'CMD_SUSFS_ADD_SUS_MAP',
    'CMD_SUSFS_SET_PRIORITY_UID_FILTER',
    'CMD_SUSFS_ENABLE_AVC_LOG_SPOOFING',
    # 1.5.5 handles these inside its own KSU glue, no standalone helpers exist
    'CMD_SUSFS_SHOW_VERSION',
    'CMD_SUSFS_SHOW_VARIANT',
    'CMD_SUSFS_SHOW_ENABLED_FEATURES',
    'CMD_SUSFS_ENABLE_LOG',
]

UNSUPPORTED_FUNCS = [
    'susfs_add_sus_path_loop',
    'susfs_set_sus_path_uid_filter',
    'susfs_set_hide_sus_mnts_for_non_su_procs',
    'susfs_add_sus_map',
    'susfs_set_priority_uid_filter',
    'susfs_set_avc_log_spoofing',
    'susfs_get_enabled_features',
    'susfs_show_version',
    'susfs_show_variant',
    'susfs_enable_log',
]

COMPAT_HEADER = r'''

/* ------------------------------------------------------------------ *
 * SUSFS 1.5.5 (kernel-4.14) compatibility layer for newer SukiSU      *
 * Added by Patches/susfs_414_compat.py - safe to keep, do not remove.  *
 * ------------------------------------------------------------------ */
#ifndef SUSFS_414_COMPAT
#define SUSFS_414_COMPAT

#include <linux/string.h>

#ifndef SUSFS_MAGIC
#define SUSFS_MAGIC 0xFAFAFAFA
#endif

/* 1.5.5 keeps per-task state in current->susfs_task_state */
static inline void susfs_set_current_proc_umounted(void)
{
	current->susfs_task_state |= TASK_STRUCT_NON_ROOT_USER_APP_PROC;
}

static inline void susfs_set_current_proc_umounted_for_zygote_next(void)
{
	current->susfs_task_state |= TASK_STRUCT_NON_ROOT_USER_APP_PROC;
}

static inline void susfs_set_current_proc_no_su(void)
{
	current->susfs_task_state |= TASK_STRUCT_NON_ROOT_USER_APP_PROC;
}

/* sdcard monitor only exists in SUSFS 2.x */
static inline void susfs_start_sdcard_monitor_fn(void) { }

static inline bool susfs_starts_with(const char *str, const char *prefix)
{
	return strncmp(str, prefix, strlen(prefix)) == 0;
}

static inline bool susfs_ends_with(const char *str, const char *suffix)
{
	size_t ls = strlen(str);
	size_t lf = strlen(suffix);

	return ls >= lf && strcmp(str + ls - lf, suffix) == 0;
}

#endif /* SUSFS_414_COMPAT */
'''


COMPAT_SUSFS_C = r'''

/* ------------------------------------------------------------------ *
 * SUSFS 1.5.5 (kernel-4.14) compatibility symbols for newer SukiSU     *
 * Added by Patches/susfs_414_compat.py                                *
 * ------------------------------------------------------------------ */
static void susfs_extra_works_fn(struct work_struct *work) { }

struct work_struct susfs_extra_works =
	__WORK_INITIALIZER(susfs_extra_works, susfs_extra_works_fn);

void susfs_parse_sus_path_app_strings(void) { }

int susfs_add_sus_type(const char *secctx, u32 type_value)
{
	return 0;
}

int susfs_add_sus_avd_allowed_by_type(u32 s_type, u32 t_type, u32 c_type,
				      u32 orig_avd_allowed)
{
	return 0;
}
'''


def patch_susfs_c():
    p = os.path.join(ROOT, 'fs/susfs.c')
    if not os.path.exists(p):
        print('!! fs/susfs.c not found')
        return False
    text = open(p, encoding='utf-8', errors='ignore').read()
    if 'SUSFS 1.5.5 compatibility symbols' in text:
        print('fs/susfs.c: compat symbols already present')
        return True
    if '#include <linux/workqueue.h>' not in text:
        text = '#include <linux/workqueue.h>\n' + text
    open(p, 'w', encoding='utf-8').write(text.rstrip() + '\n' + COMPAT_SUSFS_C)
    print('fs/susfs.c: compat symbols appended')
    return True


def patch_def_header():
    if not os.path.exists(DEF_H):
        print('!! %s not found' % DEF_H)
        return False
    text = open(DEF_H, encoding='utf-8', errors='ignore').read()
    if 'SUSFS_MAGIC' in text:
        print('susfs_def.h: SUSFS_MAGIC already defined')
        return True
    marker = '#define SUSFS_MAX_LEN_PATHNAME'
    ins = '#ifndef SUSFS_MAGIC\n#define SUSFS_MAGIC 0xFAFAFAFA\n#endif\n\n'
    if marker in text:
        text = text.replace(marker, ins + marker, 1)
    else:
        text = text.rstrip() + '\n\n' + ins
    open(DEF_H, 'w', encoding='utf-8').write(text)
    print('susfs_def.h: SUSFS_MAGIC added')
    return True


def patch_susfs_header():
    if not os.path.exists(SUS_H):
        print('!! %s not found' % SUS_H)
        return False
    text = open(SUS_H, encoding='utf-8', errors='ignore').read()
    if 'SUSFS_414_COMPAT' in text:
        print('susfs.h: compat layer already present')
        return True
    open(SUS_H, 'w', encoding='utf-8').write(text.rstrip() + '\n' + COMPAT_HEADER)
    print('susfs.h: compat layer appended')
    return True


def patch_supercall():
    if not os.path.exists(SUPERCALL):
        print('supercall.c: not present on this branch, skipped')
        return True
    lines = open(SUPERCALL, encoding='utf-8', errors='ignore').read().split('\n')
    out = []
    i = 0
    removed = 0
    while i < len(lines):
        hit = None
        for name in UNSUPPORTED_CMDS:
            if re.match(r'^\s*case\s+' + name + r'\s*:\s*$', lines[i]):
                hit = name
                break
        if hit:
            j = i
            while j < len(lines) and 'return 0;' not in lines[j]:
                j += 1
            out.append('\t\t/* %s: not available in SUSFS 1.5.5, skipped */' % hit)
            i = j + 1
            removed += 1
            continue
        out.append(lines[i])
        i += 1
    open(SUPERCALL, 'w', encoding='utf-8').write('\n'.join(out))
    print('supercall.c: removed %d unsupported SUSFS 2.x command(s)' % removed)
    return True


def verify():
    bad = []
    ksu_dir = os.path.join(ROOT, 'drivers/kernelsu')
    for root, dirs, files in os.walk(ksu_dir):
        for f in files:
            if not f.endswith(('.c', '.h')):
                continue
            p = os.path.join(root, f)
            s = open(p, encoding='utf-8', errors='ignore').read()
            for fn in UNSUPPORTED_FUNCS:
                if fn + '(' in s:
                    bad.append('%s -> %s' % (os.path.relpath(p, ROOT), fn))
    if bad:
        print('!! still referencing SUSFS 2.x only helpers:')
        for b in sorted(set(bad)):
            print('   ', b)
        return False
    print('verify: no SUSFS 2.x helper left in drivers/kernelsu')
    return True


if __name__ == '__main__':
    ok = (patch_def_header() and patch_susfs_header() and patch_susfs_c()
          and patch_supercall() and verify())
    sys.exit(0 if ok else 1)
