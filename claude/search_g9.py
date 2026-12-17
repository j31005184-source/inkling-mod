#!/usr/bin/env python3
"""Search the jadx output for the SubscriptionLevel (c82.g9) usage.

Small, focused output: package layout, files referencing c82.g9, and the code
around those references, plus the API path constants for subscriptions.
"""
import os
import re

SRC = "claude/src/sources"


def walk(exts=(".java", ".kt")):
    for root, _dirs, files in os.walk(SRC):
        for fn in files:
            if fn.endswith(exts):
                yield os.path.join(root, fn)


def read(path):
    try:
        return open(path, encoding="utf-8", errors="ignore").read()
    except OSError:
        return ""


def main() -> None:
    if not os.path.isdir(SRC):
        raise SystemExit("no jadx output at " + SRC)

    print("== top-level package dirs:")
    tops = sorted(d for d in os.listdir(SRC) if os.path.isdir(os.path.join(SRC, d)))
    print("  ", " ".join(tops))
    app = os.path.join(SRC, "com", "anthropic")
    if os.path.isdir(app):
        print("== com/anthropic subdirs (2 levels):")
        for root, dirs, _files in os.walk(app):
            depth = root[len(app):].count(os.sep)
            if depth <= 2:
                print("  ", root[len(SRC) + 1:], f"({len(os.listdir(root))} entries)")
            if depth >= 2:
                dirs[:] = []

    print("== files using c82.g9:")
    ref = re.compile(r"\bc82\.g9\b")
    hits = []
    for path in walk():
        txt = read(path)
        n = len(ref.findall(txt))
        if n:
            hits.append((n, path, txt))
    hits.sort(reverse=True, key=lambda t: t[0])
    print("total files:", len(hits))
    for n, path, _ in hits[:50]:
        print(f"  {n:3d}  {path[len(SRC) + 1:]}")

    print("== contexts around c82.g9 (top files):")
    for n, path, txt in hits[:22]:
        print(f"--- {path[len(SRC) + 1:]} ({n})")
        shown = 0
        for m in ref.finditer(txt):
            if shown >= 2:
                break
            s = max(0, m.start() - 260)
            e = min(len(txt), m.end() + 260)
            print("  >>>", txt[s:e].replace("\n", " | ")[:620])
            shown += 1

    print("== subscription_level / subscriptionLevel strings:")
    pat = re.compile(r"subscription[_A-Za-z]{0,30}")
    seen = set()
    for path in walk():
        txt = read(path)
        if "subscription" not in txt:
            continue
        for m in re.finditer(r"[\"'][^\"']{0,60}subscription[^\"']{0,60}[\"']", txt, re.I):
            s = m.group(0)
            if s not in seen:
                seen.add(s)
                print("  ", path[len(SRC) + 1:], "::", s[:140])


if __name__ == "__main__":
    main()
