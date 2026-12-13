#!/usr/bin/env python3
"""Add a runtime `kernelsu.stop_stage=N` cutoff to SukiSU-Nova's ksu.c.

Stage mapping:
  0 - return before any KSU init
  1 - cred allocated, SUSFS + symbol/extension init done
  2 - syscall-table dispatcher / arm64 branch-link installed
  3 - feature / LSM / SELinux / AVC hooks installed
  4 - supercall / allowlist / app-profile / throne tracker installed
  5 - ksud / file-wrapper / preinit installed
  6 - module blacklist (full init)
"""
import os
import re
import sys

MARK_START = "static int __init kernelsu_init(void)"
MARK_END = "#if !defined(MODULE)"

NEW_FUNC = r'''static int __init ksu_parse_stop_stage(void)
{
	char *p = strstr(boot_command_line, "kernelsu.stop_stage=");
	int v = -1;

	if (!p)
		return -1;
	p += sizeof("kernelsu.stop_stage=") - 1;
	if (kstrtoint(p, 10, &v) < 0)
		return -1;
	return v;
}

static int __init kernelsu_init(void)
{
	int stop_stage;

	ksu_print_build_info();

	stop_stage = ksu_parse_stop_stage();
	pr_info("KernelSU: stop_stage=%d\n", stop_stage);

	if (stop_stage == 0) {
		pr_info("KernelSU: stopped before cred allocation\n");
		return 0;
	}

#ifdef CONFIG_KSU_DEBUG
	pr_alert("*************************************************************");
	pr_alert("**     NOTICE NOTICE NOTICE NOTICE NOTICE NOTICE NOTICE    **");
	pr_alert("**                                                         **");
	pr_alert("**         You are running KernelSU in DEBUG mode          **");
	pr_alert("**                                                         **");
	pr_alert("**     NOTICE NOTICE NOTICE NOTICE NOTICE NOTICE NOTICE    **");
	pr_alert("*************************************************************");
#endif
	if (allow_shell)
		pr_alert("shell is allowed at init!");

	ksu_cred = prepare_creds();
	if (!ksu_cred) {
		pr_err("prepare cred failed!\n");
		return -ENOSYS;
	}

	if (spoof_release || spoof_version) {
		ksu_spoof_version(spoof_release, spoof_version);
	}

#ifdef CONFIG_KSU_SUSFS
	susfs_init();
#endif

	ksu_feature_init();
	ksu_extension_init();

	if (stop_stage == 1) {
		pr_info("KernelSU: stopped after cred + symbol init\n");
		return 0;
	}

#ifdef CONFIG_KSU_TAMPER_SYSCALL_TABLE
	ksu_syscall_table_hook_init();
#endif
#ifdef CONFIG_KSU_HACK_ARM64_BRANCH_LINK
	ksu_branch_link_patch_init();
#endif

	if (stop_stage == 2) {
		pr_info("KernelSU: stopped after syscall dispatcher\n");
		return 0;
	}

	ksu_extension_register_all();
	ksu_sucompat_init();
	ksu_kernel_umount_init();
	ksu_mount_hide_init();
	ksu_sulog_init();
#ifdef CONFIG_KSU_FEATURE_ADBROOT
	ksu_adb_root_init();
#endif
	ksu_selinux_hide_init();
	ksu_avc_spoof_init();
	ksu_shell_su_adb_only_init();
	ksu_lsm_hook_init();

	if (stop_stage == 3) {
		pr_info("KernelSU: stopped after feature/LSM/SELinux/AVC hooks\n");
		return 0;
	}

	ksu_supercalls_init();
	ksu_allowlist_init();
	ksu_dynamic_manager_load();
	ksu_sig_fallback_init();
	ksu_throne_tracker_init();

	if (stop_stage == 4) {
		pr_info("KernelSU: stopped after supercall/allowlist/profile\n");
		return 0;
	}

	ksu_ksud_init();
	ksu_file_wrapper_init();
	ksu_preinit_init();

	if (stop_stage == 5) {
		pr_info("KernelSU: stopped after ksud/preinit\n");
		return 0;
	}

#ifdef KSU_CAN_USE_MODULE_BLACKLIST
	ksu_module_blacklist_init();
#endif

	return 0;
}

'''


def main():
    if len(sys.argv) != 2:
        raise SystemExit(__doc__)
    root = sys.argv[1]
    candidates = [
        os.path.join(root, 'SukiSU', 'kernel', 'ksu.c'),
        os.path.join(root, 'KernelSU', 'kernel', 'ksu.c'),
    ]
    path = next((p for p in candidates if os.path.exists(p)), None)
    if not path:
        raise SystemExit('ksu.c not found')
    src = open(path, encoding='utf-8').read()
    if 'kernelsu.stop_stage' in src:
        print('already patched:', path)
        return
    start = src.find(MARK_START)
    end = src.find(MARK_END, start)
    if start < 0 or end < 0:
        raise SystemExit('kernelsu_init markers not found')
    # include the trailing blank line before the MODULE guard
    patched = src[:start] + NEW_FUNC + src[end:]
    # declare boot_command_line near the includes if not already present
    if 'extern char boot_command_line[];' not in patched:
        anchor = '#include "kernel_includes.h"'
        if anchor not in patched:
            raise SystemExit('kernel_includes anchor missing')
        patched = patched.replace(anchor, anchor + '\n\nextern char boot_command_line[];', 1)
    open(path, 'w', encoding='utf-8', newline='\n').write(patched)
    print('patched:', path)


if __name__ == '__main__':
    main()
