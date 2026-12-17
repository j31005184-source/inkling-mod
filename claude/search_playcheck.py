#!/usr/bin/env python3
"""Find the "couldn't be verified with Google Play" sign-in check in Claude.apk."""
import os
import re

SRC = "claude/src/sources"

PATS = [
    r"verified with Google Play",
    r"reinstall the app from Google Play",
    r"Open on web",
    r"couldn'?t be verified",
    r"PLAY_RECOGNIZED",
    r"UNRECOGNIZED",
    r"UNEVALUATED",
    r"appIntegrity|app_integrity",
    r"IntegrityToken|StandardIntegrity|IntegrityService",
    r"installerPackageName|installSource|getInstallSourceInfo",
    r"com\.android\.vending",
    r"isPlayStore|play_store_install|playInstall",
]


def main() -> None:
    files = []
    for root, _dirs, fns in os.walk(SRC):
        for fn in fns:
            if fn.endswith((".java", ".kt")):
                p = os.path.join(root, fn)
                files.append((p, open(p, encoding="utf-8", errors="ignore").read()))

    for pat in PATS:
        rx = re.compile(pat, re.I)
        hits = [(p, t) for p, t in files if rx.search(t)]
        print(f"==== {pat}: {len(hits)} files")
        for p, _ in hits[:15]:
            print("  ", p[len(SRC) + 1:])
        shown = 0
        for p, t in hits[:6]:
            for m in list(rx.finditer(t))[:2]:
                if shown >= 18:
                    break
                s = max(0, m.start() - 300)
                e = min(len(t), m.end() + 300)
                print("   ", p[len(SRC) + 1:], "::", t[s:e].replace("\n", " | ")[:640])
                shown += 1


if __name__ == "__main__":
    main()
