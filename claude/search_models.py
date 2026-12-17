#!/usr/bin/env python3
"""Find the model picker / model availability code in the cached jadx output."""
import os
import re

SRC = "claude/src/sources"


def main() -> None:
    hits = []
    for root, _dirs, files in os.walk(SRC):
        for fn in files:
            if not fn.endswith((".java", ".kt")):
                continue
            p = os.path.join(root, fn)
            t = open(p, encoding="utf-8", errors="ignore").read()
            n = len(re.findall(r"opus", t, re.I))
            if n:
                hits.append((n, p, t))
    hits.sort(reverse=True, key=lambda x: x[0])
    print("files with 'opus':", len(hits))
    for n, p, _ in hits[:30]:
        print(f"  {n:3d}  {p[len(SRC) + 1:]}")

    for n, p, t in hits[:6]:
        print(f"--- {p[len(SRC) + 1:]} ({n})")
        for m in list(re.finditer(r"opus", t, re.I))[:2]:
            s = max(0, m.start() - 280)
            e = min(len(t), m.end() + 280)
            print("  >>>", t[s:e].replace("\n", " | ")[:620])

    print("== model id strings:")
    seen = set()
    for _n, _p, t in hits[:12]:
        for m in re.finditer(r"[\"'][^\"']{0,40}claude-[a-z0-9.-]+[^\"']{0,40}[\"']", t):
            s = m.group(0)
            if s not in seen:
                seen.add(s)
                print("  ", s)
        for m in re.finditer(r"[\"'][^\"']{0,30}(?:model|Model)[^\"']{0,40}[\"']", t):
            s = m.group(0)
            if len(s) < 90 and s not in seen:
                seen.add(s)
                print("  ", s)


if __name__ == "__main__":
    main()
