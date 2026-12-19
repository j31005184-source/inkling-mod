#include "hook.h"

#include <dlfcn.h>
#include <elf.h>
#include <link.h>
#include <stdint.h>
#include <string.h>
#include <sys/mman.h>
#include <unistd.h>

#ifndef DT_ANDROID_RELA
#define DT_ANDROID_RELA 0x60000011
#endif
#ifndef DT_ANDROID_RELASZ
#define DT_ANDROID_RELASZ 0x60000012
#endif

namespace {

struct PatchCtx {
  const char* symbol;
  void* replacement;
  int patched;
};

// Signed LEB128 reader, same encoding bionic's linker uses for APS2 relocations.
struct Sleb128 {
  const uint8_t* p;
  const uint8_t* end;
  bool bad;

  uint64_t pop() {
    uint64_t value = 0;
    unsigned shift = 0;
    for (;;) {
      if (p >= end || shift >= 64) {
        bad = true;
        return value;
      }
      uint8_t b = *p++;
      value |= static_cast<uint64_t>(b & 0x7f) << shift;
      shift += 7;
      if ((b & 0x80) == 0) {
        if (shift < 64 && (b & 0x40)) value |= (~static_cast<uint64_t>(0)) << shift;
        return value;
      }
    }
  }
};

void patch_slot(PatchCtx* ctx, uintptr_t base, uint64_t offset, uint64_t r_info,
                const Elf64_Sym* symtab, const char* strtab) {
  uint32_t type = static_cast<uint32_t>(r_info & 0xffffffffu);
  uint32_t sym = static_cast<uint32_t>(r_info >> 32);
  if (sym == 0) return;
  // AArch64 relocations that fill a GOT slot.
  if (type != 257 && type != 1024 && type != 1025) return;  // ABS64, GLOB_DAT, JUMP_SLOT
  const char* name = strtab + symtab[sym].st_name;
  if (strcmp(name, ctx->symbol) != 0) return;

  uintptr_t slot_addr = base + static_cast<uintptr_t>(offset);
  void** slot = reinterpret_cast<void**>(slot_addr);
  if (*slot == ctx->replacement) return;
  long page_size = sysconf(_SC_PAGESIZE);
  void* page = reinterpret_cast<void*>(slot_addr & ~static_cast<uintptr_t>(page_size - 1));
  if (mprotect(page, static_cast<size_t>(page_size), PROT_READ | PROT_WRITE) != 0) return;
  *slot = ctx->replacement;
  ctx->patched++;
}

void patch_rela_table(PatchCtx* ctx, uintptr_t base, const Elf64_Rela* table, size_t bytes,
                      const Elf64_Sym* symtab, const char* strtab) {
  if (!table || !symtab || !strtab || bytes == 0) return;
  size_t count = bytes / sizeof(Elf64_Rela);
  for (size_t i = 0; i < count; ++i) {
    patch_slot(ctx, base, table[i].r_offset, table[i].r_info, symtab, strtab);
  }
}

// Android packed relocations (DT_ANDROID_RELA, header "APS2"), the format
// described by bionic's for_all_packed_relocs().
void patch_android_rela(PatchCtx* ctx, uintptr_t base, const uint8_t* data, size_t size,
                        const Elf64_Sym* symtab, const char* strtab) {
  if (!data || !symtab || !strtab || size < 8) return;
  if (data[0] != 'A' || data[1] != 'P' || data[2] != 'S' || data[3] != '2') return;

  Sleb128 reader{data + 4, data + size, false};
  uint64_t num_relocs = reader.pop();
  uint64_t offset = reader.pop();
  for (uint64_t idx = 0; idx < num_relocs && !reader.bad;) {
    uint64_t group_size = reader.pop();
    uint64_t group_flags = reader.pop();
    uint64_t group_offset_delta = 0;
    uint64_t group_info = 0;
    if (group_flags & 2u) group_offset_delta = reader.pop();  // GROUPED_BY_OFFSET_DELTA
    if (group_flags & 1u) group_info = reader.pop();          // GROUPED_BY_INFO
    if ((group_flags & 8u) && (group_flags & 4u)) reader.pop();  // one addend for the group
    for (uint64_t i = 0; i < group_size && !reader.bad; ++i) {
      if (group_flags & 2u) {
        offset += group_offset_delta;
      } else {
        offset += reader.pop();
      }
      uint64_t r_info = group_info;
      if (!(group_flags & 1u)) r_info = reader.pop();
      if ((group_flags & 8u) && !(group_flags & 4u)) reader.pop();  // addend delta per reloc
      patch_slot(ctx, base, offset, r_info, symtab, strtab);
    }
    if (group_size == 0) break;
    idx += group_size;
  }
}

int for_each_module(struct dl_phdr_info* info, size_t size, void* data) {
  (void)size;
  PatchCtx* ctx = static_cast<PatchCtx*>(data);
  uintptr_t base = static_cast<uintptr_t>(info->dlpi_addr);

  const Elf64_Dyn* dyn = nullptr;
  for (int i = 0; i < info->dlpi_phnum; ++i) {
    if (info->dlpi_phdr[i].p_type == PT_DYNAMIC) {
      dyn = reinterpret_cast<const Elf64_Dyn*>(base + info->dlpi_phdr[i].p_vaddr);
      break;
    }
  }
  if (!dyn) return 0;

  const Elf64_Sym* symtab = nullptr;
  const char* strtab = nullptr;
  const Elf64_Rela* rela = nullptr;
  size_t relasz = 0;
  const Elf64_Rela* jmprel = nullptr;
  size_t pltrelsz = 0;
  const uint8_t* android_rela = nullptr;
  size_t android_relasz = 0;
  for (const Elf64_Dyn* d = dyn; d->d_tag != DT_NULL; ++d) {
    switch (d->d_tag) {
      case DT_SYMTAB:
        symtab = reinterpret_cast<const Elf64_Sym*>(base + d->d_un.d_ptr);
        break;
      case DT_STRTAB:
        strtab = reinterpret_cast<const char*>(base + d->d_un.d_ptr);
        break;
      case DT_RELA:
        rela = reinterpret_cast<const Elf64_Rela*>(base + d->d_un.d_ptr);
        break;
      case DT_RELASZ:
        relasz = static_cast<size_t>(d->d_un.d_val);
        break;
      case DT_JMPREL:
        jmprel = reinterpret_cast<const Elf64_Rela*>(base + d->d_un.d_ptr);
        break;
      case DT_PLTRELSZ:
        pltrelsz = static_cast<size_t>(d->d_un.d_val);
        break;
      case DT_ANDROID_RELA:
        android_rela = reinterpret_cast<const uint8_t*>(base + d->d_un.d_ptr);
        break;
      case DT_ANDROID_RELASZ:
        android_relasz = static_cast<size_t>(d->d_un.d_val);
        break;
      default:
        break;
    }
  }
  if (!symtab || !strtab) return 0;

  patch_rela_table(ctx, base, jmprel, pltrelsz, symtab, strtab);
  patch_rela_table(ctx, base, rela, relasz, symtab, strtab);
  patch_android_rela(ctx, base, android_rela, android_relasz, symtab, strtab);
  return 0;
}

}  // namespace

int hook_symbol(const char* symbol, void* replacement) {
  PatchCtx ctx{symbol, replacement, 0};
  dl_iterate_phdr(for_each_module, &ctx);
  return ctx.patched;
}
