#!/usr/bin/env python3
"""Download Claude.apk from GoFile and print what is inside.

Stage 1 of the Claude mod: identify the app (package, sdk versions, signature),
what it is built with (dex / native libs / web bundle), and where a paid tier
("Pro"/"Plus") is gated (billing library, API strings, paywall strings).
Nothing is patched here; this only prints facts for the build log.
"""
import hashlib
import io
import os
import re
import shutil
import subprocess
import sys
import urllib.request
import zipfile

URL = os.environ.get(
    "CLAUDE_APK_URL",
    "https://store-eu-par-20.gofile.io/download/web/b9fc2c57-e9bb-424c-adfe-46bb6657bb07/Claude.apk",
)
APK = "claude/Claude.apk"
UA = "Mozilla/5.0 (Linux; Android 15) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Mobile Safari/537.36"
GUEST_TOKEN = "QW1yNkBy7MdQVrmtkcHnZMeuJ2ZJmuZq"

KEYWORDS = [
    "subscription", "subscribe", "billingclient", "billing", "purchase",
    "paywall", "entitle", "anthropic", "claude.ai", "revenuecat", "stripe",
    "upgrade", "trial", "usage limit", "rate limit", "pro plan", "claude pro",
    "max plan", "premium", "checkout", "play-services-billing",
]


def fetch() -> None:
    os.makedirs("claude", exist_ok=True)
    variants = [
        {"Referer": "https://gofile.io/"},
        {"Referer": "https://gofile.io/", "Cookie": f"accountToken={GUEST_TOKEN}"},
        {"Referer": "https://gofile.io/", "Cookie": f"accountToken={GUEST_TOKEN}", "Accept": "*/*"},
    ]
    for extra in variants:
        headers = {"User-Agent": UA, **extra}
        print("download attempt headers:", sorted(headers))
        req = urllib.request.Request(URL, headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=300) as r:
                ct = r.headers.get("Content-Type", "")
                cl = r.headers.get("Content-Length")
                print("HTTP", r.status, "|", ct, "|", cl, "|", r.geturl())
                if "html" in ct:
                    body = r.read(12000).decode("utf-8", "replace")
                    print("HTML body:", body[:4000])
                    continue
                with open(APK, "wb") as f:
                    shutil.copyfileobj(r, f)
                return
        except Exception as exc:  # noqa: BLE001 — report and try next header set
            print("attempt failed:", type(exc).__name__, exc)
    sys.exit("download failed for every header variant")


def scan_strings(z: zipfile.ZipFile, infos) -> None:
    seen = {}
    for info in infos:
        if not re.fullmatch(r"classes\d*\.dex", info.filename):
            continue
        data = z.read(info)
        print(f"== {info.filename}: {len(data)} bytes")
        for m in re.finditer(rb"[\x20-\x7e]{4,}", data):
            s = m.group(0).decode("latin1")
            low = s.lower()
            for kw in KEYWORDS:
                if kw in low:
                    key = (kw, s)
                    if key in seen:
                        break
                    seen[key] = True
                    break
    per_kw = {}
    for kw, s in seen:
        per_kw.setdefault(kw, [])
        if len(per_kw[kw]) < 12:
            per_kw[kw].append(s[:160])
    for kw in KEYWORDS:
        hits = per_kw.get(kw, [])
        total = sum(1 for k, _ in seen if k == kw)
        print(f"--- {kw}: {total} unique strings")
        for s in hits:
            print("   ", s)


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
    print("top:", sorted(tops.items(), key=lambda kv: -kv[1])[:50])

    print("--- non-res entries (max 400):")
    n = 0
    for i in infos:
        if i.filename.startswith("res/"):
            continue
        if n >= 400:
            print("  ... (cut)")
            break
        print(f"  {i.filename} | {i.file_size} | m{i.compress_type}")
        n += 1

    print("--- native libs / web assets:")
    for i in infos:
        if i.filename.startswith(("lib/", "assets/")):
            print(f"  {i.filename} | {i.file_size}")

    sdk = os.environ.get("ANDROID_HOME", "/usr/local/lib/android/sdk")
    bt_dir = os.path.join(sdk, "build-tools")
    bt = sorted(os.listdir(bt_dir), key=lambda s: [int(x) for x in re.findall(r"\d+", s)])[-1]
    aapt2 = os.path.join(bt_dir, bt, "aapt2")
    apksigner = os.path.join(bt_dir, bt, "apksigner")
    print("build-tools:", bt)
    print("--- aapt2 dump badging:")
    subprocess.run([aapt2, "dump", "badging", APK], check=False)
    print("--- apksigner verify:")
    subprocess.run([apksigner, "verify", "--verbose", "--print-certs", APK], check=False)

    scan_strings(z, infos)


if __name__ == "__main__":
    main()
