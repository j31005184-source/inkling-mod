#!/usr/bin/env bash
# Build libgtmenu.so for Gorilla Tag on Meta Quest (arm64-v8a, Android NDK).
# Usage: bash gtag-mod/build.sh   (set ANDROID_NDK_HOME if the NDK is not in a default place)
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

NDK="${ANDROID_NDK_HOME:-${ANDROID_NDK_ROOT:-${ANDROID_NDK:-}}}"
if [ -z "$NDK" ] || [ ! -d "$NDK" ]; then
  NDK=""
  for d in "${ANDROID_HOME:-/usr/local/lib/android/sdk}"/ndk/* /opt/android-ndk*; do
    if [ -d "$d" ]; then NDK="$d"; fi
  done
fi
if [ -z "$NDK" ] || [ ! -d "$NDK" ]; then
  echo "Android NDK not found; set ANDROID_NDK_HOME" >&2
  exit 1
fi

HOST_TAG=linux-x86_64
TOOLCHAIN="$NDK/toolchains/llvm/prebuilt/$HOST_TAG/bin"
CXX="$TOOLCHAIN/aarch64-linux-android29-clang++"
STRIP="$TOOLCHAIN/llvm-strip"
if [ ! -x "$CXX" ]; then
  echo "missing compiler $CXX" >&2
  exit 1
fi

OUT="${OUT:-dist/libgtmenu.so}"
mkdir -p "$(dirname "$OUT")"

SRC=gtag-mod/src
"$CXX" -std=c++17 -O2 -fPIC -shared \
  -fvisibility=hidden -fno-exceptions -fno-rtti -nostdlib++ \
  -ffunction-sections -fdata-sections -Wl,--gc-sections \
  -Wl,-soname,libgtmenu.so -Wl,--no-undefined \
  -Wall -Wextra -Wno-unused-parameter \
  -o "$OUT" \
  "$SRC/main.cpp" "$SRC/hook.cpp" "$SRC/menu.cpp" "$SRC/player.cpp" \
  "$SRC/input.cpp" "$SRC/overlay.cpp" \
  -llog -ldl -landroid -lEGL -lGLESv2 -lGLESv3 -lm

"$STRIP" --strip-unneeded "$OUT"
echo "built $OUT with $("$TOOLCHAIN/aarch64-linux-android29-clang++" --version | head -n1)"
ls -l "$OUT"
