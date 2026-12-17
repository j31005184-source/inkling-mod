#!/usr/bin/env python3
"""Print the key Claude classes around the SubscriptionLevel plan gate.

Reads the cached jadx output (claude/src/sources) restored by the workflow:
SubscriptionLevel enum + helpers (c82.cf, c82.dt, c82.fc), the PRO/MAX check
class (f22.cp6), the usage plan model (e80.b1) and who uses cp6.
"""
import os
import re

SRC = "claude/src/sources"


def read(path):
    p = os.path.join(SRC, path)
    if not os.path.exists(p):
        print("MISSING", path)
        return None
    t = open(p, encoding="utf-8", errors="ignore").read()
    print("=" * 8, path, f"({len(t)} chars)")
    print(t[:3000])
    return t


def ctx(path, needle, before=300, after=600, limit=2):
    t = read_file_raw(path)
    if t is None:
        return
    print("--", path, "::", needle)
    n = 0
    for m in re.finditer(re.escape(needle), t):
        if n >= limit:
            break
        print("   ...", t[max(0, m.start() - before):m.end() + after].replace("\n", " | ")[:900])
        n += 1


def read_file_raw(path):
    p = os.path.join(SRC, path)
    if not os.path.exists(p):
        print("MISSING", path)
        return None
    return open(p, encoding="utf-8", errors="ignore").read()


def main() -> None:
    if not os.path.isdir(SRC):
        raise SystemExit("no jadx output at " + SRC)

    for f in ["c82/cf.java", "c82/dt.java", "c82/fc.java", "e80/b1.java"]:
        read(f)

    cp6 = read_file_raw("f22/cp6.java")
    if cp6:
        print("=" * 8, "f22/cp6.java", f"({len(cp6)} chars)")
        print(cp6[:4000])

    print("== who uses f22.cp6:")
    used = []
    for root, _dirs, files in os.walk(SRC):
        for fn in files:
            if not fn.endswith((".java", ".kt")):
                continue
            path = os.path.join(root, fn)
            t = open(path, encoding="utf-8", errors="ignore").read()
            n = len(re.findall(r"\bcp6\b", t))
            if n and not path.endswith("f22/cp6.java"):
                used.append((n, path[len(SRC) + 1:]))
    for n, name in sorted(used, reverse=True)[:25]:
        print(f"  {n:2d}  {name}")

    ctx("e37/f3.java", "c82.g9.PRO", 500, 700, 2)
    ctx("i95/cz.java", "startBilling", 400, 700, 2)
    ctx("i95/cz.java", "non-IAP subscription level", 500, 500, 1)


if __name__ == "__main__":
    main()
