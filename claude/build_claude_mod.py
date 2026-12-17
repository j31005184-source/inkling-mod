#!/usr/bin/env python3
"""Build the modded Claude APK.

Patch (one method, verified against the jadx output of this exact build):
  c82.cf.H(Lc82/dt;)Lc82/g9   -- the single mapping from account tags
  ("raven" -> RAVEN, "claude_max" -> MAX, "claude_pro" -> PRO, else FREE)
becomes a constant `MAX`.

Steps: download APK (GoFile + guest cookie), find the dex holding c82/cf,
baksmali it, patch c82/cf.smali, smali it back, rebuild the zip (same entry
properties, v1 signature files dropped), zipalign -p 4, apksigner v2/v3 sign,
verify, and re-disassemble the patched dex to show the new H method.
"""
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import urllib.request
import zipfile

APK_URL = "https://store-eu-par-20.gofile.io/download/web/b9fc2c57-e9bb-424c-adfe-46bb6657bb07/Claude.apk"
APK = "claude/Claude.apk"
UA = "Mozilla/5.0 (Linux; Android 15) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Mobile Safari/537.36"
GUEST_TOKEN = "QW1yNkBy7MdQVrmtkcHnZMeuJ2ZJmuZq"

TOOLS = "claude/tools"
WORK = "claude/work"
SMALI = "claude/smali"
VERIFY = "claude/verify"
PATCHED = "claude/work/classes-patched.dex"
OUT = "dist/Claude-modded.apk"

CLASS_DESC = b"Lc82/cf;"
METHOD_PAT = re.compile(r"\.method [^\n]* H\(Lc82/dt;\)Lc82/g9;\n.*?\.end method", re.S)
MAX_FIELD_PAT = re.compile(
    r'const-string v\d+, "claude_max".*?sget-object v\d+, Lc82/g9;->(\w+):Lc82/g9;',
    re.S,
)
NEW_METHOD_TMPL = (
    ".method public static final H(Lc82/dt;)Lc82/g9;\n"
    "    .locals 1\n"
    "\n"
    "    sget-object v0, Lc82/g9;->{field}:Lc82/g9;\n"
    "\n"
    "    return-object v0\n"
    ".end method"
)


def dl(url, path, extra=None):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    req = urllib.request.Request(url, headers={"User-Agent": UA, **(extra or {})})
    with urllib.request.urlopen(req, timeout=600) as r, open(path, "wb") as f:
        shutil.copyfileobj(r, f)


def run(cmd, check=True, tail=4000):
    print("$", " ".join(cmd))
    p = subprocess.run(cmd, capture_output=True, text=True)
    print("rc", p.returncode)
    if p.stdout:
        print(p.stdout[-tail:])
    if p.stderr:
        print(p.stderr[-tail:])
    if check and p.returncode != 0:
        sys.exit("command failed: " + " ".join(cmd))
    return p


def ensure_apk():
    if os.path.exists(APK) and os.path.getsize(APK) > 70000000:
        return
    dl(APK_URL, APK, {"Referer": "https://gofile.io/", "Cookie": f"accountToken={GUEST_TOKEN}"})
    print("apk", os.path.getsize(APK), "bytes")


def ensure_tools():
    os.makedirs(TOOLS, exist_ok=True)
    baksmali = os.path.join(TOOLS, "baksmali.jar")
    smali = os.path.join(TOOLS, "smali.jar")
    if os.path.exists(baksmali) and os.path.exists(smali):
        return baksmali, smali
    req = urllib.request.Request(
        "https://api.github.com/repos/baksmali/smali/releases/latest",
        headers={"User-Agent": UA, "Accept": "application/vnd.github+json"},
    )
    with urllib.request.urlopen(req, timeout=60) as r:
        rel = json.load(r)
    print("smali release:", rel.get("tag_name"))
    urls = {a["name"]: a["browser_download_url"] for a in rel.get("assets", [])}
    bk = next((u for n, u in urls.items() if n.startswith("baksmali-") and n.endswith("-fat.jar")), None)
    sm = next((u for n, u in urls.items() if n.startswith("smali-") and n.endswith("-fat.jar")), None)
    if not bk or not sm:
        sys.exit("missing fat jars: " + ", ".join(sorted(urls)))
    dl(bk, baksmali)
    dl(sm, smali)
    print("tools:", os.path.getsize(baksmali), os.path.getsize(smali))
    return baksmali, smali


