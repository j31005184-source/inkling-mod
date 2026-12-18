#!/usr/bin/env python3
"""Find the exact "couldn't be verified with Google Play" resource and its code."""
import os
import re
import shutil
import subprocess
import urllib.request

APK = "claude/Claude.apk"
URL = "https://store-eu-par-20.gofile.io/download/web/b9fc2c57-e9bb-424c-adfe-46bb6657bb07/Claude.apk"
UA = "Mozilla/5.0 (Linux; Android 15) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Mobile Safari/537.36"
GUEST_TOKEN = "QW1yNkBy7MdQVrmtkcHnZMeuJ2ZJmuZq"
SRC = "claude/src/sources"


def ensure_apk():
    if os.path.exists(APK) and os.path.getsize(APK) > 70000000:
        return
    os.makedirs("claude", exist_ok=True)
    req = urllib.request.Request(URL, headers={"User-Agent": UA, "Referer": "https://gofile.io/",
                                               "Cookie": f"accountToken={GUEST_TOKEN}"})
    with urllib.request.urlopen(req, timeout=600) as r, open(APK, "wb") as f:
        shutil.copyfileobj(r, f)


def main() -> None:
    ensure_apk()
    sdk = os.environ.get("ANDROID_HOME", "/usr/local/lib/android/sdk")
    bt_dir = os.path.join(sdk, "build-tools")
    bt = sorted(os.listdir(bt_dir), key=lambda s: [int(x) for x in re.findall(r"\d+", s)])[-1]
    aapt2 = os.path.join(bt_dir, bt, "aapt2")
    p = subprocess.run([aapt2, "dump", "resources", APK], capture_output=True, text=True)
    lines = p.stdout.splitlines()

    want_ids = []
    cur = None
    for line in lines:
        m = re.match(r"\s+resource (0x[0-9a-f]+) ", line)
        if m:
            cur = m.group(1)
            continue
        if cur and ('"' in line) and ("couldn" in line.lower() or "verified" in line.lower()
                                      or "browser" in line.lower()):
            print(cur, "|", line.strip()[:260])
            if "couldn" in line.lower() and "verif" in line.lower():
                want_ids.append(cur)

    print("candidate ids:", want_ids)

    files = []
    for root, _dirs, fns in os.walk(SRC):
        for fn in fns:
            if fn.endswith((".java", ".kt")):
                path = os.path.join(root, fn)
                files.append((path, open(path, encoding="utf-8", errors="ignore").read()))

    for rid in want_ids:
        short = rid[2:]  # e.g. 7f1415b8
        for p, t in files:
            i = t.find("res_" + short)
            if i == -1:
                i = t.find(short)
            if i != -1:
                print("=" * 8, "USED IN", p[len(SRC) + 1:], "id", rid)
                print(t[max(0, i - 1200):i + 1200])


if __name__ == "__main__":
    main()
