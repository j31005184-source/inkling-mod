#!/usr/bin/env python3
"""Inspect Claude's client_attestation model (Play Integrity token) and its callers."""
import os
import re

SRC = "claude/src/sources"
PATS = [
    r"client_attestation",
    r"app_not_verified|not_verified|verification_failed|app_verification|unverified|verify_app|app_verify",
    r"d27\.b6",
]


def main() -> None:
    files = []
    for root, _dirs, fns in os.walk(SRC):
        for fn in fns:
            if fn.endswith((".java", ".kt")):
                p = os.path.join(root, fn)
                files.append((p, open(p, encoding="utf-8", errors="ignore").read()))

    for rel in ("d27/b6.java", "d27/b5.java", "d27/b8.java"):
        f = os.path.join(SRC, rel)
        if os.path.exists(f):
            t = open(f, encoding="utf-8", errors="ignore").read()
            print("=" * 8, rel, len(t))
            print(t[:1600])

    for pat in PATS:
        rx = re.compile(pat)
        hits = [(p, t) for p, t in files if rx.search(t)]
        print(f"==== {pat}: {len(hits)} files")
        for p, _ in hits[:20]:
            print("  ", p[len(SRC) + 1:])
        shown = 0
        for p, t in hits[:10]:
            for m in list(rx.finditer(t))[:2]:
                if shown >= 22:
                    break
                s = max(0, m.start() - 260)
                e = min(len(t), m.end() + 360)
                print("   ", p[len(SRC) + 1:], "::", t[s:e].replace("\n", " | ")[:620])
                shown += 1


if __name__ == "__main__":
    main()
