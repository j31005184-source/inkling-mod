#!/usr/bin/env bash
# Runs the Gilla Frida mod (gilla.js in this same folder) on the device.
#
# With adb (USB or "adb connect <ip>:5555"):
#   * detects the Gilla package and pid; starts Gilla itself if it is not running
#   * starts frida-server under a neutral name on a random localhost port
#     (no "frida-server" process name, no default 27042 port)
#   * attaches frida -H 127.0.0.1:<port> -p <pid> -l gilla.js
#
# Without adb (Wi-Fi / Termux on the device):
#   * connects straight to frida-server at DEVICE_IP:<port> (default 127.0.0.1:27042)
#   * finds the Gilla pid with "frida-ps -H ...", attaches to it, or spawns Gilla
#     with "frida -H ... -f com.playgilla.gilla" if it is not running
#
# Usage:   bash run.sh                      (adb present)
#          DEVICE_IP=192.168.1.50 bash run.sh   (no adb, Wi-Fi)
#          FRIDA_PORT=27043 bash run.sh     (custom frida-server port)
set -euo pipefail

# Always run from the folder that holds this script and gilla.js.
cd "$(dirname "${BASH_SOURCE[0]}")"
JS="$PWD/gilla.js"

if [ ! -f "$JS" ]; then
  echo "gilla.js not found next to this script ($JS)" >&2
  exit 1
fi
if ! command -v frida >/dev/null 2>&1; then
  echo "frida not found - install it with: python3 -m pip install frida-tools" >&2
  exit 1
fi

PKG="${GILLA_PKG:-com.playgilla.gilla}"

# =============================================================================
# Path 1: adb is available
# =============================================================================
if command -v adb >/dev/null 2>&1; then
  if ! adb shell "pm path $PKG" 2>/dev/null | grep -q package:; then
    FOUND="$(adb shell pm list packages 2>/dev/null | tr -d '\r' | sed 's/^package://' | grep -i 'gilla' | head -n1 || true)"
    if [ -n "${FOUND:-}" ]; then
      PKG="$FOUND"
    fi
  fi
  echo "Gilla package: $PKG"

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
fi

# =============================================================================
# Path 2: no adb - frida-server over the network (Wi-Fi or Termux on device)
# =============================================================================
HOST="${DEVICE_IP:-${FRIDA_HOST:-}}"
PORT="${FRIDA_PORT:-27042}"

if [ -z "$HOST" ]; then
  if frida-ps -H "127.0.0.1:$PORT" >/dev/null 2>&1; then
    HOST="127.0.0.1"
  else
    echo "adb not found, and no frida-server answered on 127.0.0.1:$PORT." >&2
    echo "" >&2
    echo "Either install adb (Android platform-tools):" >&2
    echo "  macOS:   brew install android-platform-tools" >&2
    echo "  Linux:   sudo apt install adb" >&2
    echo "  Termux:  pkg install android-tools" >&2
    echo "" >&2
    echo "Or use frida-server over Wi-Fi: on the device (root) run" >&2
    echo "  frida-server -l 0.0.0.0:$PORT &" >&2
    echo "then: DEVICE_IP=<device-ip> bash run.sh" >&2
    exit 1
  fi
fi

echo "No adb - using frida-server over the network at $HOST:$PORT"
PID="$(frida-ps -H "$HOST:$PORT" 2>/dev/null | awk 'tolower($0) ~ /gilla/ {print $1; exit}' || true)"
if [ -n "${PID:-}" ]; then
  echo "Gilla is running (pid $PID). Attaching Frida with $JS ..."
  echo "Inside the frida prompt: gillaMod.scanMeta(), gillaMod.menu(), gillaMod.dump(), gillaMod.hideFrida()"
  exec frida -H "$HOST:$PORT" -p "$PID" -l "$JS"
fi

echo "Gilla is not running - letting frida start it ($PKG)..."
echo "Inside the frida prompt: gillaMod.scanMeta(), gillaMod.menu(), gillaMod.dump(), gillaMod.hideFrida()"
exec frida -H "$HOST:$PORT" -f "$PKG" -l "$JS"
