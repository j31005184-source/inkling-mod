#!/usr/bin/env python3
"""Targeted scan of Claude.apk for the paid-tier ("Pro"/"Max") client logic.

Prints only app-relevant hits from the dex string pools (API paths, plan /
subscription / entitlement markers) and from resources.arsc (plan-related
UI strings and resource names). Small output on purpose.
"""
import os
import re
import shutil
import sys
import urllib.request
import zipfile

URL = "https://store-eu-par-20.gofile.io/download/web/b9fc2c57-e9bb-424c-adfe-46bb6657bb07/Claude.apk"
APK = "claude/Claude.apk"
UA = "Mozilla/5.0 (Linux; Android 15) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Mobile Safari/537.36"
GUEST_TOKEN = "QW1yNkBy7MdQVrmtkcHnZMeuJ2ZJmuZq"

API_RE = re.compile(rb"/api/[A-Za-z0-9_/{}<>.$:-]{2,120}")
KEY_RE = re.compile(
    rb"(?i)(subscription|entitlement|paywall|quota|usage[_-]?limit|limit[_-]?reached|"
    rb"five[_-]?hour|seven[_-]?day|five[_-]?hourly|weekly|plan[_-]?tier|plan[_-]?type|"
    rb"is[_-]?pro|is[_-]?max|claude[_-]?pro|pro[_-]?plan|max[_-]?plan|billing[_-]?product|"
    rb"product[_-]?id|in[_-]?app|purchase[_-]?token|pro[_-]?user|org[_-]?role|"
    rb"stripe|claude[_-]?max|organization[_-]?type|rate[_-]?limit|message[_-]?limit)"
)


def fetch() -> None:
    os.makedirs("claude", exist_ok=True)
    headers = {"User-Agent": UA, "Referer": "https://gofile.io/", "Cookie": f"accountToken={GUEST_TOKEN}"}
    req = urllib.request.Request(URL, headers=headers)
    with urllib.request.urlopen(req, timeout=300) as r:
        with open(APK, "wb") as f:
            shutil.copyfileobj(r, f)


def main() -> None:
    if not os.path.exists(APK):
        fetch()
    z = zipfile.ZipFile(APK)

    api = {}
    key = {}
    for info in z.infolist():
        if not re.fullmatch(r"classes\d*\.dex", info.filename):
            continue
        data = z.read(info)
        for m in API_RE.finditer(data):
            s = m.group(0).decode("latin1")
            api.setdefault(s, set()).add(info.filename)
        for m in re.finditer(rb"[\x20-\x7e]{4,}", data):
            s = m.group(0).decode("latin1")
            if KEY_RE.search(s.encode("latin1", "ignore")):
                key.setdefault(s[:200], set()).add(info.filename)

    print(f"== dex /api/ paths: {len(api)} unique")
    for s in sorted(api)[:120]:
        print("  ", s)

    print(f"== dex plan/subscription strings: {len(key)} unique")
    for s in sorted(key)[:160]:
        print("  ", s)

    # resources.arsc: strings are stored UTF-8 or UTF-16 — pull both views.
    arsc = z.read("resources.arsc")
    print("resources.arsc bytes:", len(arsc))
    found = set()
    for m in re.finditer(rb"[\x20-\x7e]{4,}", arsc):
        s = m.group(0).decode("latin1")
        if KEY_RE.search(m.group(0)) or re.search(r"(?i)\b(pro|max|plus|upgrade|plan)\b", s):
            found.add(s[:160])
    print(f"== arsc matching strings: {len(found)}")
    for s in sorted(found)[:200]:
        print("  ", s)

    # UTF-16LE view for arsc
    found16 = set()
    try:
        txt = arsc.decode("utf-16le", "ignore")
        for m in re.finditer(r"[\x20-\x7e]{4,}", txt):
            s = m.group(0)
            if KEY_RE.search(s.encode("latin1", "ignore")) or re.search(r"(?i)\b(pro|max|plus|upgrade|plan)\b", s):
                found16.add(s[:160])
    except Exception as exc:  # noqa: BLE001
        print("utf16 view failed", exc)
    print(f"== arsc utf16 matching strings: {len(found16)}")
    for s in sorted(found16)[:200]:
        print("  ", s)


if __name__ == "__main__":
    main()
