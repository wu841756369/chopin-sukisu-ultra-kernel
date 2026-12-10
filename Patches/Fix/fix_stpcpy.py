#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Add stpcpy() to lib/string.c with the same body mainline added in v4.17.

clang constant-folds the "%s" formatting in drivers/tty/tty_io.c into a call to
stpcpy(), a libc/kernel function that simply does not exist in 4.14:

    ld.lld: error: undefined symbol: stpcpy
    >>> referenced by tty_io.c:1136 (../drivers/tty/tty_io.c:1136)
    >>> did you mean: strcpy

Instead of fighting the optimiser we provide the function, exactly as upstream
does. Appended at EOF (top level) so no __HAVE_ARCH_* guard can swallow it.
Idempotent.
"""
import os
import re
import sys

REL = "lib/string.c"

BODY = """
/*
 * [chopin-kernel-susfs] stpcpy() backport
 *
 * 4.14 predates this helper (mainline gained it in v4.17), but clang folds
 * sprintf(dst, "%s", src) into stpcpy(), leaving the final link with an
 * undefined symbol. Same implementation as upstream.
 */
char *stpcpy(char *dest, const char *src)
{
	size_t len = strlen(src);

	memcpy(dest, src, len + 1);
	return dest + len;
}
EXPORT_SYMBOL(stpcpy);
"""


def main():
    root = sys.argv[1] if len(sys.argv) > 1 else "."
    path = os.path.join(root, REL)
    if not os.path.isfile(path):
        print("  [skip] %s not found" % REL)
        return
    txt = open(path, encoding="utf-8", errors="surrogateescape").read()
    # Older MiCode trees have no stpcpy at all, newer trees (ChopinKernels T)
    # already carry one with __restrict__ qualifiers. Match any *definition* of
    # the symbol, not one exact spelling, otherwise we append a duplicate and
    # clang dies with "redefinition of 'stpcpy'".
    if re.search(r"^[ \t]*char[ \t]*\*[ \t]*stpcpy[ \t]*\(", txt, re.M):
        print("  [ok] stpcpy already defined in %s" % REL)
        return
    if not txt.endswith("\n"):
        txt += "\n"
    txt += BODY
    open(path, "w", encoding="utf-8", errors="surrogateescape", newline="").write(txt)
    print("  [fix] %s: stpcpy() backported" % REL)


if __name__ == "__main__":
    main()
