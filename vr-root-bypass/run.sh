#!/bin/sh
# vr-root-bypass/run.sh
#
# Find the running VR game and inject bypass.js with Frida.
# Works from a PC with adb + frida, or straight on the headset (adb shell /
# Termux) with a device-side frida-inject.
#
# Target choice (first match wins):
#   --pid N        use PID N
#   --spawn --package P   let Frida start P (host frida CLI only)
#   --package P     every process named P (pidof P)
#   --match REGEX   process with REGEX in /proc/<pid>/maps
#   (default)       the foreground activity's package, unless it is the
#                   launcher/VR shell; otherwise a process whose maps load a
#                   Unity/IL2CPP/OVR/OpenXR library and whose uid >= 10000
#
# POSIX sh only (dash, mksh, toybox sh, busybox sh). Nested quotes inside
# double-quoted command substitutions are avoided on purpose: older mksh
# builds on Android mis-parse them.
#
# If your path contains spaces or brackets (for example a folder named
# "vr-root-bypass (1)"), quote it in the shell that parses it:
#   adb shell 'sh "/sdcard/Download/vr-root-bypass (1)/run.sh"'

set -u

case "$0" in
  */*) SCRIPT_DIR=${0%/*} ;;
  *) SCRIPT_DIR=. ;;
esac
SCRIPT_DIR=$(CDPATH= cd "$SCRIPT_DIR" && pwd)
SCRIPT="$SCRIPT_DIR/bypass.js"

ADB=${ADB:-adb}
FRIDA=${FRIDA:-frida}
EXTRA=${VRBYPASS_EXTRA:-}

HOST_ADB=0
PID=""
PKG=""
PATTERN=""
LIST=0
DRY=0
SPAWN=0

usage() {
  cat <<'EOF'
usage: sh run.sh [options]

  (no options)        auto-detect the foreground VR game and attach
  --pid N             attach to PID N
  --package P, --pkg P attach to a process by package/process name
  --match REGEX       choose a process by a regex matched on its /proc maps
  --spawn --package P launch P under Frida, then attach (host frida CLI)
  --list              list the candidates and exit
  --dry-run           print the chosen target and exit without injecting
  --script PATH       Frida script (default: bypass.js beside run.sh)
  -h, --help          this text

environment:
  ADB                 adb binary (default: adb)
  FRIDA               host frida binary (default: frida)
  VRBYPASS_EXTRA      extra frida arguments (e.g. "-H 192.168.1.20:27042")
EOF
}

while [ $# -gt 0 ]; do
  case "$1" in
    --pid)
      [ $# -ge 2 ] || { echo "--pid needs a value" >&2; exit 2; }
      PID=$2; shift 2 ;;
    --package|--pkg)
      [ $# -ge 2 ] || { echo "$1 needs a value" >&2; exit 2; }
      PKG=$2; shift 2 ;;
    --match)
      [ $# -ge 2 ] || { echo "--match needs a value" >&2; exit 2; }
      PATTERN=$2; shift 2 ;;
    --script)
      [ $# -ge 2 ] || { echo "--script needs a value" >&2; exit 2; }
      SCRIPT=$2; shift 2 ;;
    --list) LIST=1; shift ;;
    --dry-run) DRY=1; shift ;;
    --spawn) SPAWN=1; shift ;;
    -h|--help) usage; exit 0 ;;
    *) echo "unknown option: $1" >&2; usage >&2; exit 2 ;;
  esac
done

if command -v "$ADB" >/dev/null 2>&1; then
  STATE_TXT=$("$ADB" get-state 2>/dev/null)
  if [ "$STATE_TXT" = "device" ]; then
    HOST_ADB=1
  fi
fi

# Run a shell command on the device (adb shell) or locally when this script
# is already running on the headset.
rsh() {
  if [ "$HOST_ADB" = 1 ]; then
    "$ADB" shell "$1"
  else
    sh -c "$1"
  fi
}

have_remote() {
  hr_out=$(rsh "command -v $1")
  [ -n "$hr_out" ]
}

# Package name of the resumed activity (e.g. ... u0 com.pkg/com.UnityPlayer...).
find_foreground_pkg() {
  rsh "dumpsys activity activities 2>/dev/null | grep -E 'mResumedActivity|topResumedActivity' | grep -oE '[A-Za-z][A-Za-z0-9_]+(\.[A-Za-z0-9_]+)+/' | head -n 1 | tr -d '/'" 2>/dev/null | tr -d '\r' | head -n 1
}

# PIDs of a package/process name.
pids_of() {
  po_out=$(rsh "pidof $1")
  if [ -z "$po_out" ]; then
    po_cmd="for d in /proc/[0-9]*; do [ -r \"\$d/cmdline\" ] || continue; c=\$(tr '\000' ' ' < \"\$d/cmdline\" 2>/dev/null); [ \"\$c\" = \"$1\" ] && echo \"\${d#/proc/}\"; done"
    po_out=$(rsh "$po_cmd" 2>/dev/null)
  fi
  printf '%s\n' "$po_out"
}

# Processes loading a Unity / IL2CPP / OVR / OpenXR library, uid >= 10000.
# Prints: "<pid> <uid> <comm>" per line.
scan_unity() {
  if [ $# -ge 1 ]; then
    su_pat=$1
  else
    su_pat='(libil2cpp|libunity|libmono|libovr|libopenxr|libvr|libquest)'
  fi
  rsh 'for d in /proc/[0-9]*; do p=${d#/proc/}; [ -r "$d/maps" ] || continue; if grep -qE "'"$su_pat"'" "$d/maps" 2>/dev/null; then u=$(sed -n "s/^Uid:[[:space:]]*//p" "$d/status" 2>/dev/null | cut -f1); [ "${u:-0}" -ge 10000 ] 2>/dev/null && echo "$p $u $(cat "$d/comm" 2>/dev/null)"; fi; done' 2>/dev/null | tr -d '\r'
}

