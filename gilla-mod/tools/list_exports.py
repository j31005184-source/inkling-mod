#!/usr/bin/env python3
"""List dynamic-symbol exports of Gilla's native libs (is il2cpp_* exported?)."""
import struct
import sys
import zipfile


def cstr(data, off):
    end = data.find(b"\0", off)
    if end < 0:
        end = len(data)
    return data[off:end].decode("utf-8", "replace")


def dynsyms(data):
    if data[:4] != b"\x7fELF" or data[4] != 2:
        return []
    e_shoff = struct.unpack_from("<Q", data, 40)[0]
    e_shentsize, e_shnum = struct.unpack_from("<HH", data, 58)
    if not e_shoff or not e_shnum:
        return []
    sections = []
    for i in range(e_shnum):
        off = e_shoff + i * e_shentsize
        sh_name, sh_type = struct.unpack_from("<II", data, off)
        sh_offset, sh_size = struct.unpack_from("<QQ", data, off + 24)
        sh_link, sh_info = struct.unpack_from("<II", data, off + 40)
        sh_entsize = struct.unpack_from("<Q", data, off + 56)[0]
        sections.append((sh_type, sh_offset, sh_size, sh_link, sh_entsize))
    out = []
    for sh_type, sh_offset, sh_size, sh_link, sh_entsize in sections:
        if sh_type != 11:  # SHT_DYNSYM
            continue
        _, str_off, str_size, _, _ = sections[sh_link]
        strtab = data[str_off:str_off + str_size]
        step = sh_entsize or 24
        pos = sh_offset
        end = sh_offset + sh_size
        while pos + 24 <= end:
            st_name, st_info, st_other, st_shndx = struct.unpack_from("<IBBH", data, pos)
            st_value = struct.unpack_from("<Q", data, pos + 8)[0]
            pos += step
            if st_shndx == 0 or st_name == 0:
                continue
            name = cstr(strtab, st_name) if st_name < len(strtab) else ""
            if name:
                out.append((name, st_value))
    return out


def main():
    apk = sys.argv[1] if len(sys.argv) > 1 else "/tmp/gilla.apk"
    z = zipfile.ZipFile(apk)
    for name in ["lib/arm64-v8a/libil2cpp.so", "lib/arm64-v8a/libgmw.so", "lib/arm64-v8a/libunity.so"]:
        if name not in z.namelist():
            continue
        data = z.read(name)
        syms = dynsyms(data)
        names = [s for s, _ in syms]
        il2 = [s for s in names if "il2cpp" in s]
        domain = [s for s in names if "domain" in s.lower()]
        gmw = [s for s in names if "gmw" in s.lower() or "Gilla" in s or "Meta" in s]
        print(f"\n== {name}: {len(syms)} defined dynsym exports, {len(il2)} with 'il2cpp' ==")
        for s in il2[:160]:
            print("  ", s)
        print(f"  -- 'domain' symbols ({len(domain)}) --")
        for s in domain[:40]:
            print("  ", s)
        print(f"  -- gmw/Gilla/Meta symbols ({len(gmw)}) --")
        for s in gmw[:60]:
            print("  ", s)


if __name__ == "__main__":
    main()
