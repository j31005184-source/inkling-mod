#!/usr/bin/env bash
# Root setup for the Gilla "server" mod on a rooted Android / Quest device.
#
# 1. installs the mitmproxy CA certificate into the system trust store (Unity's
#    UnityWebRequest only trusts system certs, not user-installed ones),
# 2. sets the global HTTP proxy to PROXY_HOST:PROXY_PORT.
#
# Usage:
#   PROXY_HOST=192.168.1.50 PROXY_PORT=8080 bash install_proxy.sh
# Then on the PC / device running mitmproxy:
#   mitmproxy -p 8080 -s gilla_proxy.py
set -euo pipefail

PROXY_HOST="${PROXY_HOST:-}"
PROXY_PORT="${PROXY_PORT:-8080}"
CA="${MITM_CA:-$HOME/.mitmproxy/mitmproxy-ca-cert.pem}"
PKG="com.playgilla.gilla"

if [ -z "$PROXY_HOST" ]; then
  echo "set PROXY_HOST=<ip of the machine running mitmproxy>" >&2
  exit 1
fi
if [ ! -f "$CA" ]; then
  echo "mitmproxy CA not found at $CA (run mitmproxy once, or set MITM_CA)" >&2
  exit 1
fi

adb root >/dev/null 2>&1 || true
adb wait-for-device

HASH="$(openssl x509 -inform PEM -subject_hash_old -in "$CA" | head -n1)"
adb push "$CA" "/data/local/tmp/${HASH}.0"
# Android 14 (Gilla targets SDK 34) keeps the system store read-only; mount it rw.
adb shell "su 0 mount -o rw,remount / 2>/dev/null || mount -o rw,remount / 2>/dev/null || true"
adb shell "su 0 cp /data/local/tmp/${HASH}.0 /system/etc/security/cacerts/${HASH}.0 && \
           su 0 chmod 644 /system/etc/security/cacerts/${HASH}.0 && \
           su 0 chown root:root /system/etc/security/cacerts/${HASH}.0"
adb shell "su 0 ls -l /system/etc/security/cacerts/${HASH}.0"

# Point the device at the proxy for every app (PlayFab SDK reads the system proxy).
adb shell "su 0 settings put global http_proxy ${PROXY_HOST}:${PROXY_PORT}"
adb shell "su 0 am force-stop ${PKG}" || true

echo "Done. Start mitmproxy on ${PROXY_HOST} with:"
echo "  mitmproxy -p ${PROXY_PORT} -s gilla_proxy.py"
echo "Launch Gilla and watch gilla_proxy.log for PlayFab calls / fields."
echo "To remove the proxy later: adb shell su 0 settings put global http_proxy :0"
