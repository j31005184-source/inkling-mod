#!/usr/bin/env python3
"""Check that libgtmenu.so is an arm64-v8a Android shared library built by gtag-mod.

Reads the ELF64 headers, dynamic section, dynsym and strings with plain Python
(no pyelftools) and exits non-zero on the first thing that is missing.
"""
import hashlib
import struct
import sys

REQUIRED_NEEDED = ["libEGL.so", "libGLESv2.so", "libGLESv3.so", "libandroid.so", "liblog.so", "libdl.so"]
REQUIRED_STRINGS = [
    b"libgtmenu",
    b"eglSwapBuffers",
    b"eglSwapBuffersWithDamageKHR",
    b"AInputQueue_getEvent",
    b"AInputQueue_preDispatchEvent",
    b"GorillaLocomotion",
    b"maxArmLength",
    b"maxJumpSpeed",
    b"jumpMultiplier",
    b"libil2cpp.so",
    b"SPEED BOOST",
    b"LONG ARMS",
    b"GORILLA TAG MENU",
]
SHT_DYNAMIC = 6
SHT_DYNSYM = 11
SHT_INIT_ARRAY = 14
DT_NULL = 0
DT_NEEDED = 1
DT_SONAME = 14


def cstr(data, offset):
    end = data.find(b"\0", offset)
    if end < 0:
        end = len(data)
    return data[offset:end].decode("utf-8", "replace")


def main():
    path = sys.argv[1] if len(sys.argv) > 1 else "dist/libgtmenu.so"
    with open(path, "rb") as f:
        data = f.read()

    if data[:4] != b"\x7fELF":
        sys.exit(f"{path}: not an ELF file")
    if data[4] != 2 or data[5] != 1:
        sys.exit(f"{path}: not ELF64 little-endian")
    e_type, e_machine = struct.unpack_from("<HH", data, 16)
    if e_type != 3:
        sys.exit(f"{path}: not a shared library (e_type={e_type})")
    if e_machine != 183:
        sys.exit(f"{path}: not aarch64 (e_machine={e_machine})")

    e_shoff = struct.unpack_from("<Q", data, 40)[0]
    e_shentsize, e_shnum = struct.unpack_from("<HH", data, 58)
    sections = []
    for i in range(e_shnum):
        off = e_shoff + i * e_shentsize
        sh_name, sh_type = struct.unpack_from("<II", data, off)
        sh_flags, sh_addr, sh_offset, sh_size = struct.unpack_from("<QQQQ", data, off + 8)
        sh_link, sh_info = struct.unpack_from("<II", data, off + 40)
        sh_entsize = struct.unpack_from("<Q", data, off + 56)[0]
        sections.append({
            "name_off": sh_name,
            "type": sh_type,
            "addr": sh_addr,
            "offset": sh_offset,
            "size": sh_size,
            "link": sh_link,
            "entsize": sh_entsize,
        })

    e_shstrndx = struct.unpack_from("<H", data, 62)[0]
    shstr = sections[e_shstrndx]
    shstr_data = data[shstr["offset"]:shstr["offset"] + shstr["size"]]
    for sec in sections:
        sec["name"] = cstr(shstr_data, sec["name_off"])

    by_name = {sec["name"]: sec for sec in sections}
    for needed_sec in (".dynsym", ".dynstr", ".dynamic", ".init_array"):
        if needed_sec not in by_name:
            sys.exit(f"{path}: missing section {needed_sec}")

    dynsym = by_name[".dynsym"]
    dynstr_sec = by_name[".dynstr"]
    dynstr_data = data[dynstr_sec["offset"]:dynstr_sec["offset"] + dynstr_sec["size"]]
    dynamic = by_name[".dynamic"]

    needed = []
    soname = None
    off = dynamic["offset"]
    end = off + dynamic["size"]
    while off + 16 <= end:
        tag, val = struct.unpack_from("<QQ", data, off)
        if tag == DT_NULL:
            break
        if tag == DT_NEEDED:
            needed.append(cstr(dynstr_data, val))
        elif tag == DT_SONAME:
            soname = cstr(dynstr_data, val)
        off += 16

    missing_needed = [n for n in REQUIRED_NEEDED if n not in needed]
    if missing_needed:
        sys.exit(f"{path}: missing DT_NEEDED entries: {missing_needed} (has {needed})")
    if "libc++_shared.so" in needed:
        sys.exit(f"{path}: must not depend on libc++_shared.so")

    init_array = by_name[".init_array"]
    if init_array["size"] == 0:
        sys.exit(f"{path}: .init_array is empty (no library constructor)")

    dynsym_names = []
    defined = []
    off = dynsym["offset"]
    end = off + dynsym["size"]
    while off + 24 <= end:
        st_name, st_info, st_other, st_shndx = struct.unpack_from("<IBBH", data, off)
        st_value, st_size = struct.unpack_from("<QQ", data, off + 8)
        name = cstr(dynstr_data, st_name) if st_name else ""
        if name:
            dynsym_names.append(name)
            if st_shndx != 0:
                defined.append(name)
        off += 24

    if "JNI_OnLoad" not in defined or not any(n.startswith("JNI_OnLoad") for n in defined):
        sys.exit(f"{path}: JNI_OnLoad is not exported")
    if not defined:
        sys.exit(f"{path}: dynsym has no defined symbols")

    missing_strings = [s.decode() for s in REQUIRED_STRINGS if s not in data]
    if missing_strings:
        sys.exit(f"{path}: missing strings: {missing_strings}")

    print(f"OK: {path} ({len(data)} bytes)")
    print(f"  ELF64 aarch64 shared library, soname={soname}")
    print(f"  needed: {', '.join(needed)}")
    print(f"  defined dynsym symbols: {len(defined)} (has JNI_OnLoad)")
    print(f"  .init_array: {init_array['size']} bytes")
    print(f"  sha256: {hashlib.sha256(data).hexdigest()}")


if __name__ == "__main__":
    main()
