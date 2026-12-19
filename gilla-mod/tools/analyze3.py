#!/usr/bin/env python3
"""Third Gilla pass: game class names from globalgamemanagers, RuntimeInitializeOnLoads, libgmw."""
import re
import subprocess
import sys
import zipfile


def print_strings(label, data, pattern, limit=200):
    print(f"\n== {label} ==")
    seen = set()
    out = []
    for m in re.finditer(rb"[A-Za-z_][A-Za-z0-9_./$<>-]{3,90}", data):
        s = m.group(0).decode("ascii", "replace")
        if s in seen:
            continue
        if pattern and not re.search(pattern, s, re.I):
            continue
        seen.add(s)
        out.append(s)
    for s in out[:limit]:
        print("  ", s)
    print(f"  ({len(out)} matching strings, showing {min(len(out), limit)})")


def main():
    path = sys.argv[1] if len(sys.argv) > 1 else "/tmp/gilla.apk"
    z = zipfile.ZipFile(path)

    gg = z.read("assets/bin/Data/globalgamemanagers")
    print("== globalgamemanagers: MonoScript class names ==")
    # MonoScript entries store ScriptClassName strings; print identifiers that look like CamelCase names.
    names = []
    seen = set()
    for m in re.finditer(rb"[A-Za-z_][A-Za-z0-9_]{3,49}", gg):
        s = m.group(0).decode("ascii", "replace")
        if s in seen:
            continue
        if not re.search(r"[A-Z]", s):
            continue
        seen.add(s)
        names.append(s)
    print(f"  total CamelCase identifiers: {len(names)}")
    for s in names[:400]:
        print("  ", s)

    print_strings("globalgamemanagers identifiers (game keywords)", gg,
                  r"(stash|level|xp|exp|monster|menu|playfab|photon|player|item|coin|gold|gem|unlock|shop|skin|cave|backpack|save)")

    if "assets/bin/Data/RuntimeInitializeOnLoads.json" in z.namelist():
        t = z.read("assets/bin/Data/RuntimeInitializeOnLoads.json").decode("utf-8", "replace")
        print("\n== RuntimeInitializeOnLoads.json raw ==")
        print(t[:40000])

    for n in ["lib/arm64-v8a/libgmw.so", "lib/arm64-v8a/libmain.so"]:
        if n not in z.namelist():
            continue
        fn = "/tmp/" + n.split("/")[-1]
        open(fn, "wb").write(z.read(n))
        print(f"\n== {n} ==")
        for cmd in (["nm", "-D", "--defined-only", fn], ["nm", "-D", "--defined-only", fn]):
            try:
                out = subprocess.run(cmd, capture_output=True, text=True, timeout=30).stdout
                if out:
                    print(out[:6000])
                    break
            except Exception as e:
                print("nm failed:", e)
        print_strings(n + " strings", z.read(n), r"(gmw|metadata|decrypt|encrypt|il2cpp|Gilla|unity|key|section)", 120)

    for n in ["lib/arm64-v8a/libil2cpp.so", "lib/arm64-v8a/libunity.so"]:
        b = z.read(n)
        print(f"\n== {n} gmw/metadata mentions ==")
        for m in re.finditer(rb"[ -~]{6,80}", b):
            s = m.group(0).decode("ascii", "replace")
            if re.search(r"(?i)(gmw|global-metadata|GMW1)", s):
                print("  ", s[:110])


if __name__ == "__main__":
    main()
