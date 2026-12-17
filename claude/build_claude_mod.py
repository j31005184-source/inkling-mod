#!/usr/bin/env python3
"""Build the modded Claude APK (and a Waydroid-compatible variant).

Patch (verified against the jadx output of this exact build):
  c82.cf.H(Lc82/dt;)Lc82/g9   -- the single mapping from account tags
  ("raven" -> RAVEN, "claude_max" -> MAX, "claude_pro" -> PRO, else FREE)
becomes a constant `MAX` (field CJ, taken from the original claude_max branch).

Waydroid variant additionally patches AndroidManifest.xml in place (AXML):
  - uses-sdk minSdkVersion 32 -> 30  (Waydroid LineageOS 18.1 = Android 11)
  - manifest requiredSplitTypes "base__abi,base__density" -> "" (base APK only:
    there are no lib/*.so in it at all, the ABI/density splits are missing)

Steps: download APK (GoFile + guest cookie), find the dex defining c82/cf,
baksmali it, patch c82/cf.smali, smali it back, rebuild the zip (same entry
properties, v1 signature files dropped), zipalign -p 4, apksigner v3 sign,
verify, and re-disassemble the patched dex to show the new H method.
"""
import hashlib
import json
import os
import re
import shutil
import struct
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

MOD_APK = "dist/Claude-modded.apk"
WD_APK = "dist/Claude-modded-waydroid.apk"
ARM64_APK = "dist/Claude-modded-arm64.apk"
WAYDROID_MIN_SDK = 30
ARM64_MIN_SDK = 29  # Galaxy S20 shipped Android 10 (API 29)
LIBS_DIR = "claude/libs"  # optional: <abi>/lib*.so to bundle as lib/<abi>/...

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


def parse_pool(b):
    """AXML string pool -> (strings, utf8_flag, starts of each string's length field)."""
    def u16(o):
        return struct.unpack_from("<H", b, o)[0]

    def u32(o):
        return struct.unpack_from("<I", b, o)[0]

    strings, starts, pos, utf8 = [], [], 8, False
    while pos + 8 <= len(b):
        ctype, csz = u16(pos), u32(pos + 4)
        if csz < 8:
            break
        if ctype == 0x0001:
            cnt = u32(pos + 8)
            flags = u32(pos + 16)
            sstart = u32(pos + 20)
            utf8 = bool(flags & 0x100)
            sp = pos + sstart
            for i in range(cnt):
                p = sp + u32(pos + 28 + i * 4)
                starts.append(p)
                if utf8:
                    for _ in range(2):  # uleb128 utf16 len, then uleb128 utf8 len
                        while True:
                            x = b[p]
                            p += 1
                            if x < 0x80:
                                break
                    end = p
                    while b[end] != 0:
                        end += 1
                    strings.append(b[p:end].decode("utf-8", "replace"))
                else:
                    n = b[p] | (b[p + 1] << 8)
                    p += 2
                    if n & 0x8000:
                        n = ((n & 0x7FFF) << 16) | (b[p] | (b[p + 1] << 8))
                        p += 2
                    strings.append(b[p:p + n * 2].decode("utf-16le", "replace"))
        pos += csz
    return strings, utf8, starts


def patch_manifest(b, min_sdk):
    """AXML patch: minSdkVersion -> min_sdk, remove requiredSplitTypes,
    testOnly -> false.

    Works on a bytearray and reads/writes through it: deleting an attribute
    shifts the rest of the file, so every later offset comes from `out`.
    """
    def u16(o):
        return struct.unpack_from("<H", out, o)[0]

    def u32(o):
        return struct.unpack_from("<I", out, o)[0]

    strings, _utf8, _starts = parse_pool(b)
    out = bytearray(b)
    changes = []
    pos = 8
    while pos + 8 <= len(out):
        ctype, csz = u16(pos), u32(pos + 4)
        if csz < 8:
            break
        if ctype == 0x0102:
            name = strings[u32(pos + 20)]
            a_start = u16(pos + 24)
            a_size = u16(pos + 26)
            a_count = u16(pos + 28)
            i = 0
            while i < a_count:
                a = pos + 16 + a_start + i * a_size
                an = strings[u32(a + 4)]
                dt = out[a + 15]
                data = u32(a + 16)
                if name == "uses-sdk" and an == "minSdkVersion" and dt == 0x10:
                    struct.pack_into("<I", out, a + 16, min_sdk)
                    changes.append(f"minSdkVersion {data} -> {min_sdk}")
                elif name == "manifest" and an == "requiredSplitTypes" and dt == 0x03:
                    # Remove the attribute itself: an empty requiredSplitTypes
                    # string or missing splits are rejected as invalid.
                    del out[a:a + a_size]
                    struct.pack_into("<H", out, pos + 28, a_count - 1)
                    struct.pack_into("<I", out, pos + 4, csz - a_size)
                    csz -= a_size
                    a_count -= 1
                    changes.append(f"requiredSplitTypes {strings[data]!r} removed")
                    continue  # next attribute now starts at the same offset
                elif name == "application" and an == "testOnly" and dt == 0x12 and data != 0:
                    # test-only APKs are refused as "package appears to be invalid".
                    struct.pack_into("<I", out, a + 16, 0)
                    changes.append("testOnly true -> false")
                i += 1
        pos += csz
    if changes:
        struct.pack_into("<I", out, 4, len(out))  # XML top-level chunk size = file size
    return bytes(out), changes


