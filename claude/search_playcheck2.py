#!/usr/bin/env python3
"""Find the exact "couldn't be verified with Google Play" sign-in error source."""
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


def read(p):
    f = os.path.join(SRC, p)
    return open(f, encoding="utf-8", errors="ignore").read() if os.path.exists(f) else None


def ctx(t, needle, before=500, after=700, limit=2):
    print("--", needle)
    n = 0
    for m in re.finditer(re.escape(needle), t):
        if n >= limit:
            break
        print("  ...", t[max(0, m.start() - before):m.end() + after].replace("\n", " | ")[:1100])
        n += 1


def main() -> None:
    ensure_apk()
    sdk = os.environ.get("ANDROID_HOME", "/usr/local/lib/android/sdk")
    bt_dir = os.path.join(sdk, "build-tools")
    bt = sorted(os.listdir(bt_dir), key=lambda s: [int(x) for x in re.findall(r"\d+", s)])[-1]
    aapt2 = os.path.join(bt_dir, bt, "aapt2")
    p = subprocess.run([aapt2, "dump", "resources", APK], capture_output=True, text=True)
    lines = p.stdout.splitlines()
    print("resources lines:", len(lines), "rc", p.returncode)
    for i, line in enumerate(lines):
        low = line.lower()
        if ("verified with google" in low or "reinstall the app" in low
                or "couldn't be completed" in low or "sign-in couldn" in low):
            for k in range(max(0, i - 4), min(len(lines), i + 2)):
                print("  ", lines[k][:240])

    for f in ("d61/x.java", "k5/b5.java", "g41/z.java", "g41/s.java"):
        t = read(f)
        if not t:
            print("MISSING", f)
            continue
        print("=" * 10, f, len(t))
        if f == "d61/x.java":
            # the sign-in refuse handler
            m = re.search(r"The phone-code send was refused", t)
            if m:
                print(t[max(0, m.start() - 2500):m.end() + 2500])
            else:
                ctx(t, "Open on web", 600, 900, 2)
        elif f == "k5/b5.java":
            ctx(t, "getInstallSourceInfo", 900, 1100, 2)
            ctx(t, "com.anthropic.claude", 200, 200, 2)
        else:
            ctx(t, "StandardIntegrity", 500, 700, 3)
            ctx(t, "IntegrityToken", 500, 700, 2)


if __name__ == "__main__":
    main()
