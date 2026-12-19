#pragma once

// Patch every loaded library's GOT/relocation entries that reference `symbol`
// so they point at `replacement` instead. Returns the number of slots patched.
//
// Understands plain RELA/JMPREL tables and Android packed relocations (APS2),
// which is what NDK-built libraries use.
int hook_symbol(const char* symbol, void* replacement);
