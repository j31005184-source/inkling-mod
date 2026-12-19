#!/usr/bin/env python3
"""Analyze the Gilla APK: structure, engine, keywords, URLs and class names."""
import hashlib
import re
import sys
import zipfile
from collections import Counter

KEYWORDS = [
    b"stash", b"Stash", b"level", b"Level", b"monster", b"Monster", b"dupe", b"Dupe",
    b"menu", b"Menu", b"inventory", b"Inventory", b"Firebase", b"firestore", b"Firestore",
    b"Photon", b"PlayFab", b"UnityWebRequest", b"PlayerPrefs", b"il2cpp", b"UnityPlayer",
    b"WebSocket", b"purchase", b"premium", b"admin", b"Gilla", b"gilla", b"Mandcat",
    b"Assembly-CSharp", b"GetItem", b"AddItem", b"SaveData", b"loadSave",
]
URL_RE = re.compile(rb"https?://[A-Za-z0-9._~:/?#\[\]@!$&'()*+,;=%-]{6,140}")
HOST_RE = re.compile(rb"https?://([A-Za-z0-9.-]+)")
IDENT_RE = re.compile(rb"[A-Za-z_][A-Za-z0-9_]{2,48}")
DEX_CLASS_RE = re.compile(rb"L([a-zA-Z0-9_/$]{4,90});")
INTEREST = re.compile(rb"(?i)(stash|level|monster|dupe|inventory|item|save|shop|xp|menu|coin|gold|gem)")
LIB_PREFIXES = ("java/", "kotlin/", "kotlinx/", "androidx/", "android/", "com/google/",
                "com/unity3d/", "org/", "dalvik/", "sun/", "javax/", "com/android/")


def printable(blob, limit=110):
    return bytes(c if 32 <= c < 127 else 46 for c in blob[:limit]).decode("ascii", "replace")


def main():
    path = sys.argv[1] if len(sys.argv) > 1 else "/tmp/gilla.apk"
    data = open(path, "rb").read()
    print(f"APK: {path}")
    print(f"size: {len(data)} bytes, sha256: {hashlib.sha256(data).hexdigest()}")

    z = zipfile.ZipFile(path)
    infos = z.infolist()
    names = [i.filename for i in infos]
    print(f"entries: {len(infos)}, uncompressed: {sum(i.file_size for i in infos)} bytes")

    top = Counter()
    for i in infos:
        parts = i.filename.split("/")
        top["/".join(parts[:2]) if len(parts) > 1 else parts[0]] += 1
    print("\n== top dirs ==")
    for name, n in top.most_common(30):
        print(f"  {n:5d}  {name}")

    print("\n== native libs ==")
    libs = [i for i in infos if i.filename.startswith("lib/")]
    for i in sorted(libs, key=lambda x: -x.file_size)[:40]:
        print(f"  {i.file_size:10d}  {i.filename}")

    markers = {
        "Unity": [n for n in names if n.endswith("libunity.so")][:2],
        "IL2CPP": [n for n in names if n.endswith("libil2cpp.so")][:2],
        "IL2CPP metadata": [n for n in names if n.endswith("global-metadata.dat")][:2],
        "Mono": [n for n in names if n.endswith("libmono.so") or n.endswith(".dll")][:3],
        "Flutter": [n for n in names if "libflutter.so" in n or "flutter_assets" in n][:3],
        "Godot": [n for n in names if "godot" in n.lower()][:3],
        "Cocos": [n for n in names if "cocos" in n.lower()][:3],
        "React Native": [n for n in names if "libreactnativejni" in n or n.endswith("index.android.bundle")][:3],
        "Unreal": [n for n in names if "libUE4" in n or "libUnreal" in n][:3],
        "Web assets": [n for n in names if n.endswith("www/index.html") or n.endswith("assets/index.html")][:3],
    }
    print("\n== engine markers ==")
    for k, v in markers.items():
        if v:
            print(f"  {k}: {v}")

    print("\n== Unity data ==")
    unity_data = [n for n in names if n.startswith("assets/bin/Data/")]
    print(f"  assets/bin/Data entries: {len(unity_data)}")
    for n in unity_data:
        if "Managed" in n or "globalgamemanagers" in n or n.endswith(".assets") and "sharedassets" not in n:
            print(f"    {z.getinfo(n).file_size:10d}  {n}")

    dex_names = sorted(n for n in names if re.fullmatch(r"classes\d*\.dex", n))
    print(f"\n== dex ({len(dex_names)}) ==\n  {dex_names}")

    blobs = []
    for n in dex_names:
        blobs.append((n, z.read(n)))
    meta_name = next((n for n in names if n.endswith("global-metadata.dat")), None)
    meta = None
    if meta_name:
        if z.getinfo(meta_name).file_size <= 200 * 1024 * 1024:
            meta = z.read(meta_name)
            blobs.append((meta_name, meta))
            magic = int.from_bytes(meta[0:4], "little")
            version = int.from_bytes(meta[4:8], "little")
            print(f"\n== IL2CPP metadata ==\n  {meta_name}: {len(meta)} bytes, "
                  f"magic 0x{magic:08X}, version {version}")
        else:
            print(f"\n  (skipping {meta_name}: > 200 MB)")
    for i in infos:
        if i.filename.startswith("assets/") and i.file_size < 2 * 1024 * 1024 and \
                i.filename.lower().endswith((".json", ".txt", ".xml", ".html", ".js", ".csv")):
            blobs.append((i.filename, z.read(i.filename)))

    print("\n== keyword hits ==")
    for kw in KEYWORDS:
        total = 0
        snippet = ""
        for name, blob in blobs:
            count = blob.count(kw)
            if count:
                total += count
                if not snippet:
                    idx = blob.find(kw)
                    snippet = f"{name}: ...{printable(blob[max(0, idx - 50): idx + 70])}..."
        if total:
            print(f"  {kw.decode():16s} {total:6d}  {snippet}")

    print("\n== URL hosts ==")
    hosts = Counter()
    for name, blob in blobs:
        for m in HOST_RE.finditer(blob):
            hosts[m.group(1).decode("ascii", "replace")] += 1
    for host, n in hosts.most_common(40):
        print(f"  {n:5d}  {host}")

    print("\n== sample URLs ==")
    seen = set()
    for name, blob in blobs:
        for m in URL_RE.finditer(blob):
            u = m.group(0).decode("ascii", "replace")
            parts = u.split("/")
            host = parts[2] if len(parts) > 2 else u
            if host not in seen:
                seen.add(host)
                print(f"  {u[:140]}")
            if len(seen) >= 30:
                break

    print("\n== game dex classes (library prefixes skipped) ==")
    game_classes = Counter()
    for name, blob in blobs:
        if not name.endswith(".dex"):
            continue
        for m in DEX_CLASS_RE.finditer(blob):
            c = m.group(1).decode("ascii", "replace")
            if c.startswith(LIB_PREFIXES):
                continue
            game_classes[c] += 1
    for c, n in game_classes.most_common(80):
        print(f"  {n:5d}  {c}")

    if meta:
        print("\n== IL2CPP metadata identifiers (stash/level/monster/menu/item/save/shop/xp/coin/gold/gem) ==")
        idents = Counter()
        for m in IDENT_RE.finditer(meta):
            if INTEREST.search(m.group(0)):
                idents[m.group(0).decode("ascii", "replace")] += 1
        for ident, n in idents.most_common(140):
            print(f"  {n:5d}  {ident}")


if __name__ == "__main__":
    main()
