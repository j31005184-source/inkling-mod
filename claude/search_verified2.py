#!/usr/bin/env python3
"""Small focused lookup: the 0x7f1415xx sign-in strings and the code using them."""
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

    blocks = {}
    cur = None
    for line in lines:
        m = re.match(r"\s+(?:resource|string) (0x7f1415[0-9a-f]{2})\b", line)
        if m:
            cur = m.group(1)
            continue
        if cur and re.search(r'\(\)\s+"', line):
            blocks.setdefault(cur, []).append(line.strip()[:300])
            cur = None

    for rid in sorted(blocks):
        print(rid, "|", " || ".join(blocks[rid])[:300])

    print("---- code using them ----")
    files = []
    for root, _dirs, fns in os.walk(SRC):
        for fn in fns:
            if not fn.endswith((".java", ".kt")):
                continue
            path = os.path.join(root, fn)
            if os.path.basename(path) == "R.java":
                continue
            t = open(path, encoding="utf-8", errors="ignore").read()
            if "0x7f1415" in t:
                files.append((path, t))
    print("files:", [f[0][len(SRC) + 1:] for f in files])
    for path, t in files[:8]:
        for m in list(re.finditer(r"0x7f1415[0-9a-f]{2}", t))[:2]:
            s = max(0, m.start() - 500)
            e = min(len(t), m.end() + 500)
            print("::", path[len(SRC) + 1:], "::", t[s:e].replace("\n", " | ")[:1000])


if __name__ == "__main__":
    main()
