#include "player.h"

#include <android/log.h>
#include <dlfcn.h>
#include <math.h>
#include <stddef.h>
#include <time.h>

#define LOG_TAG "gtmenu"

namespace {

// Opaque IL2CPP runtime types (declared here so the NDK build needs no
// Unity il2cpp headers).
struct Il2CppDomain;
struct Il2CppAssembly;
struct Il2CppImage;
struct Il2CppClass;
struct Il2CppObject;
struct Il2CppException;
struct FieldInfo;
struct MethodInfo;

typedef Il2CppDomain* (*domain_get_fn)();
typedef const Il2CppAssembly** (*domain_get_assemblies_fn)(const Il2CppDomain*, size_t*);
typedef Il2CppImage* (*assembly_get_image_fn)(const Il2CppAssembly*);
typedef Il2CppClass* (*class_from_name_fn)(const Il2CppImage*, const char*, const char*);
typedef FieldInfo* (*class_get_field_from_name_fn)(Il2CppClass*, const char*);
typedef const MethodInfo* (*class_get_method_from_name_fn)(Il2CppClass*, const char*, int);
typedef Il2CppObject* (*runtime_invoke_fn)(const MethodInfo*, void*, void**, Il2CppException**);
typedef void (*field_get_value_fn)(Il2CppObject*, FieldInfo*, void*);
typedef void (*field_set_value_fn)(Il2CppObject*, FieldInfo*, void*);
typedef void (*field_static_get_value_fn)(FieldInfo*, void*);

domain_get_fn g_domain_get = nullptr;
domain_get_assemblies_fn g_domain_get_assemblies = nullptr;
assembly_get_image_fn g_assembly_get_image = nullptr;
class_from_name_fn g_class_from_name = nullptr;
class_get_field_from_name_fn g_class_get_field_from_name = nullptr;
class_get_method_from_name_fn g_class_get_method_from_name = nullptr;
runtime_invoke_fn g_runtime_invoke = nullptr;
field_get_value_fn g_field_get_value = nullptr;
field_set_value_fn g_field_set_value = nullptr;
field_static_get_value_fn g_field_static_get_value = nullptr;

bool g_api_tried = false;
bool g_api_ok = false;

Il2CppClass* g_player_class = nullptr;
const MethodInfo* g_instance_method = nullptr;
FieldInfo* g_instance_field = nullptr;
FieldInfo* g_arm_field = nullptr;
FieldInfo* g_max_jump_field = nullptr;
FieldInfo* g_jump_mul_field = nullptr;

Il2CppObject* g_instance = nullptr;
bool g_have_orig = false;
float g_orig_arm = 0.0f;
float g_orig_max_jump = 0.0f;
float g_orig_jump_mul = 0.0f;
bool g_prev_speed = false;
bool g_prev_arms = false;
double g_last_class_try = -100.0;

constexpr float kSpeedMult = 4.0f;
constexpr float kArmMult = 2.0f;

double now_seconds() {
  struct timespec ts;
  clock_gettime(CLOCK_MONOTONIC, &ts);
  return static_cast<double>(ts.tv_sec) + static_cast<double>(ts.tv_nsec) / 1e9;
}

bool load_api() {
  if (g_api_ok) return true;
  if (g_api_tried) return false;
  g_api_tried = true;
  void* lib = dlopen("libil2cpp.so", RTLD_NOW | RTLD_NOLOAD);
  if (!lib) lib = dlopen("libil2cpp.so", RTLD_NOW);
  if (!lib) {
    __android_log_print(ANDROID_LOG_WARN, LOG_TAG, "libil2cpp.so not loaded yet");
    return false;
  }
  g_domain_get = reinterpret_cast<domain_get_fn>(dlsym(lib, "il2cpp_domain_get"));
  g_domain_get_assemblies =
      reinterpret_cast<domain_get_assemblies_fn>(dlsym(lib, "il2cpp_domain_get_assemblies"));
  g_assembly_get_image =
      reinterpret_cast<assembly_get_image_fn>(dlsym(lib, "il2cpp_assembly_get_image"));
  g_class_from_name = reinterpret_cast<class_from_name_fn>(dlsym(lib, "il2cpp_class_from_name"));
  g_class_get_field_from_name = reinterpret_cast<class_get_field_from_name_fn>(
      dlsym(lib, "il2cpp_class_get_field_from_name"));
  g_class_get_method_from_name = reinterpret_cast<class_get_method_from_name_fn>(
      dlsym(lib, "il2cpp_class_get_method_from_name"));
  g_runtime_invoke = reinterpret_cast<runtime_invoke_fn>(dlsym(lib, "il2cpp_runtime_invoke"));
  g_field_get_value =
      reinterpret_cast<field_get_value_fn>(dlsym(lib, "il2cpp_field_get_value"));
  g_field_set_value =
      reinterpret_cast<field_set_value_fn>(dlsym(lib, "il2cpp_field_set_value"));
  g_field_static_get_value = reinterpret_cast<field_static_get_value_fn>(
      dlsym(lib, "il2cpp_field_static_get_value"));
  g_api_ok = g_domain_get && g_domain_get_assemblies && g_assembly_get_image &&
             g_class_from_name && g_class_get_field_from_name &&
             g_class_get_method_from_name && g_runtime_invoke && g_field_get_value &&
             g_field_set_value && g_field_static_get_value;
  if (!g_api_ok) {
    __android_log_print(ANDROID_LOG_WARN, LOG_TAG, "il2cpp API symbols missing");
  }
  return g_api_ok;
}

bool use_player_class(Il2CppClass* klass) {
  FieldInfo* arm = g_class_get_field_from_name(klass, "maxArmLength");
  FieldInfo* max_jump = g_class_get_field_from_name(klass, "maxJumpSpeed");
  FieldInfo* jump_mul = g_class_get_field_from_name(klass, "jumpMultiplier");
  const MethodInfo* inst_method = g_class_get_method_from_name(klass, "get_Instance", 0);
  FieldInfo* inst_field = nullptr;
  if (!inst_method) inst_field = g_class_get_field_from_name(klass, "Instance");
  if ((!arm && !max_jump && !jump_mul) || (!inst_method && !inst_field)) return false;

  g_player_class = klass;
  g_arm_field = arm;
  g_max_jump_field = max_jump;
  g_jump_mul_field = jump_mul;
  g_instance_method = inst_method;
  g_instance_field = inst_field;
  __android_log_print(ANDROID_LOG_INFO, LOG_TAG,
                      "GorillaLocomotion class found: maxArmLength=%d maxJumpSpeed=%d "
                      "jumpMultiplier=%d instance=%s",
                      arm ? 1 : 0, max_jump ? 1 : 0, jump_mul ? 1 : 0,
                      inst_method ? "method" : (inst_field ? "field" : "none"));
  return true;
}

bool resolve_player_class() {
  if (g_player_class) return true;
  if (!load_api()) return false;
  Il2CppDomain* domain = g_domain_get();
  if (!domain) return false;
  size_t count = 0;
  const Il2CppAssembly** assemblies = g_domain_get_assemblies(domain, &count);
  if (!assemblies || count == 0) return false;
  static const char* const kNames[] = {"Player", "GTPlayer", "GorillaPlayer"};
  static const char* const kNamespaces[] = {"GorillaLocomotion", ""};
  for (size_t i = 0; i < count; ++i) {
    Il2CppImage* image = g_assembly_get_image(assemblies[i]);
    if (!image) continue;
    for (unsigned n = 0; n < sizeof(kNames) / sizeof(kNames[0]); ++n) {
      for (unsigned ns = 0; ns < sizeof(kNamespaces) / sizeof(kNamespaces[0]); ++ns) {
        Il2CppClass* klass = g_class_from_name(image, kNamespaces[ns], kNames[n]);
        if (klass && use_player_class(klass)) return true;
      }
    }
  }
  return false;
}

Il2CppObject* player_instance() {
  if (g_instance_method) {
    Il2CppException* exc = nullptr;
    Il2CppObject* obj = g_runtime_invoke(g_instance_method, nullptr, nullptr, &exc);
    if (exc) return nullptr;
    return obj;
  }
  if (g_instance_field) {
    Il2CppObject* obj = nullptr;
    g_field_static_get_value(g_instance_field, &obj);
    return obj;
  }
  return nullptr;
}

void read_originals(Il2CppObject* inst) {
  g_orig_arm = 0.0f;
  g_orig_max_jump = 0.0f;
  g_orig_jump_mul = 0.0f;
  if (g_arm_field) g_field_get_value(inst, g_arm_field, &g_orig_arm);
  if (g_max_jump_field) g_field_get_value(inst, g_max_jump_field, &g_orig_max_jump);
  if (g_jump_mul_field) g_field_get_value(inst, g_jump_mul_field, &g_orig_jump_mul);
  __android_log_print(ANDROID_LOG_INFO, LOG_TAG,
                      "player instance %p: maxArmLength=%.3f maxJumpSpeed=%.3f "
                      "jumpMultiplier=%.3f",
                      inst, static_cast<double>(g_orig_arm),
                      static_cast<double>(g_orig_max_jump),
                      static_cast<double>(g_orig_jump_mul));
}

}  // namespace