def defines_class(blob: bytes, want: bytes) -> bool:
    """True when this dex's class_defs list a class descriptor == want."""
    import struct

    def u32(o):
        return struct.unpack_from("<I", blob, o)[0]

    class_defs_size = u32(96)
    class_defs_off = u32(100)
    type_ids_off = u32(68)
    string_ids_off = u32(60)

    def type_desc(tidx):
        st_idx = u32(type_ids_off + tidx * 4)
        so = u32(string_ids_off + st_idx * 4)
        p = so
        while blob[p] & 0x80:  # uleb128 utf16 length
            p += 1
        p += 1
        return blob[p:p + len(want)]

    for i in range(class_defs_size):
        cd = class_defs_off + i * 32
        if type_desc(u32(cd)) == want:
            return True
    return False


def find_dex(z):
    defining = []
    referencing = []
    for info in z.infolist():
        if not re.fullmatch(r"classes\d*\.dex", info.filename):
            continue
        data = z.read(info)
        if CLASS_DESC in data:
            referencing.append(info.filename)
        if defines_class(data, CLASS_DESC):
            defining.append((info.filename, len(data)))
    print("dex referencing c82/cf:", referencing)
    print("dex DEFINING c82/cf:", defining)
    if len(defining) != 1:
        sys.exit("expected exactly one dex defining Lc82/cf;, got " + repr(defining))
    return defining[0][0]


