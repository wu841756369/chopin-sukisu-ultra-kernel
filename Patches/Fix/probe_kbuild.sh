#!/bin/sh
# Probe v3: find the exact flag in KBUILD_CFLAGS that makes every cc-option probe fail.
#
# Findings so far (each verified in CI):
#   - /dev/null is broken at container start; recreated -> probe1/probe2 rc=0
#   - host cc/gcc exist
#   - inside make, $(call cc-option,$(stackp-flag)) == "" while owning clang works fine
#   - .config has CONFIG_CC_STACKPROTECTOR_STRONG=y
# => something in $(KBUILD_CPPFLAGS) $(CC_OPTION_CFLAGS) makes the probe fail.
#
# v2 used `pf: ; @echo A; @echo B` -- only the first `@` is stripped by make, the rest
# became literal shell words. v3 uses one echo, then brute-forces each flag.
set -u

K="${1:-$GITHUB_WORKSPACE/device_kernel}"
cd "$K" || exit 1

MK="CC=clang O=outp ARCH=arm64
CLANG_TRIPLE=aarch64-linux-gnu- LD=ld.lld STRIP=llvm-strip AS=llvm-as
AR=llvm-ar NM=llvm-nm OBJCOPY=llvm-objcopy OBJDUMP=llvm-objdump
CONFIG_NO_ERROR_ON_MISMATCH=y
CROSS_COMPILE=aarch64-linux-gnu- CROSS_COMPILE_ARM32=arm-linux-gnueabi-"

mkdir -p /tmp/kp
# shellcheck disable=SC2086
make $MK chopin_user_defconfig >/tmp/kp_def.log 2>&1
echo "=== defconfig rc=$?"

# shellcheck disable=SC2086
make $MK --eval 'pf: ; @echo "DUMP|PROBE=[$(call cc-option,$(stackp-flag))]|CCVAR=[$(CC)]|FLAGS=$(KBUILD_CPPFLAGS) $(CC_OPTION_CFLAGS)"' pf \
  >/tmp/kp_out.txt 2>/tmp/kp_err.txt
echo "=== pf rc=$?"

DUMP=$(grep -m1 '^DUMP|' /tmp/kp_out.txt)
echo "=== dump-line-found: $([ -n "$DUMP" ] && echo yes || echo no)"
echo "$DUMP" | head -c 3000
echo
echo "=== pf stderr: $(tail -2 /tmp/kp_err.txt | tr '\n' ' ')"

FLAGS=$(echo "$DUMP" | sed 's/.*|FLAGS=//')
if [ -z "$FLAGS" ] || [ "$FLAGS" = "$DUMP" ]; then
  echo "=== no flag set captured, abort brute force"
  exit 0
fi

echo "=== replay whole set:"
# shellcheck disable=SC2086
clang $FLAGS -fstack-protector-strong -c -x c /dev/null -o /tmp/kp/x.o >/tmp/kp_r.log 2>&1
echo "rc=$?"
head -6 /tmp/kp_r.log

echo "=== brute force each flag:"
for f in $FLAGS; do
  case "$f" in
    -I*|-D*|-include|-Wp,*|-idirafter|-imacros|-isystem|-iquote|-iprefix|-iwithprefix*) continue ;;
  esac
  # shellcheck disable=SC2086
  if ! clang "$f" -fstack-protector-strong -c -x c /dev/null -o /tmp/kp/y.o >/tmp/kp_f.log 2>&1; then
    echo "BAD: $f  -> $(head -1 /tmp/kp_f.log)"
  fi
done
echo "=== brute force done"
