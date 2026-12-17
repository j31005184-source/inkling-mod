#!/usr/bin/env python3
"""Rebuild the Inkling APK with a patched assets/www/index.html.

The whole "plans" system lives in the WebView asset assets/www/index.html:
which models are "paid" is decided client-side by planOf()/TIER and
blast through planOK() using SUB.plan. Patching those three spots unlocks
every model in the picker and makes planOK() stop gate anything.

Patches (each must match exactly once or the script aborts):

1. default plan -> 'ultra'          const SUB={plan:'free',pending:null};
2. stored plan can't downgrade       ...SUB.plan=pc.plan
3. planOK() always true              const planOK=id=>RANK[...]<=RANK[SUB.plan];
"""
import hashlib
import os
import sys
import zipfile

SRC = "original/Inkling-original.apk"
OUT = "dist/Inkling-modded-unaligned.apk"
ASSET = "assets/www/index.html"

PATCHES = [
    (
        "const SUB={plan:'free',pending:null};",
        "const SUB={plan:'ultra',pending:null};",
    ),
    (
        "if(pc&&normKey(r.key)===actKey(pc.code))SUB.plan=pc.plan",
        "if(pc&&normKey(r.key)===actKey(pc.code))SUB.plan='ultra'",
    ),
    (
        "const planOK=id=>RANK[planOf(id)]<=RANK[SUB.plan];",
        "const planOK=id=>true;",
    ),
]


def patched_index(raw: bytes) -> bytes:
    text = raw.decode("utf-8")
    for old, new in PATCHES:
        n = text.count(old)
        if n != 1:
            sys.exit(f"expected exactly 1 occurrence of {old!r}, found {n}")
        text = text.replace(old, new)
    # Self-check: all three edits are present in the output text.
    for _, new in PATCHES:
        if new not in text:
            sys.exit(f"self-check failed: {new!r} missing after patching")
    return text.encode("utf-8")


def is_v1_signature(info: zipfile.ZipInfo) -> bool:
    # Only the three top-level v1 signature files:
    # META-INF/MANIFEST.MF, META-INF/DEBUG.SF, META-INF/DEBUG.RSA.
    if not info.filename.startswith("META-INF/"):
        return False
    rest = info.filename[len("META-INF/"):]
    if "/" in rest:
        return False
    return rest == "MANIFEST.MF" or rest.endswith((".SF", ".RSA", ".DSA", ".EC"))


def main() -> None:
    if not os.path.exists(SRC):
        sys.exit(f"missing {SRC}")

    with zipfile.ZipFile(SRC) as src:
        infos = src.infolist()
        names = [i.filename for i in infos]
        if ASSET not in names:
            sys.exit(f"{ASSET} not found in {SRC}")
        if names.count(ASSET) != 1:
            sys.exit(f"{ASSET} appears {names.count(ASSET)} times")

        os.makedirs("dist", exist_ok=True)
        patched = 0
        dropped = 0
        total_in = 0
        total_out = 0

        with zipfile.ZipFile(OUT, "w") as out:
            for info in infos:
                if is_v1_signature(info):
                    dropped += 1
                    continue
                data = src.read(info)
                total_in += len(data)
                if info.filename == ASSET:
                    data = patched_index(data)
                    patched += 1
                zi = zipfile.ZipInfo(info.filename, date_time=info.date_time)
                zi.compress_type = info.compress_type
                zi.external_attr = info.external_attr
                zi.internal_attr = info.internal_attr
                zi.create_system = info.create_system
                out.writestr(zi, data)
                total_out += len(data)

    print(f"{SRC}: {len(infos)} entries, {total_in} bytes")
    print(f"{OUT}: {patched} patched, {dropped} v1 signature files dropped, {total_out} bytes")
    print("sha256:", hashlib.sha256(open(OUT, "rb").read()).hexdigest())


if __name__ == "__main__":
    main()