is_shell_pkg() {
  case "$1" in
    com.oculus.*|com.android.*|com.google.android.*|com.meta.*) return 0 ;;
    *) return 1 ;;
  esac
}

pick_unity_pid() {
  if [ $# -ge 1 ]; then
    pu_line=$(scan_unity "$1" | head -n 1)
  else
    pu_line=$(scan_unity | head -n 1)
  fi
  UP_PID=${pu_line%% *}
  pu_rest=${pu_line#* }
  UP_NAME=${pu_rest#* }
}

if [ "$LIST" = 1 ]; then
  echo "host_adb: $HOST_ADB"
  li_fg=$(find_foreground_pkg)
  echo "foreground activity package: $li_fg"
  echo "Unity/VR candidates (pid uid comm):"
  if [ -n "$PATTERN" ]; then
    scan_unity "$PATTERN"
  else
    scan_unity
  fi
  exit 0
fi

target=""
tname=""

if [ -n "$PID" ]; then
  target=$PID
  tname=${PKG:-pid:$PID}
elif [ "$SPAWN" = 1 ]; then
  [ -n "$PKG" ] || { echo "--spawn needs --package" >&2; exit 2; }
  tname=$PKG
elif [ -n "$PKG" ]; then
  pids=$(pids_of "$PKG")
  for p in $pids; do target=$p; break; done
  tname=$PKG
  [ -n "$target" ] || { echo "no running process named $PKG" >&2; exit 1; }
elif [ -n "$PATTERN" ]; then
  pick_unity_pid "$PATTERN"
  target=$UP_PID
  tname=$UP_NAME
  [ -n "$target" ] || { echo "no process maps match $PATTERN" >&2; exit 1; }
else
  fg=$(find_foreground_pkg)
  if [ -n "$fg" ] && ! is_shell_pkg "$fg"; then
    pids=$(pids_of "$fg")
    for p in $pids; do target=$p; break; done
    tname=$fg
  fi
  if [ -z "$target" ]; then
    pick_unity_pid
    target=$UP_PID
    tname=$UP_NAME
  fi
  if [ -z "$target" ]; then
    echo "no VR game process found: start the game, or pass --pid/--package/--match" >&2
    exit 1
  fi
fi

echo "target: pid=${target:-spawn} name=${tname:-?} script=$SCRIPT"

if [ "$DRY" = 1 ]; then
  echo "[dry-run] would inject $SCRIPT into ${target:-$tname}"
  exit 0
fi

if [ "$SPAWN" = 0 ] && [ ! -f "$SCRIPT" ]; then
  echo "missing script: $SCRIPT" >&2
  exit 1
fi

if [ "$HOST_ADB" = 1 ] && command -v "$FRIDA" >/dev/null 2>&1; then
  if [ "$SPAWN" = 1 ]; then
    # shellcheck disable=SC2086
    exec "$FRIDA" -U $EXTRA -f "$PKG" -l "$SCRIPT"
  fi
  # shellcheck disable=SC2086
  exec "$FRIDA" -U $EXTRA -p "$target" -l "$SCRIPT"
fi

# No host frida CLI: copy the script over adb and use an on-device injector.
if [ "$HOST_ADB" = 1 ]; then
  if ! "$ADB" push "$SCRIPT" /data/local/tmp/vr-root-bypass.js >/dev/null 2>&1; then
    echo "adb push failed" >&2
    exit 1
  fi
  rpath=/data/local/tmp/vr-root-bypass.js
else
  rpath=$SCRIPT
fi

if [ "$SPAWN" = 1 ]; then
  echo "spawn mode needs the frida CLI on this host; frida-inject attaches to a running pid" >&2
  exit 2
fi

if have_remote frida-inject; then
  rsh "nohup frida-inject -p $target -s $rpath >/data/local/tmp/vr-root-bypass.log 2>&1 & echo started: frida-inject pid $target"
elif have_remote frida; then
  rsh "nohup frida -p $target -l $rpath >/data/local/tmp/vr-root-bypass.log 2>&1 & echo started: frida pid $target"
else
  echo "no frida CLI on this computer and no frida-inject/frida on the device" >&2
  exit 1
fi
