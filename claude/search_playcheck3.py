#!/usr/bin/env python3
"""Dump the Claude sign-in error enums and find the Google Play verification message."""
import os
import re
import subprocess
import urllib.request
import shutil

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
    for i, line in enumerate(lines):
        low = line.lower()
        if "verif" in low and ("google play" in low or "this app" in low):
            for k in range(max(0, i - 4), min(len(lines), i + 3)):
                print("  ", lines[k][:240])

    files = []
    for root, _dirs, fns in os.walk(SRC):
        for fn in fns:
            if fn.endswith((".java", ".kt")):
                path = os.path.join(root, fn)
                files.append((path, open(path, encoding="utf-8", errors="ignore").read()))

    for rel in ("h70/m.java", "h70/l.java", "h70/j.java", "h70/k.java", "h96/l.java"):
        f = os.path.join(SRC, rel)
        if os.path.exists(f):
            t = open(f, encoding="utf-8", errors="ignore").read()
            print("=" * 8, rel, len(t))
            print(t[:2500])
        else:
            print("MISSING", rel)

    for rel in ("h70.m", "h70.l", "h70.j", "h70.k", "h96.l"):
        hits = [(p, t) for p, t in files if re.search(r"import " + rel + r";", t)]
        print(f"== users of {rel}: {len(hits)}")
        for p, _ in hits[:12]:
            print("  ", p[len(SRC) + 1:])


if __name__ == "__main__":
    main()
