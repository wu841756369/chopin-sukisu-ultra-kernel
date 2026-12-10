#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Fix clang integrated-assembler limitation on 128-bit literal loads.

arch/arm64/crypto/aes-modes.S (aes_ctr_encrypt, INTERLEAVE==4 path) uses:

    ldr     q8, =0x30000000200000001        /* addends 1,2,3[,0] */

GNU as materialises a 16-byte literal pool entry. clang IAS instead picks a
32-bit directive for the literal and fails with:

    error: literal value out of range for directive

Replace it with a plain PC-relative literal load from an explicit pool entry,
the same form the file already uses for the XTS tweak constant
(`ldr q7, .Lxts_mul_x`), which both assemblers support:

    ldr     q8, .Lctrinc
    ...
    .Lctrinc:
        .quad   0x0000000200000001      /* s0=1, s1=2 */
        .quad   0x0000000000000003      /* s2=3, s3=0 */
"""
import os
import re
import sys

REL = "arch/arm64/crypto/aes-modes.S"

LDR_RE = re.compile(r"(\n[ \t]*ldr[ \t]+q8,[ \t]*)=0x30000000200000001([^\n]*)")

DATA = (
    "\n"
    "/* addends 1,2,3[,0] as 4 x 32-bit lanes; explicit pool entry so that\n"
    " * clang's integrated assembler does not choke on a 128-bit literal. */\n"
    ".Lctrinc:\n"
    "\t.quad\t0x0000000200000001\n"
    "\t.quad\t0x0000000000000003\n"
)


def main():
    root = sys.argv[1] if len(sys.argv) > 1 else "."
    path = os.path.join(root, REL)
    if not os.path.isfile(path):
        print("  [skip] missing: %s" % REL)
        return

    with open(path, "r", encoding="utf-8", errors="surrogateescape") as f:
        txt = f.read()

    if ".Lctrinc:" in txt and "=0x30000000200000001" not in txt:
        print("  [ok] already fixed: %s" % REL)
        verify(txt)
        return

    txt, n = LDR_RE.subn(r"\1.Lctrinc\2", txt)
    print("  [fix] %s: %d literal load(s) rewritten" % (REL, n))

    # Insert the pool entry right after the ctr function ends, before .ltorg.
    anchor = re.search(r"(AES_ENDPROC\(aes_ctr_encrypt\)[ \t]*\n)", txt)
    if anchor:
        txt = txt[: anchor.end()] + DATA + txt[anchor.end():]
        print("  [fix] %s: .Lctrinc pool entry inserted" % REL)
    else:
        print("  [!] anchor AES_ENDPROC(aes_ctr_encrypt) not found - data NOT inserted")

    with open(path, "w", encoding="utf-8", errors="surrogateescape", newline="") as f:
        f.write(txt)
    verify(txt)


def verify(txt):
    bad = []
    if "=0x30000000200000001" in txt:
        bad.append("128-bit literal still present")
    if "ldr\t\tq8, .Lctrinc" not in txt and "q8, .Lctrinc" not in txt:
        bad.append("no ldr q8, .Lctrinc")
    if ".Lctrinc:" not in txt:
        bad.append("no .Lctrinc label")
    print("  [verify] %s -> %s" % (REL, "CLEAN" if not bad else "STILL BAD: " + "; ".join(bad)))


if __name__ == "__main__":
    main()
