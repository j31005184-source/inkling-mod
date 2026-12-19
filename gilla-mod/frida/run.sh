#!/usr/bin/env bash
# Runs the Gilla Frida mod (gilla.js in this same folder) on the device:
#   * detects the Gilla package and its pid, and starts Gilla itself if it is not
#     running yet (it can also be started by the user first),
#   * starts frida-server under a neutral name on a random localhost port
#     (so a process / port / name based Frida check does not see "frida-server"
#     or the default 27042 port),
#   * attaches frida with gilla.js, which also hides the Frida threads and
#     filters "frida"/"gum" lines out of /proc/self/maps (hideFrida()).
#
# Usage:   bash run.sh        (or ./run.sh)
# Needs:   adb + frida (pip install frida-tools) on the computer, and
#          frida-server somewhere under /data/local/tmp on the device.
set -euo pipefail

# Always run from the folder that holds this script and gilla.js.
cd "$(dirname "${BASH_SOURCE[0]}")"
JS="$PWD/gilla.js"

if [ ! -f "$JS" ]; then
  echo "gilla.js not found next to this script ($JS)" >&2
  exit 1
fi
if ! command -v adb >/dev/null 2>&1; then
  echo "adb not found - install Android platform-tools first." >&2
  exit 1
fi
if ! command -v frida >/dev/null 2>&1; then
  echo "frida not found - install it with: python3 -m pip install frida-tools" >&2
  exit 1
fi

# ---- detect the Gilla package ------------------------------------------------
PKG="com.playgilla.gilla"
if ! adb shell "pm path $PKG" 2>/dev/null | grep -q package:; then
  FOUND="$(adb shell pm list packages 2>/dev/null | tr -d '\r' | sed 's/^package://' | grep -i 'gilla' | head -n1 || true)"
  if [ -n "${FOUND:-}" ]; then
    PKG="$FOUND"
  fi
fi
echo "Gilla package: $PKG"

# ---- detect the pid, or start the game ourselves -----------------------------
PID="$(adb shell pidof "$PKG" 2>/dev/null | tr -d '\r' | awk '{print $1}' || true)"
if [ -z "${PID:-}" ]; then
  echo "Gilla is not running - starting it..."
  adb shell monkey -p "$PKG" -c android.intent.category.LAUNCHER 1 >/dev/null 2>&1 || true
  if [ -z "$(adb shell pidof "$PKG" 2>/dev/null | tr -d '\r')" ]; then
    ACT="$(adb shell cmd package resolve-activity --brief "$PKG" 2>/dev/null | tr -d '\r' | tail -n1 || true)"
    if [ -n "${ACT:-}" ]; then
      adb shell am start -n "$ACT" >/dev/null 2>&1 || true
    fi
  fi
fi

echo "Waiting for Gilla to be running on the device..."
for _ in $(seq 1 120); do
  PID="$(adb shell pidof "$PKG" 2>/dev/null | tr -d '\r' | awk '{print $1}' || true)"
  if [ -n "${PID:-}" ]; then
    break
  fi
  sleep 1
done
if [ -z "${PID:-}" ]; then
  echo "Gilla ($PKG) is not running. Open the game first, then run this script again." >&2
  exit 1
fi
echo "Gilla is running (pid $PID)."

# ---- start frida-server under a neutral name and random port -----------------
ORIG=""
for cand in /data/local/tmp/frida-server /data/local/tmp/frida_server /data/local/tmp/frida-server-16* /data/local/tmp/frida-server-15*; do
  if adb shell "su -c 'test -f $cand'" >/dev/null 2>&1; then
    ORIG="$cand"
    break
  fi
done
if [ -z "$ORIG" ]; then
  LIST="$(adb shell "su -c 'ls /data/local/tmp'" 2>/dev/null | tr -d '\r' | grep -i frida | head -n1 || true)"
  if [ -n "${LIST:-}" ]; then
    ORIG="/data/local/tmp/$LIST"
  fi
fi
if [ -z "$ORIG" ]; then
  echo "frida-server not found under /data/local/tmp on the device." >&2
  echo "Push it first, e.g.: adb push frida-server-16.x.x-android-arm64 /data/local/tmp/frida-server" >&2
  exit 1
fi
BIN="/data/local/tmp/.nds"
PORT="${FRIDA_PORT:-$((31000 + (RANDOM % 19000)))}"
echo "frida-server: $ORIG -> $BIN (neutral name), port 127.0.0.1:$PORT"

adb shell "su -c 'pkill -f frida-server 2>/dev/null; pkill -f \"/data/local/tmp/.nds\" 2>/dev/null'" >/dev/null 2>&1 || true
adb shell "su -c 'cp $ORIG $BIN; chmod 755 $BIN'" >/dev/null 2>&1
adb shell "su -c '$BIN -D -l 127.0.0.1:$PORT'" >/dev/null 2>&1 || true
sleep 1
if ! adb shell "su -c 'pidof .nds'" >/dev/null 2>&1; then
  echo "frida-server did not start; start it by hand: adb shell su -c '$BIN -D -l 127.0.0.1:$PORT &'" >&2
  exit 1
fi
adb forward "tcp:$PORT" "tcp:$PORT" >/dev/null

echo "Attaching Frida to Gilla (pid $PID) with $JS ..."
echo "Inside the frida prompt you can type:"
echo "  gillaMod.scanMeta()   dump the decrypted metadata from memory"
echo "  gillaMod.menu()       toggle the game's ModMenu (same as left-controller Y)"
echo "  gillaMod.dump()       print the class/field/method dump"
echo "  gillaMod.hookAll()    hook and log the matching methods"
echo "  gillaMod.hideFrida()  re-hide the Frida threads / maps"
exec frida -H "127.0.0.1:$PORT" -p "$PID" -l "$JS"
