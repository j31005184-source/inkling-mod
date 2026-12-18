#!/usr/bin/env python3
"""Dump the provider/model routing of Inkling's assets/www/index.html."""
import re
import zipfile

APK = "original/Inkling-original.apk"
ASSET = "assets/www/index.html"

z = zipfile.ZipFile(APK)
t = z.read(ASSET).decode("utf-8")
print("len", len(t))


def find_all(pat, before=160, after=420, limit=3):
    print("=" * 10, pat)
    rx = re.compile(pat)
    n = 0
    for m in rx.finditer(t):
        if n >= limit:
            break
        print("<<", t[max(0, m.start() - before):m.end() + after].replace("\n", " | ")[:760])
        n += 1
    print("total", len(rx.findall(t)))


for pat in [r"api\.openai", r"api\.anthropic", r"openrouter", r"generativelanguage",
            r"api\.x\.ai", r"deepseek\.com", r"PROV\s*=", r"jarvisclaw",
            r"localStorage\.getItem\('inkling", r"localStorage\.setItem\('inkling",
            r"function build\(", r"build\(", r"GROQ_KEY", r"GROQ_MODEL"]:
    find_all(pat)

for name in ["async function groqCall", "async function backupCall", "async function llm",
             "const CHAIN", "const MODELS", "const PROV", "function build("]:
    i = t.find(name)
    print("####", name, "at", i)
    if i >= 0:
        print(t[i:i + 2200])