def main():
    ensure_apk()
    baksmali, smali = ensure_tools()

    blob = open(APK, "rb").read()
    print("apk md5:", hashlib.md5(blob).hexdigest())

    with zipfile.ZipFile(APK) as z:
        dex_name = find_dex(z)
        os.makedirs(WORK, exist_ok=True)
        dex_path = os.path.join(WORK, "classes.dex")
        with open(dex_path, "wb") as f:
            f.write(z.read(dex_name))
        print("extracted", dex_name, "->", dex_path)

    shutil.rmtree(SMALI, ignore_errors=True)
    run(["java", "-jar", baksmali, "d", dex_path, "-o", SMALI])

    smali_file = os.path.join(SMALI, "c82", "cf.smali")
    if not os.path.exists(smali_file):
        sys.exit("c82/cf.smali not produced by baksmali")
    text = open(smali_file, encoding="utf-8").read()
    m = METHOD_PAT.search(text)
    if not m:
        for line in text.splitlines():
            if " H(" in line:
                print("cand:", line)
        sys.exit("method H(Lc82/dt;)Lc82/g9; not found in c82/cf.smali")
    print("original method:")
    print(m.group(0)[:1500])
    # The enum fields are obfuscated (CK/CJ/CH/CG): take the MAX field name
    # from the original "claude_max" branch instead of assuming the name.
    fm = MAX_FIELD_PAT.search(m.group(0))
    if not fm:
        sys.exit("could not find the claude_max -> enum field branch in H")
    max_field = fm.group(1)
    g9_smali = open(os.path.join(SMALI, "c82", "g9.smali"), encoding="utf-8").read()
    if f"Lc82/g9;->{max_field}:Lc82/g9;" not in g9_smali:
        sys.exit(f"g9.smali has no field {max_field}")
    new_method = NEW_METHOD_TMPL.format(field=max_field)
    print("MAX enum field:", max_field)
    print("g9 fields:", re.findall(r"\.field [^\n]+", g9_smali)[:20])
    patched_text = text[:m.start()] + new_method + text[m.end():]
    open(smali_file, "w", encoding="utf-8").write(patched_text)
    print("patched c82/cf.smali: H ->", new_method.replace("\n", " | "))

    run(["java", "-jar", smali, "a", SMALI, "-o", PATCHED])
    print("patched dex:", os.path.getsize(PATCHED), "bytes")

    os.makedirs("dist", exist_ok=True)

    def is_v1(info):
        if not info.filename.startswith("META-INF/"):
            return False
        rest = info.filename[len("META-INF/"):]
        if "/" in rest:
            return False
        return rest == "MANIFEST.MF" or rest.endswith((".SF", ".RSA", ".DSA", ".EC"))

    dropped = 0
    with zipfile.ZipFile(APK) as z, zipfile.ZipFile(OUT, "w") as out:
        for info in z.infolist():
            if is_v1(info):
                dropped += 1
                continue
            data = z.read(info)
            if info.filename == dex_name:
                data = open(PATCHED, "rb").read()
            zi = zipfile.ZipInfo(info.filename, date_time=info.date_time)
            zi.compress_type = info.compress_type
            zi.external_attr = info.external_attr
            zi.internal_attr = info.internal_attr
            zi.create_system = info.create_system
            out.writestr(zi, data)
    print("rebuilt", OUT, "dropped v1 sigs:", dropped)

    sdk = os.environ.get("ANDROID_HOME", "/usr/local/lib/android/sdk")
    bt_dir = os.path.join(sdk, "build-tools")
    bt = sorted(os.listdir(bt_dir), key=lambda s: [int(x) for x in re.findall(r"\d+", s)])[-1]
    zipalign = os.path.join(bt_dir, bt, "zipalign")
    apksigner = os.path.join(bt_dir, bt, "apksigner")
    print("build-tools:", bt)

    run([zipalign, "-p", "-f", "4", OUT, "dist/Claude-aligned.apk"])
    run(["keytool", "-genkeypair", "-keystore", "claude/signing.jks", "-storepass", "claude",
         "-keypass", "claude", "-alias", "claude", "-keyalg", "RSA", "-keysize", "2048",
         "-validity", "10000", "-dname", "CN=Claude Mod"], check=False)
    run([apksigner, "sign", "--ks", "claude/signing.jks", "--ks-pass", "pass:claude",
         "--key-pass", "pass:claude", "--v1-signing-enabled", "false",
         "--v2-signing-enabled", "true", "--v3-signing-enabled", "true",
         "--out", "dist/Claude-modded.apk", "dist/Claude-aligned.apk"])
    run([apksigner, "verify", "--verbose", "--print-certs", "dist/Claude-modded.apk"])
    run([zipalign, "-c", "4", "dist/Claude-modded.apk"])

    # Re-disassemble the patched dex and show the H method as proof.
    shutil.rmtree(VERIFY, ignore_errors=True)
    with zipfile.ZipFile("dist/Claude-modded.apk") as z:
        open(os.path.join(WORK, "verify.dex"), "wb").write(z.read(dex_name))
    run(["java", "-jar", baksmali, "d", os.path.join(WORK, "verify.dex"), "-o", VERIFY])
    vt = open(os.path.join(VERIFY, "c82", "cf.smali"), encoding="utf-8").read()
    m = METHOD_PAT.search(vt)
    print("verified H method in signed apk dex:")
    print(m.group(0) if m else "NOT FOUND")
    if not m or f"Lc82/g9;->{max_field}:Lc82/g9;" not in m.group(0):
        sys.exit("verification failed: patched H does not load the MAX enum field")

    out_blob = open("dist/Claude-modded.apk", "rb").read()
    print("modded size:", len(out_blob))
    print("modded sha256:", hashlib.sha256(out_blob).hexdigest())
    print("modded md5:", hashlib.md5(out_blob).hexdigest())


if __name__ == "__main__":
    main()
