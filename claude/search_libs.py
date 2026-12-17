#!/usr/bin/env python3
"""Find which native libraries Claude.apk loads (for an arm64 device build)."""
import os
import re

SRC = "claude/src/sources"

PATTERNS = [
    r"loadLibrary|System\.load\(",
    r"libanthropic\w*",
    r"[A-Za-z0-9_]+\.so\b",
    r"java\.lang\.UnsatisfiedLinkError|not loaded",
]


def main() -> None:
    files = []
    for root, _dirs, fns in os.walk(SRC):
        for fn in fns:
            if fn.endswith((".java", ".kt")):
                p = os.path.join(root, fn)
                files.append((p, open(p, encoding="utf-8", errors="ignore").read()))

    for pat in PATTERNS:
        rx = re.compile(pat)
        print("==== pattern", pat)
        total = 0
        shown = 0
        for p, t in files:
            for m in rx.finditer(t):
                total += 1
                if shown < 40:
                    s = max(0, m.start() - 160)
                    e = min(len(t), m.end() + 160)
                    print(" ", p[len(SRC) + 1:], "::", t[s:e].replace("\n", " | ")[:340])
                    shown += 1
        print(" total hits:", total)


if __name__ == "__main__":
    main()
