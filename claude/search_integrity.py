#!/usr/bin/env python3
"""Trace how Claude.apk uses the Play Integrity token during sign-in."""
import os
import re

SRC = "claude/src/sources"
PATS = [
    r"prepareIntegrityToken|requestIntegrityToken|IntegrityTokenRequest|IntegrityTokenProvider",
    r"StandardIntegrityManager|StandardIntegrityToken",
    r"play_integrity|integrity_token|integrityToken|attestation",
    r"requestHash|request_hash",
]


def main() -> None:
    files = []
    for root, _dirs, fns in os.walk(SRC):
        for fn in fns:
            if fn.endswith((".java", ".kt")):
                p = os.path.join(root, fn)
                files.append((p, open(p, encoding="utf-8", errors="ignore").read()))

    for pat in PATS:
        rx = re.compile(pat)
        hits = [(p, t) for p, t in files if rx.search(t)]
        print(f"==== {pat}: {len(hits)} files")
        for p, _ in hits[:15]:
            print("  ", p[len(SRC) + 1:])
        shown = 0
        for p, t in hits[:8]:
            for m in list(rx.finditer(t))[:3]:
                if shown >= 20:
                    break
                s = max(0, m.start() - 260)
                e = min(len(t), m.end() + 420)
                print("   ", p[len(SRC) + 1:], "::", t[s:e].replace("\n", " | ")[:720])
                shown += 1


if __name__ == "__main__":
    main()
