#!/usr/bin/env python3
"""Find the client gate that decides 'app couldn't be verified with Google Play'."""
import os
import re

SRC = "claude/src/sources"
PATS = [
    r"attestation_rejected|missing_client_attestation",
    r"isPlay|fromPlay|playInstall|installedFromPlay|play_store_install|isInstalledFromPlay",
    r"k5\.b5",
    r"getInstallSourceInfo|getInstallerPackageName",
]


def main() -> None:
    files = []
    for root, _dirs, fns in os.walk(SRC):
        for fn in fns:
            if not fn.endswith((".java", ".kt")):
                continue
            path = os.path.join(root, fn)
            if os.path.basename(path) == "R.java":
                continue
            files.append((path, open(path, encoding="utf-8", errors="ignore").read()))

    for pat in PATS:
        rx = re.compile(pat)
        hits = [(p, t) for p, t in files if rx.search(t)]
        print(f"==== {pat}: {len(hits)} files")
        for p, _ in hits[:30]:
            print("  ", p[len(SRC) + 1:])
        shown = 0
        for p, t in hits[:14]:
            for m in list(rx.finditer(t))[:3]:
                if shown >= 30:
                    break
                s = max(0, m.start() - 300)
                e = min(len(t), m.end() + 420)
                print("   ", p[len(SRC) + 1:], "::", t[s:e].replace("\n", " | ")[:700])
                shown += 1


if __name__ == "__main__":
    main()
