#!/usr/bin/env python3
"""Locate the "couldn't be verified with Google Play" sign-in error and its code."""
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


def read(p):
    f = os.path.join(SRC, p)
    return open(f, encoding="utf-8", errors="ignore").read() if os.path.exists(f) else None


def ctx(t, needle, before=350, after=450, limit=3, cap=700):
    print("--", needle)
    n = 0
    for m in re.finditer(re.escape(needle), t):
        if n >= limit:
            break
        s = max(0, m.start() - before)
        e = min(len(t), m.end() + after)
        print("  ...", t[s:e].replace("\n", " | ")[:cap])
        n += 1


def main() -> None:
    ensure_apk()
    sdk = os.environ.get("ANDROID_HOME", "/usr/local/lib/android/sdk")
    bt_dir = os.path.join(sdk, "build-tools")
    bt = sorted(os.listdir(bt_dir), key=lambda s: [int(x) for x in re.findall(r"\d+", s)])[-1]
    p = subprocess.run([os.path.join(bt_dir, bt, "aapt2"), "dump", "resources", APK],
                       capture_output=True, text=True)
    lines = p.stdout.splitlines()
    print("resource strings mentioning the app verification:")
    shown = 0
    for i, line in enumerate(lines):
        low = line.lower()
        if ("couldn" in low and "google play" in low and "app" in low) or \
                ("reinstall" in low and "google play" in low):
            hi = i
            while hi > 0 and not lines[hi].lstrip().startswith("resource "):
                hi -= 1
            print("  ", lines[hi][:160])
            print("  ", line.strip()[:220])
            shown += 1
            if shown >= 12:
                break

    for rel in ("com/anthropic/claude/ui/components/error/b.java",):
        t = read(rel)
        print("=" * 8, rel, len(t) if t else "MISSING")
        if t:
            for k in ("Google", "Play", "verif", "attest"):
                ctx(t, k, 300, 400, 2, 600)

    t = read("d03/d.java")
    print("=" * 8, "d03/d.java", len(t) if t else "MISSING")
    if t:
        for k in ("verif", "attest", "play", "Play"):
            ctx(t, k, 120, 200, 4, 320)

    h70 = os.path.join(SRC, "h70")
    if os.path.isdir(h70):
        print("h70 files:", sorted(os.listdir(h70)))
        for fn in sorted(os.listdir(h70)):
            if fn == "m.java":
                continue
            t = read("h70/" + fn)
            if t and len(t) < 4000:
                print("---- h70/" + fn, len(t))
                print(t[:1200])

    t = read("k5/b5.java")
    print("=" * 8, "k5/b5.java", len(t) if t else "MISSING")
    if t:
        m = re.search(r"getInstallSourceInfo", t)
        if m:
            print(t[max(0, m.start() - 1800):m.end() + 1400])


if __name__ == "__main__":
    main()
