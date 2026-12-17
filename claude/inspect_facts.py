#!/usr/bin/env python3
"""Compact facts for Claude.apk (same download as inspect_claude.py, small output).

Prints: hashes, zip top-level list, native libs, assets, aapt2 badging,
apksigner signer, and the app's own package/version — enough to plan the mod
without flooding the build log.
"""
import hashlib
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


def fetch() -> None:
    os.makedirs("claude", exist_ok=True)
    headers = {"User-Agent": UA, "Referer": "https://gofile.io/", "Cookie": f"accountToken={GUEST_TOKEN}"}
    req = urllib.request.Request(URL, headers=headers)
    with urllib.request.urlopen(req, timeout=300) as r:
        print("HTTP", r.status, r.headers.get("Content-Type"), r.headers.get("Content-Length"))
        with open(APK, "wb") as f:
            shutil.copyfileobj(r, f)


def main() -> None:
    fetch()
    blob = open(APK, "rb").read()
    print("size:", len(blob))
    print("md5:", hashlib.md5(blob).hexdigest())
    print("sha256:", hashlib.sha256(blob).hexdigest())

    z = zipfile.ZipFile(APK)
    infos = z.infolist()
    print("entries:", len(infos))
    tops = {}
    for i in infos:
        k = i.filename.split("/")[0] if "/" in i.filename else i.filename
        tops[k] = tops.get(k, 0) + 1
    print("top:", sorted(tops.items(), key=lambda kv: -kv[1])[:60])

    print("--- files outside res/ (max 150):")
    n = 0
    for i in infos:
        if i.filename.startswith("res/"):
            continue
        if n >= 150:
            print("  ... cut")
            break
        print(f"  {i.filename} | {i.file_size} | m{i.compress_type}")
        n += 1

    print("--- lib/ and assets/ (max 150):")
    n = 0
    for i in infos:
        if i.filename.startswith(("lib/", "assets/")):
            if n >= 150:
                print("  ... cut")
                break
            print(f"  {i.filename} | {i.file_size}")
            n += 1

    sdk = os.environ.get("ANDROID_HOME", "/usr/local/lib/android/sdk")
    bt_dir = os.path.join(sdk, "build-tools")
    bt = sorted(os.listdir(bt_dir), key=lambda s: [int(x) for x in re.findall(r"\d+", s)])[-1]
    aapt2 = os.path.join(bt_dir, bt, "aapt2")
    apksigner = os.path.join(bt_dir, bt, "apksigner")
    print("build-tools:", bt)

    p = subprocess.run([aapt2, "dump", "badging", APK], capture_output=True, text=True)
    print("--- aapt2 dump badging rc", p.returncode)
    for line in (p.stdout + p.stderr).splitlines()[:60]:
        print(" ", line)

    p = subprocess.run([apksigner, "verify", "--print-certs", APK], capture_output=True, text=True)
    print("--- apksigner verify rc", p.returncode)
    for line in (p.stdout + p.stderr).splitlines()[:30]:
        print(" ", line)

    p = subprocess.run([aapt2, "dump", "xmltree", "--file", "AndroidManifest.xml", APK],
                       capture_output=True, text=True)
    print("--- manifest (first 90 lines) rc", p.returncode)
    for line in (p.stdout + p.stderr).splitlines()[:90]:
        print(" ", line)


if __name__ == "__main__":
    main()
