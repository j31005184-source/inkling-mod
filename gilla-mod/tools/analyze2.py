#!/usr/bin/env python3
"""Deeper Gilla APK analysis: game class names, metadata format, library strings."""
import collections
import gzip
import json
import math
import re
import sys
import zipfile
import zlib


def main():
    path = sys.argv[1] if len(sys.argv) > 1 else "/tmp/gilla.apk"
    z = zipfile.ZipFile(path)
    names = z.namelist()

    print("== assets/bin/Data entries ==")
    for n in sorted(n for n in names if n.startswith("assets/bin/Data/")):
        print(f"  {z.getinfo(n).file_size:10d}  {n}")

    for f in ["assets/bin/Data/RuntimeInitializeOnLoads.json", "assets/bin/Data/ScriptingAssemblies.json"]:
        if f in names:
            t = z.read(f).decode("utf-8", "replace")
            print(f"\n== {f} ({len(t)} chars) ==")
            if f.endswith("ScriptingAssemblies.json"):
                try:
                    j = json.loads(t)
                    print("assemblies:", ", ".join(j.get("names", []))[:4000])
                except Exception as e:
                    print(t[:3000], e)
            else:
                try:
                    j = json.loads(t)
                    items = j.get("items", j if isinstance(j, list) else [])
                    game = [i for i in items if not i.get("isUnityClass")]
                    print(f"total {len(items)} entries, game entries {len(game)}")
                    for i in game:
                        print(f"  {i.get('assemblyName')} | {i.get('nameSpace')}.{i.get('className')}.{i.get('methodName')}")
                except Exception as e:
                    print(t[:6000], e)

    for n in [n for n in names if n.startswith("assets/gilla")]:
        print(f"\n== {n} == size {z.getinfo(n).file_size}")
        if z.getinfo(n).file_size < 300000:
            print(z.read(n)[:4000].decode("utf-8", "replace"))

    meta_name = "assets/bin/Data/Managed/Metadata/global-metadata.dat"
    if meta_name in names:
        meta = z.read(meta_name)
        print("\n== metadata head ==")
        print(meta[:96].hex(" "))
        sample = meta[:2000000]
        cnt = collections.Counter(sample)
        total = len(sample)
        ent = -sum((c / total) * math.log2(c / total) for c in cnt.values())
        print("entropy first 2MB:", round(ent, 3))
        for kw in [b"Gilla", b"Stash", b"PlayFab", b"Photon", b"mscorlib", b"UnityEngine", b"System"]:
            print(f"  {kw.decode()} at: {meta.find(kw)}")
        for label, fn in [
            ("zlib[4:]", lambda d: zlib.decompress(d[4:])),
            ("zlib[8:]", lambda d: zlib.decompress(d[8:])),
            ("raw-deflate[4:]", lambda d: zlib.decompress(d[4:], -15)),
            ("gzip[4:]", lambda d: gzip.decompress(d[4:])),
        ]:
            try:
                out = fn(meta)
                print(f"decompress {label}: ok {len(out)} bytes; Gilla={out.find(b'Gilla')} "
                      f"Stash={out.find(b'Stash')} System={out.find(b'System')}")
                print(out[:96].hex(" "))
                break
            except Exception as e:
                print(f"decompress {label}: {type(e).__name__} {e}")

    host_re = re.compile(rb"https?://([A-Za-z0-9.-]+)")
    libs = [n for n in names if n.startswith("lib/arm64-v8a/") and n.endswith(".so")]
    for n in libs:
        b = z.read(n)
        hosts = collections.Counter(m.group(1).decode("ascii", "replace") for m in host_re.finditer(b))
        if hosts:
            print(f"\n== {n} url hosts ==")
            for h, c in hosts.most_common(15):
                print(f"  {c:4d}  {h}")

    for n in libs:
        if "libil2cpp" in n or "libunity" in n:
            b = z.read(n)
            hits = []
            for kw in [b"Gilla", b"Stash", b"PlayFab", b"Photon", b"SetUserData", b"GetUserData",
                       b"GetPlayerStatistics", b"UpdatePlayerStatistics", b"GetInventory",
                       b"ExecuteCloudScript", b"PlayerPrefs", b"Unity 2022", b"Unity 2023", b"Unity 6"]:
                c = b.count(kw)
                if c:
                    hits.append(f"{kw.decode()}={c}")
            print(f"\n== {n} keywords ==\n  " + ", ".join(hits))

    for n in libs:
        if "lck" in n or n.endswith("libgame.so") or "nanosockets" in n:
            b = z.read(n)
            strs = re.findall(rb"[ -~]{6,90}", b)
            hits = [s.decode("ascii", "replace") for s in strs
                    if re.search(rb"(?i)(http|gilla|playfab|api\.|socket|token|url|server|connect|host|\.com|\.io|\.gg)", s)]
            print(f"\n== {n} interesting strings ({len(hits)}) ==")
            for s in hits[:60]:
                print("  ", s[:110])


if __name__ == "__main__":
    main()
