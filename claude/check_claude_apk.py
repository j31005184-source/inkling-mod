#!/usr/bin/env python3
"""Tiny check of Claude.apk: native libs, split fields, and uses-sdk values."""
import os
import re
import struct
import sys
import urllib.request
import zipfile

APK = "claude/Claude.apk"
URL = "https://store-eu-par-20.gofile.io/download/web/b9fc2c57-e9bb-424c-adfe-46bb6657bb07/Claude.apk"
UA = "Mozilla/5.0 (Linux; Android 15) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Mobile Safari/537.36"
GUEST_TOKEN = "QW1yNkBy7MdQVrmtkcHnZMeuJ2ZJmuZq"


def ensure_apk():
    if os.path.exists(APK) and os.path.getsize(APK) > 70000000:
        return
    os.makedirs("claude", exist_ok=True)
    req = urllib.request.Request(URL, headers={"User-Agent": UA, "Referer": "https://gofile.io/",
                                               "Cookie": f"accountToken={GUEST_TOKEN}"})
    with urllib.request.urlopen(req, timeout=600) as r, open(APK, "wb") as f:
        while True:
            chunk = r.read(1 << 20)
            if not chunk:
                break
            f.write(chunk)


def parse_string_pool(b):
    u16 = lambda o: struct.unpack_from("<H", b, o)[0]
    u32 = lambda o: struct.unpack_from("<I", b, o)[0]
    strings, pos, utf8 = [], 8, False
    while pos + 8 <= len(b):
        ctype, hsz, csz = u16(pos), u16(pos + 2), u32(pos + 4)
        if csz < 8:
            break
        if ctype == 0x0001:
            cnt = u32(pos + 8)
            flags = u32(pos + 16)
            sstart = u32(pos + 20)
            utf8 = bool(flags & 0x100)
            sp = pos + sstart
            for i in range(cnt):
                o = u32(pos + 28 + i * 4)
                p = sp + o
                if utf8:
                    for _ in range(2):  # utf16 len then utf8 len (uleb128)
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
    return strings, utf8


def manifest_nodes(b):
    u16 = lambda o: struct.unpack_from("<H", b, o)[0]
    u32 = lambda o: struct.unpack_from("<I", b, o)[0]
    strings, _ = parse_string_pool(b)
    pos, out = 8, []
    while pos + 8 <= len(b):
        ctype, hsz, csz = u16(pos), u16(pos + 2), u32(pos + 4)
        if csz < 8:
            break
        if ctype == 0x0102:
            name = strings[u32(pos + 20)]
            a_start = u16(pos + 24)
            a_size = u16(pos + 26)
            a_count = u16(pos + 28)
            attrs = []
            for i in range(a_count):
                a = pos + 16 + a_start + i * a_size
                attrs.append({
                    "off": a,
                    "name": strings[u32(a + 4)],
                    "raw": struct.unpack_from("<i", b, a + 8)[0],
                    "dt": b[a + 15],
                    "data": u32(a + 16),
                })
            out.append((name, attrs))
        pos += csz
    return out


def main():
    ensure_apk()
    z = zipfile.ZipFile(APK)
    libs = [(i.filename, i.file_size) for i in z.infolist() if i.filename.startswith("lib/")]
    print("lib/ entries:", len(libs))
    for n, s in libs[:25]:
        print("  ", n, s)
    abis = sorted({n.split("/")[1] for n, _ in libs if len(n.split("/")) > 2})
    print("ABIs:", abis)
    sos = [(i.filename, i.file_size) for i in z.infolist() if i.filename.endswith(".so")]
    print("all .so entries:", len(sos), "examples:", sos[:10])

    man = z.read("AndroidManifest.xml")
    print("manifest bytes:", len(man), "head:", list(man[:8]))
    pos, i = 8, 0
    while pos + 8 <= len(man) and i < 40:
        ctype = struct.unpack_from("<H", man, pos)[0]
        hsz = struct.unpack_from("<H", man, pos + 2)[0]
        csz = struct.unpack_from("<I", man, pos + 4)[0]
        print("chunk", i, "pos", pos, "type", hex(ctype), "hsz", hsz, "sz", csz)
        if csz < 8:
            break
        pos += csz
        i += 1
    nodes = manifest_nodes(man)
    print("nodes:", len(nodes))
    sp, u8 = parse_string_pool(man)
    print("pool count:", len(sp), "utf8:", u8)
    for name, attrs in nodes:
        if name == "application":
            for a in attrs:
                if a["name"] in ("testOnly", "debuggable", "extractNativeLibs", "label",
                                 "name", "isSplitRequired", "appComponentFactory"):
                    v = a["data"]
                    if a["dt"] == 3 and v < len(sp):
                        v = sp[v]
                    print("   app:", a["name"], "dt=%d" % a["dt"], "=", v)
    for name, attrs in nodes:
        if name in ("manifest", "uses-sdk"):
            print("== <" + name + ">")
            for a in attrs:
                v = a["data"]
                if a["dt"] == 3:
                    v = "<string idx %d>" % v
                print("   ", a["name"], "dt=%d" % a["dt"], "=", v, " raw=", a["raw"])


if __name__ == "__main__":
    main()
