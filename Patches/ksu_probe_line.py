#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Diagnostic + post-exec SU fd install for SukiSU 4.14 SUSFS builds."""
import os, sys

root = sys.argv[1] if len(sys.argv) > 1 else "device_kernel"
open_c = os.path.join(root, "fs", "proc", "version.c")
sh = os.path.join(root, "drivers", "kernelsu", "hook", "setuid_hook.c")
sm = os.path.join(root, "drivers", "kernelsu", "feature", "sucompat.c")
ex = os.path.join(root, "fs", "exec.c")
dp = os.path.join(root, "drivers", "kernelsu", "supercall", "dispatch.c")

def read(p):
    return open(p, encoding="utf-8", errors="surrogateescape").read()

def write(p, s):
    open(p, "w", encoding="utf-8", errors="surrogateescape", newline="\n").write(s)

# ---------- /proc/version ----------
s = read(open_c)
if "ksu_probe_line" not in s:
    anchor = "static int version_proc_show(struct seq_file *m, void *v)\n{"
    assert anchor in s, "version.c anchor missing"
    s = s.replace(anchor,
        "#ifdef CONFIG_KSU\nextern char ksu_probe_line[];\nextern char ksu_probe_hit[];\nextern char ksu_probe_post[];\nextern char ksu_probe_rk[];\nextern char ksu_probe_ex2[];\n#endif\n\n" + anchor, 1)
    tail = "\t\tutsname()->version);\n\treturn 0;"
    assert tail in s, "version.c tail missing"
    s = s.replace(tail,
        "\t\tutsname()->version);\n"
        "#ifdef CONFIG_KSU\n\tseq_printf(m, \"%s\\n\", ksu_probe_line);\n"
        "\tseq_printf(m, \"%s\\n\", ksu_probe_hit);\n"
        "\tseq_printf(m, \"%s\\n\", ksu_probe_post);\n"
        "\tseq_printf(m, \"%s\\n\", ksu_probe_rk);\n"
        "\tseq_printf(m, \"%s\\n\", ksu_probe_ex2);\n#endif\n"
        "\treturn 0;", 1)
    write(open_c, s)
    print("[+] version.c patched")
else:
    print("[=] version.c already patched")

# ---------- setuid_hook.c ----------
s = read(sh)
if "ksu_probe_line" in s:
    print("[=] setuid_hook.c already patched")
else:
    top = "static __always_inline void ksu_handle_setresuid_cred"
    assert top in s, "top anchor missing"
    s = s.replace(top,
        '/* ksu_probe: diagnostic lines, visible via /proc/version */\n'
        'char ksu_probe_line[360] = "ksu-probe: boot";\n'
        'char ksu_probe_hit[240] = "hit: none";\n'
        'char ksu_probe_post[240] = "post: none";\n'
        'char ksu_probe_rk[240] = "rk: none";\n'
        'char ksu_probe_ex2[240] = "ex2: none";\n'
        'static int ksu_probe_seq;\n'
        'static int ksu_probe_fd = -2;\n\n' + top, 1)

    sid_anchor = "extern u32 susfs_zygote_next_sid;"
    assert sid_anchor in s, "susfs sid anchor missing"
    helper = (
        '\nstatic void ksu_probe_note(uid_t ruid, uid_t euid, uid_t suid, int branch)\n'
        '{\n'
        '\tksu_probe_seq++;\n'
        '\tsnprintf(ksu_probe_line, sizeof(ksu_probe_line),\n'
        '\t\t"ksu-probe: n=%d b=%d ruid=%u euid=%u suid=%u appid=%d cur=%u zsid=%u fd=%d m=%d",\n'
        '\t\tksu_probe_seq, branch, ruid, euid, suid,\n'
        '\t\t(int)ksu_manager_appid, (unsigned)current_uid().val,\n'
        '\t\t(unsigned)susfs_zygote_sid, ksu_probe_fd,\n'
        '\t\t(int)current->seccomp.mode);\n'
        '}\n'
    )
    s = s.replace(sid_anchor, sid_anchor + helper, 1)

    entry = ("int ksu_handle_setresuid(uid_t ruid, uid_t euid, uid_t suid)\n"
             "{\n\tuid_t cur_uid = current_uid().val;")
    assert entry in s, "setresuid anchor missing"
    kick = (
        entry +
        "\n\n\tif (ruid == 10247 || euid == 10247 || suid == 10247) {\n"
        "\t\tdisable_seccomp();\n"
        "\t\tksu_set_manager_appid(10247);\n"
        "\t\tksu_probe_fd = ksu_install_fd();\n"
        "\t\tsnprintf(ksu_probe_hit, sizeof(ksu_probe_hit),\n"
        "\t\t\t\"hit: pid=%d comm=%s fd=%d m=%d\", current->pid, current->comm,\n"
        "\t\t\tksu_probe_fd, (int)current->seccomp.mode);\n"
        "\t\tksu_probe_note(ruid, euid, suid, 3);\n"
        "\t\treturn 0;\n"
        "\t}\n"
        "\tksu_probe_note(ruid, euid, suid, 0);"
    )
    s = s.replace(entry, kick, 1)

    for sig, mark in (
        ("static int handle_zygote_setresuid(uid_t ruid)\n{", 1),
        ("static int handle_zygote_next_setresuid(uid_t ruid)\n{", 2),
    ):
        assert sig in s, "zygote anchor missing: " + sig
        s = s.replace(sig, sig + "\n\tksu_probe_note(ruid, 0, 0, %d);" % mark, 1)

    write(sh, s)
    print("[+] setuid_hook.c patched")

