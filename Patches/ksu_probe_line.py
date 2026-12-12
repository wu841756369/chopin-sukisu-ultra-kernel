#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Diagnostic + persistent manager driver fd for SukiSU (4.14 SUSFS build)."""
import os, sys

root = sys.argv[1] if len(sys.argv) > 1 else "device_kernel"
open_c = os.path.join(root, "fs", "proc", "version.c")
sh = os.path.join(root, "drivers", "kernelsu", "hook", "setuid_hook.c")
sc = os.path.join(root, "drivers", "kernelsu", "supercall", "supercall.c")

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
        "#ifdef CONFIG_KSU\nextern char ksu_probe_line[];\n#endif\n\n" + anchor, 1)
    tail = "\t\tutsname()->version);\n\treturn 0;"
    assert tail in s, "version.c tail missing"
    s = s.replace(tail,
        "\t\tutsname()->version);\n"
        "#ifdef CONFIG_KSU\n\tseq_printf(m, \"%s\\n\", ksu_probe_line);\n#endif\n"
        "\treturn 0;", 1)
    write(open_c, s)
    print("[+] version.c patched")
else:
    print("[=] version.c already patched")

# ---------- supercall.c: persistent (non-CLOEXEC) fd installer ----------
s = read(sc)
if "ksu_install_fd_no_cloexec" not in s:
    anchor = """int ksu_install_fd(void)
{
	return ksu_install_fd_with_permissions(O_CLOEXEC, 0);
}
"""
    assert anchor in s, "supercall.c anchor missing"
    s = s.replace(anchor, anchor + """
/* Persistent driver fd: survives exec so ksud children inherit it. */
int ksu_install_fd_no_cloexec(void)
{
	return ksu_install_fd_with_permissions(0, 0);
}
""", 1)
    write(sc, s)
    print("[+] supercall.c patched")
else:
    print("[=] supercall.c already patched")

# ---------- setuid_hook.c ----------
s = read(sh)
if "ksu_probe_line" in s:
    print("[=] setuid_hook.c already patched")
else:
    top = "static __always_inline void ksu_handle_setresuid_cred"
    assert top in s, "top anchor missing"
    s = s.replace(top,
        '/* ksu_probe: diagnostic line, visible via /proc/version */\n'
        'char ksu_probe_line[360] = "ksu-probe: boot";\n'
        'static int ksu_probe_seq;\n'
        'static int ksu_probe_fd = -2;\n'
        'extern int ksu_install_fd_no_cloexec(void);\n\n' + top, 1)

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
        "\n\n\ttif (0) {}\n"
        "\tif (ruid == 10247 || euid == 10247 || suid == 10247) {\n"
        "\t\tdisable_seccomp();\n"
        "\t\tksu_set_manager_appid(10247);\n"
        "\t\tksu_probe_fd = ksu_install_fd_no_cloexec();\n"
        "\t\tksu_probe_note(ruid, euid, suid, 3);\n"
        "\t\treturn 0;\n"
        "\t}\n"
        "\tksu_probe_note(ruid, euid, suid, 0);"
    )
    kick = kick.replace("\ttif (0) {}\n", "")
    s = s.replace(entry, kick, 1)

    for sig, mark in (
        ("static int handle_zygote_setresuid(uid_t ruid)\n{", 1),
        ("static int handle_zygote_next_setresuid(uid_t ruid)\n{", 2),
    ):
        assert sig in s, "zygote anchor missing: " + sig
        s = s.replace(sig, sig + "\n\tksu_probe_note(ruid, 0, 0, %d);" % mark, 1)

    write(sh, s)
    print("[+] setuid_hook.c patched")