def manifest_attrs(b):
    def u16(o):
        return struct.unpack_from("<H", b, o)[0]

    def u32(o):
        return struct.unpack_from("<I", b, o)[0]

    strings, _utf8, _starts = parse_pool(b)
    out = {}
    pos = 8
    while pos + 8 <= len(b):
        ctype, csz = u16(pos), u32(pos + 4)
        if csz < 8:
            break
        if ctype == 0x0102:
            name = strings[u32(pos + 20)]
            if name in ("manifest", "uses-sdk"):
                a_start = u16(pos + 24)
                a_size = u16(pos + 26)
                a_count = u16(pos + 28)
                attrs = out.setdefault(name, {})
                for i in range(a_count):
                    a = pos + 16 + a_start + i * a_size
                    an = strings[u32(a + 4)]
                    dt = b[a + 15]
                    data = u32(a + 16)
                    attrs[an] = strings[data] if dt == 0x03 and data < len(strings) else data
        pos += csz
    return out


def is_v1(info):
    if not info.filename.startswith("META-INF/"):
        return False
    rest = info.filename[len("META-INF/"):]
    if "/" in rest:
        return False
    return rest == "MANIFEST.MF" or rest.endswith((".SF", ".RSA", ".DSA", ".EC"))


def rebuild_apk(replacements, out_path, libs=None):
    dropped = 0
    with zipfile.ZipFile(APK) as z, zipfile.ZipFile(out_path, "w", zipfile.ZIP_DEFLATED) as out:
        for info in z.infolist():
            if is_v1(info):
                dropped += 1
                continue
            data = replacements[info.filename] if info.filename in replacements else z.read(info)
            zi = zipfile.ZipInfo(info.filename, date_time=info.date_time)
            zi.compress_type = info.compress_type
            zi.external_attr = info.external_attr
            zi.internal_attr = info.internal_attr
            zi.create_system = info.create_system
            out.writestr(zi, data)
        for name, data in (libs or {}).items():
            # Native libs stay uncompressed so zipalign -p can page-align them.
            zi = zipfile.ZipInfo(name)
            zi.compress_type = zipfile.ZIP_STORED
            zi.external_attr = 0o644 << 16
            out.writestr(zi, data)
    print("rebuilt", out_path, "dropped v1 sigs:", dropped, "extra libs:", len(libs or {}))


def collect_libs():
    """claude/libs/<abi>/lib*.so -> {'lib/<abi>/lib*.so': bytes}."""
    out = {}
    if not os.path.isdir(LIBS_DIR):
        return out
    for root, _dirs, files in os.walk(LIBS_DIR):
        for fn in files:
            p = os.path.join(root, fn)
            rel = os.path.relpath(p, LIBS_DIR).replace(os.sep, "/")
            if not rel.split("/")[0].startswith(("arm64-v8a", "armeabi-v7a", "x86_64", "x86")):
                continue
            out["lib/" + rel] = open(p, "rb").read()
    return out


