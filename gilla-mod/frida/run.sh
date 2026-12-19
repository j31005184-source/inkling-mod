#!/usr/bin/env bash
# Runs the Gilla Frida mod (gilla.js in this same folder) against the game that
# is ALREADY running on the device: open Gilla first, then run this script.
#
# Usage:   bash run.sh        (or ./run.sh)
# Needs:   adb + frida (pip install frida-tools) on the computer, and
#          frida-server running as root on the device / Quest.
set -euo pipefail

# Always run from the folder that holds this script and gilla.js.
cd "$(dirname "${BASH_SOURCE[0]}")"
JS="$PWD/gilla.js"
PKG="com.playgilla.gilla"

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

echo "Waiting for the Gilla game to be running on the device..."
PID=""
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

if ! adb shell "su -c 'pidof frida-server'" >/dev/null 2>&1; then
  echo "note: frida-server does not look like it is running on the device."
  echo "      start it as root, e.g.: adb shell su -c '/data/local/tmp/frida-server &'"
fi

echo "Attaching Frida to Gilla with $JS ..."
echo "Inside the frida prompt you can type:"
echo "  gillaMod.scanMeta()   dump the decrypted metadata from memory"
echo "  gillaMod.menu()       toggle the game's ModMenu (same as left-controller Y)"
echo "  gillaMod.dump()       print the class/field/method dump"
echo "  gillaMod.hookAll()    hook and log the matching methods"
exec frida -U -p "$PID" -l "$JS"