# ---------- fs/exec.c: post-exec hook ----------
s = read(ex)
if "ksu_install_su_fd_post_exec" not in s:
    anchor = "static int do_execveat_common(int fd, struct filename *filename,"
    assert anchor in s, "exec.c anchor missing"
    s = s.replace(anchor,
        "#ifdef CONFIG_KSU\nextern void ksu_install_su_fd_post_exec(struct filename *fn);\n#endif\n\n"
        + anchor, 1)
    done = "\t/* execve succeeded */\n\tcurrent->fs->in_exec = 0;"
    assert done in s, "exec.c success anchor missing"
    s = s.replace(done,
        "\t/* execve succeeded */\n\tcurrent->fs->in_exec = 0;\n"
        "#ifdef CONFIG_KSU\n\tksu_install_su_fd_post_exec(filename);\n#endif", 1)
    write(ex, s)
    print("[+] fs/exec.c patched")
else:
    print("[=] fs/exec.c already patched")

# ---------- dispatch.c: GRANT_ROOT is a no-op when already root ----------
s = read(dp)
if "ksu_probe_grant_root" not in s:
    anchor = """static int do_grant_root(void __user *arg)
{
	int ret;
	__u32 audit_uid = current_uid().val;
	__u32 audit_euid = current_euid().val;
"""
    repl = anchor + """
	/* ksu_probe_grant_root: ksud may already be root after exec escalation. */
	if (audit_uid == 0)
		return 0;
"""
    assert anchor in s, "dispatch.c anchor missing"
    s = s.replace(anchor, repl, 1)
    write(dp, s)
    print("[+] dispatch.c patched")
else:
    print("[=] dispatch.c already patched")

