#!/usr/bin/env python3
"""Find every place the subscription tags (claude_pro/claude_max/raven) are used."""
import os

SRC = "claude/src/sources"
PATS = ["claude_max", "claude_pro", '"raven"', "subscription_level"]


def main() -> None:
    files = []
    for root, _dirs, fs in os.walk(SRC):
        for fn in fs:
            if fn.endswith((".java", ".kt")):
                p = os.path.join(root, fn)
                files.append((p, open(p, encoding="utf-8", errors="ignore").read()))

    for pat in PATS:
        hits = []
        for p, t in files:
            n = t.count(pat)
            if n:
                hits.append((n, p, t))
        hits.sort(reverse=True, key=lambda x: x[0])
        print(f"== {pat}: {len(hits)} files")
        for n, p, _ in hits[:18]:
            print(f"  {n:3d}  {p[len(SRC) + 1:]}")
        for n, p, t in hits[:3]:
            i = t.find(pat)
            print("   ", p[len(SRC) + 1:], "::", t[max(0, i - 220):i + 220].replace("\n", " | ")[:440])


if __name__ == "__main__":
    main()
