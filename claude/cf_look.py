#!/usr/bin/env python3
"""Read c82.cf (SubscriptionLevel helpers) and who imports f22.cp6."""
import os
import re

SRC = "claude/src/sources"


def raw(p):
    f = os.path.join(SRC, p)
    return open(f, encoding="utf-8", errors="ignore").read() if os.path.exists(f) else None


def main() -> None:
    t = raw("c82/cf.java")
    print("== c82/cf.java", len(t) if t else "MISSING")
    if t:
        print(t[:6000])

    users = []
    pat = re.compile(r"import f22\.cp6;")
    ref = re.compile(r"\bcp6\b")
    for root, _dirs, files in os.walk(SRC):
        for fn in files:
            if not fn.endswith((".java", ".kt")):
                continue
            p = os.path.join(root, fn)
            s = open(p, encoding="utf-8", errors="ignore").read()
            if pat.search(s):
                users.append((len(ref.findall(s)), p, s))
    users.sort(reverse=True, key=lambda x: x[0])
    print("== files importing f22.cp6:", len(users))
    for n, p, _ in users[:30]:
        print(f"  {n:2d}  {p[len(SRC) + 1:]}")

    for n, p, s in users[:5]:
        print("---", p[len(SRC) + 1:])
        shown = 0
        for m in ref.finditer(s):
            if shown >= 3:
                break
            print("  >>>", s[max(0, m.start() - 280):m.end() + 280].replace("\n", " | ")[:620])
            shown += 1

    g = raw("g88/b6.java")
    if g and "subscription_level" in g:
        i = g.find("subscription_level")
        print("== g88/b6.java around subscription_level")
        print(g[max(0, i - 1200):i + 1200])
    else:
        print("== g88/b6.java missing or no subscription_level")


if __name__ == "__main__":
    main()