# ---------- sucompat.c: pre-exec root for ksud + post-exec fd ----------
s = read(sm)
if "ksu_install_su_fd_post_exec" not in s:
    old_wrapper = """int ksu_handle_execveat(int *fd, struct filename **filename_ptr, void *argv, void *envp, int *flags)
{
	return ksu_handle_execveat_sucompat(fd, filename_ptr, argv, envp, flags);
}"""
    new_wrapper = """extern bool ksu_manager_uid_authorized(uid_t uid);
extern char ksu_probe_hit[];
extern char ksu_probe_rk[];
extern char ksu_probe_ex2[];

/* ksu_probe: run ksud under the root profile even when the caller is the manager app. */
static void ksu_probe_root_ksud(struct filename *fn)
{
	struct path kpath;

	if (!fn || IS_ERR(fn) || !fn->name)
		return;

	if (!strstr(fn->name, "libksud.so"))
		return;

	if (kern_path(fn->name, 0, &kpath)) {
		snprintf(ksu_probe_rk, 240, "rk: nopath uid=%u name=%s",
			 (unsigned)current_uid().val, fn->name);
		return;
	}
	path_put(&kpath);

	{
		int __r = escape_with_root_profile();
		snprintf(ksu_probe_rk, 240,
			 "rk: ret=%d uid=%u name=%s", __r,
			 (unsigned)current_uid().val, fn->name);
	}
}

/* ksu_probe: manager's fallback /system/bin/sh must also run as root. */
static void ksu_probe_root_manager_shell(struct filename *fn)
{
	struct path kpath;

	if (!fn || IS_ERR(fn) || !fn->name)
		return;

	if (!ksu_manager_uid_authorized(current_uid().val))
		return;

	if (strcmp(fn->name, "/system/bin/sh") && strcmp(fn->name, "/system/bin/su"))
		return;

	if (kern_path(fn->name, 0, &kpath))
		return;
	path_put(&kpath);

	{
		int __r = escape_with_root_profile();
		snprintf(ksu_probe_rk, 240,
			 "sh: ret=%d uid=%u name=%s", __r,
			 (unsigned)current_uid().val, fn->name);
	}
}

static void ksu_probe_manager_exec(struct filename *fn)
{
	struct path kp;
	int k1 = -1, k2 = -1;

	if (!fn || IS_ERR(fn) || !fn->name)
		return;
	if (!ksu_manager_uid_authorized(current_uid().val))
		return;

	if (!kern_path("/data/adb", 0, &kp)) {
		k1 = 0; path_put(&kp);
	}
	if (!kern_path("/data/adb/ksu/bin/ksud", 0, &kp)) {
		k2 = 0; path_put(&kp);
	}
	snprintf(ksu_probe_ex2, 240, "ex2: uid=%u name=%s adb=%d ksud=%d",
		 (unsigned)current_uid().val, fn->name, k1, k2);
}

int ksu_handle_execveat(int *fd, struct filename **filename_ptr, void *argv, void *envp, int *flags)
{
	ksu_probe_manager_exec(filename_ptr ? *filename_ptr : NULL);
	ksu_probe_root_ksud(filename_ptr ? *filename_ptr : NULL);
	ksu_probe_root_manager_shell(filename_ptr ? *filename_ptr : NULL);
	return ksu_handle_execveat_sucompat(fd, filename_ptr, argv, envp, flags);
}"""
    assert old_wrapper in s, "sucompat wrapper anchor missing"
    s = s.replace(old_wrapper, new_wrapper, 1)

    old_mem = """\tmemcpy_inline(filename->name, ksud_path, sizeof(ksud_path));
\treturn 0;
}"""
    new_mem = """\t{
\t\tstruct path __ksu_kp;
\t\tif (kern_path(ksud_path, 0, &__ksu_kp)) {
\t\t\tmemcpy_inline(filename->name, \"/system/bin/sh\",
\t\t\t\t      sizeof(\"/system/bin/sh\"));
\t\t} else {
\t\t\tpath_put(&__ksu_kp);
\t\t\tmemcpy_inline(filename->name, ksud_path, sizeof(ksud_path));
\t\t}
\t}
\treturn 0;
}"""
    assert old_mem in s, "sucompat memcpy anchor missing"
    s = s.replace(old_mem, new_mem, 1)

    s += """

/* ksu_probe: give ksud a SU-session fd right after its exec completes. */
extern char ksu_probe_post[];
void ksu_install_su_fd_post_exec(struct filename *fn)
{
	int fd;

	if (!fn || IS_ERR(fn) || !fn->name)
		return;

	if (!strstr(fn->name, "ksud"))
		return;

	snprintf(ksu_probe_post, 239, "exec: uid=%u name=%s",
		 (unsigned)current_uid().val, fn->name);

	if (current_uid().val != 0 && !ksu_manager_uid_authorized(current_uid().val))
		return;

	fd = ksu_install_su_fd();
	snprintf(ksu_probe_post, 239,
		 "post: pid=%d fd=%d name=%s", current->pid, fd, fn->name);
}
"""
    write(sm, s)
    print("[+] sucompat.c patched")
else:
    print("[=] sucompat.c already patched")
