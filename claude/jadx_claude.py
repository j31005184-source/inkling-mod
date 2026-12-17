#!/usr/bin/env python3
"""Decompile Claude.apk (dex only) with jadx and pull the SubscriptionLevel code.

Runs on the GitHub runner: downloads the APK (GoFile, guest cookie), fetches the
latest jadx release from GitHub, runs `jadx --no-res` into claude/src, then
prints:
- where SubscriptionLevel appears (files + count, top 40),
- code context around the first hits (which methods compare the level),
- the SubscriptionLevel enum/class source if jadx produced it.
"""
import json
import os
import re
import shutil
import subprocess
import sys
import urllib.request
import zipfile

URL = "https://store-eu-par-20.gofile.io/download/web/b9fc2c57-e9bb-424c-adfe-46bb6657bb07/Claude.apk"
APK = "claude/Claude.apk"
UA = "Mozilla/5.0 (Linux; Android 15) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Mobile Safari/537.36"
GUEST_TOKEN = "QW1yNkBy7MdQVrmtkcHnZMeuJ2ZJmuZq"


def fetch_apk() -> None:
    if os.path.exists(APK):
        return
    os.makedirs("claude", exist_ok=True)
    headers = {"User-Agent": UA, "Referer": "https://gofile.io/", "Cookie": f"accountToken={GUEST_TOKEN}"}
    req = urllib.request.Request(URL, headers=headers)
    with urllib.request.urlopen(req, timeout=300) as r:
        with open(APK, "wb") as f:
            shutil.copyfileobj(r, f)
    print("downloaded", os.path.getsize(APK), "bytes")


def fetch_jadx() -> str:
    jadx = "claude/jadx/bin/jadx"
    if os.path.exists(jadx):
        return jadx
    os.makedirs("claude", exist_ok=True)
    req = urllib.request.Request(
        "https://api.github.com/repos/skylot/jadx/releases/latest",
        headers={"User-Agent": UA, "Accept": "application/vnd.github+json"},
    )
    with urllib.request.urlopen(req, timeout=60) as r:
        rel = json.load(r)
    print("jadx release:", rel.get("tag_name"))
    url = None
    for a in rel.get("assets", []):
        if a["name"].endswith(".zip") and "jadx" in a["name"]:
            url = a["browser_download_url"]
            print("jadx asset:", a["name"], a["size"])
            break
    if not url:
        sys.exit("no jadx zip asset found: " + ", ".join(a["name"] for a in rel.get("assets", [])))
    zf = "claude/jadx.zip"
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=300) as r, open(zf, "wb") as f:
        shutil.copyfileobj(r, f)
    os.makedirs("claude/jadx", exist_ok=True)
    with zipfile.ZipFile(zf) as z:
        z.extractall("claude/jadx")
    os.chmod(jadx, 0o755)
    print("jadx unpacked:", os.listdir("claude/jadx")[:10])
    return jadx


def main() -> None:
    fetch_apk()
    jadx = fetch_jadx()
    src = "claude/src"
    if not os.path.isdir(src):
        env = dict(os.environ, JAVA_OPTS="-Xmx6g")
        p = subprocess.run(
            [jadx, "--no-res", "-d", src, APK],
            capture_output=True, text=True, env=env, timeout=60 * 50,
        )
        print("jadx rc:", p.returncode)
        tail = (p.stdout + "\n" + p.stderr).splitlines()[-15:]
        for line in tail:
            print(" ", line)

    hits = []
    for root, _dirs, files in os.walk(src):
        for fn in files:
            if not fn.endswith((".java", ".kt")):
                continue
            path = os.path.join(root, fn)
            try:
                txt = open(path, encoding="utf-8", errors="ignore").read()
            except OSError:
                continue
            n = txt.count("SubscriptionLevel")
            if n:
                hits.append((n, path, txt))
    hits.sort(reverse=True, key=lambda t: t[0])
    print("files with SubscriptionLevel:", len(hits), "total:", sum(h[0] for h in hits))
    for n, path, _ in hits[:40]:
        print(f"  {n:3d}  {path}")

    for n, path, txt in hits[:6]:
        print(f"--- {path} ({n} hits)")
        for m in list(re.finditer(r"SubscriptionLevel", txt))[:6]:
            s = max(0, m.start() - 350)
            e = min(len(txt), m.end() + 350)
            print("  >>>", txt[s:e].replace("\n", "\n      "))
            print()

    for n, path, txt in hits:
        if "SubscriptionLevel" in path:
            print(f"=== source of {path}")
            print(txt[:4000])
            break


if __name__ == "__main__":
    main()