def sign_and_verify(unaligned, aligned, signed, zipalign, apksigner, aapt2):
    run([zipalign, "-p", "-f", "4", unaligned, aligned])
    run(["keytool", "-genkeypair", "-keystore", "claude/signing.jks", "-storepass", "claude",
         "-keypass", "claude", "-alias", "claude", "-keyalg", "RSA", "-keysize", "2048",
         "-validity", "10000", "-dname", "CN=Claude Mod"], check=False)
    # v1 + v2 + v3 with min-sdk 23: apksigner otherwise writes only the v3
    # block for minSdk >= 28, and some Samsung installers call that invalid.
    run([apksigner, "sign", "--ks", "claude/signing.jks", "--ks-pass", "pass:claude",
         "--key-pass", "pass:claude", "--min-sdk-version", "23",
         "--v1-signing-enabled", "true", "--v2-signing-enabled", "true",
         "--v3-signing-enabled", "true", "--out", signed, aligned])
    run([apksigner, "verify", "--verbose", "--print-certs", "--min-sdk-version", "23", signed])
    run([zipalign, "-c", "4", signed])
    with zipfile.ZipFile(signed) as z:
        bad = z.testzip()
        print("  zip test:", "OK" if bad is None else f"BAD entry {bad}")
        if bad is not None:
            sys.exit("zip integrity failed")
    p = subprocess.run([aapt2, "dump", "badging", signed], capture_output=True, text=True)
    for line in p.stdout.splitlines():
        if line.startswith(("package:", "minSdkVersion", "targetSdkVersion", "native-code")):
            print("  badging:", line)
    p = subprocess.run([aapt2, "dump", "xmltree", "--file", "AndroidManifest.xml", signed],
                       capture_output=True, text=True)
    print("  xmltree rc", p.returncode)
    shown = 0
    for line in p.stdout.splitlines():
        if any(k in line for k in ("minSdkVersion", "splitTypes", "splitTypes", "package=")) \
                and shown < 12:
            print("  xmltree:", line.strip()[:200])
            shown += 1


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
    patched_dex = open(PATCHED, "rb").read()

    os.makedirs("dist", exist_ok=True)
    sdk = os.environ.get("ANDROID_HOME", "/usr/local/lib/android/sdk")
    bt_dir = os.path.join(sdk, "build-tools")
    bt = sorted(os.listdir(bt_dir), key=lambda s: [int(x) for x in re.findall(r"\d+", s)])[-1]
    zipalign = os.path.join(bt_dir, bt, "zipalign")
    apksigner = os.path.join(bt_dir, bt, "apksigner")
    aapt2 = os.path.join(bt_dir, bt, "aapt2")
    print("build-tools:", bt)

    # 1) MOD_APK: dex patch only.
    rebuild_apk({dex_name: patched_dex}, "dist/Claude-unaligned.apk")
    sign_and_verify("dist/Claude-unaligned.apk", "dist/Claude-aligned.apk", MOD_APK,
                    zipalign, apksigner, aapt2)

    # 2) WD_APK (Waydroid): dex patch + manifest minSdk/split patch.
    with zipfile.ZipFile(APK) as z:
        man = z.read("AndroidManifest.xml")
    print("manifest before:", manifest_attrs(man))
    man2, changes = patch_manifest(man, WAYDROID_MIN_SDK)
    print("manifest patch:", changes)
    print("manifest after:", manifest_attrs(man2))
    rebuild_apk({dex_name: patched_dex, "AndroidManifest.xml": man2}, "dist/Claude-wd-unaligned.apk")
    sign_and_verify("dist/Claude-wd-unaligned.apk", "dist/Claude-wd-aligned.apk", WD_APK,
                    zipalign, apksigner, aapt2)

    # 3) ARM64_APK (native arm64 phones, e.g. Galaxy S20): dex patch +
    #    manifest minSdk 29 + requiredSplitTypes cleared + optional bundled
    #    arm64-v8a native libs from claude/libs.
    libs = collect_libs()
    print("bundled libs:", sorted(libs))
    man3, changes3 = patch_manifest(man, ARM64_MIN_SDK)
    print("arm64 manifest patch:", changes3)
    print("arm64 manifest after:", manifest_attrs(man3))
    rebuild_apk({dex_name: patched_dex, "AndroidManifest.xml": man3}, "dist/Claude-arm64-unaligned.apk",
                libs=libs)
    sign_and_verify("dist/Claude-arm64-unaligned.apk", "dist/Claude-arm64-aligned.apk", ARM64_APK,
                    zipalign, apksigner, aapt2)

    # Re-disassemble the patched dex from the signed APK and show H as proof.
    shutil.rmtree(VERIFY, ignore_errors=True)
    with zipfile.ZipFile(MOD_APK) as z:
        open(os.path.join(WORK, "verify.dex"), "wb").write(z.read(dex_name))
    run(["java", "-jar", baksmali, "d", os.path.join(WORK, "verify.dex"), "-o", VERIFY])
    vt = open(os.path.join(VERIFY, "c82", "cf.smali"), encoding="utf-8").read()
    m = METHOD_PAT.search(vt)
    print("verified H method in signed apk dex:")
    print(m.group(0) if m else "NOT FOUND")
    if not m or f"Lc82/g9;->{max_field}:Lc82/g9;" not in m.group(0):
        sys.exit("verification failed: patched H does not load the MAX enum field")

    for path in (MOD_APK, WD_APK, ARM64_APK):
        b = open(path, "rb").read()
        print(path, "size:", len(b))
        print(path, "sha256:", hashlib.sha256(b).hexdigest())
        print(path, "md5:", hashlib.md5(b).hexdigest())


if __name__ == "__main__":
    main()
