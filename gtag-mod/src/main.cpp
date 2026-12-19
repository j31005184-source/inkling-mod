#include <android/log.h>
#include <dlfcn.h>
#include <jni.h>
#include <pthread.h>
#include <unistd.h>

#include "input.h"
#include "overlay.h"

#define LOG_TAG "gtmenu"

namespace {

void* startup_thread(void*) {
  __android_log_print(ANDROID_LOG_INFO, LOG_TAG, "gtmenu waiting for Gorilla Tag");
  bool found = false;
  for (int i = 0; i < 240; ++i) {  // up to 2 minutes
    void* handle = dlopen("libunity.so", RTLD_NOW | RTLD_NOLOAD);
    if (handle) {
      dlclose(handle);
      found = true;
      break;
    }
    usleep(500 * 1000);
  }
  if (found) {
    __android_log_print(ANDROID_LOG_INFO, LOG_TAG, "libunity.so found, installing hooks");
  } else {
    __android_log_print(ANDROID_LOG_WARN, LOG_TAG,
                        "libunity.so not seen after 120s, installing hooks anyway");
  }
  input_install_hooks();
  overlay_install();
  return nullptr;
}

}  // namespace

__attribute__((constructor)) static void gtmenu_constructor() {
  __android_log_print(ANDROID_LOG_INFO, LOG_TAG, "libgtmenu loaded into the process");
  pthread_t thread;
  if (pthread_create(&thread, nullptr, startup_thread, nullptr) == 0) {
    pthread_detach(thread);
  }
}

extern "C" __attribute__((visibility("default"))) jint JNI_OnLoad(JavaVM* vm, void* reserved) {
  (void)vm;
  (void)reserved;
  return JNI_VERSION_1_6;
}