void player_tick(bool speed_on, bool arms_on) {
  if (!g_api_ok && !load_api()) return;
  if (!g_player_class) {
    double now = now_seconds();
    if (now - g_last_class_try < 1.0) return;
    g_last_class_try = now;
    if (!resolve_player_class()) return;
  }
  Il2CppObject* inst = player_instance();
  if (!inst) return;
  if (inst != g_instance) {
    g_instance = inst;
    g_have_orig = false;
  }
  if (!g_have_orig) {
    read_originals(inst);
    g_have_orig = true;
    g_prev_speed = false;
    g_prev_arms = false;
  }

  if (g_arm_field) {
    if (arms_on) {
      float cur = 0.0f;
      g_field_get_value(inst, g_arm_field, &cur);
      float target = g_orig_arm > 0.01f ? g_orig_arm * kArmMult : 3.0f;
      if (fabsf(cur - target) > 0.001f) g_field_set_value(inst, g_arm_field, &target);
    } else if (g_prev_arms) {
      float v = g_orig_arm;
      g_field_set_value(inst, g_arm_field, &v);
    }
  }

  if (g_max_jump_field && g_jump_mul_field) {
    if (speed_on) {
      float cur = 0.0f;
      g_field_get_value(inst, g_max_jump_field, &cur);
      float target_jump = g_orig_max_jump > 0.01f ? g_orig_max_jump * kSpeedMult : 4.0f;
      if (fabsf(cur - target_jump) > 0.001f) {
        g_field_set_value(inst, g_max_jump_field, &target_jump);
      }
      g_field_get_value(inst, g_jump_mul_field, &cur);
      float target_mul = g_orig_jump_mul > 0.01f ? g_orig_jump_mul * kSpeedMult : 4.0f;
      if (fabsf(cur - target_mul) > 0.001f) {
        g_field_set_value(inst, g_jump_mul_field, &target_mul);
      }
    } else if (g_prev_speed) {
      float v1 = g_orig_max_jump;
      float v2 = g_orig_jump_mul;
      g_field_set_value(inst, g_max_jump_field, &v1);
      g_field_set_value(inst, g_jump_mul_field, &v2);
    }
  }

  g_prev_speed = speed_on;
  g_prev_arms = arms_on;
}
