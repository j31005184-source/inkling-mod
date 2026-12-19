#include "input.h"

#include "hook.h"
#include "menu.h"

#include <android/input.h>
#include <android/keycodes.h>
#include <android/log.h>
#include <dlfcn.h>
#include <stdint.h>

#define LOG_TAG "gtmenu"

namespace {

typedef int32_t (*get_event_fn)(AInputQueue*, AInputEvent**);
typedef int32_t (*pre_dispatch_fn)(AInputQueue*, AInputEvent*);

get_event_fn g_real_get_event = nullptr;
pre_dispatch_fn g_real_pre_dispatch = nullptr;
bool g_trigger_down = false;

int32_t hook_get_event(AInputQueue* queue, AInputEvent** out_event) {
  int32_t result = g_real_get_event ? g_real_get_event(queue, out_event) : -1;
  if (result != 0 || !out_event || !*out_event) return result;

  AInputEvent* ev = *out_event;
  int32_t type = AInputEvent_getType(ev);
  int32_t source = AInputEvent_getSource(ev);

  if (type == AINPUT_EVENT_TYPE_KEY) {
    int32_t code = AKeyEvent_getKeyCode(ev);
    int32_t action = AKeyEvent_getAction(ev);
    int32_t repeat = AKeyEvent_getRepeatCount(ev);
    if (action == AKEY_EVENT_ACTION_DOWN && repeat == 0) {
      if (code == AKEYCODE_BUTTON_Y) {
        menu_toggle_open();  // Y on the left controller
      } else if (code == AKEYCODE_BUTTON_L2 || code == AKEYCODE_BUTTON_THUMBL) {
        menu_click();
      }
    }
  } else if (type == AINPUT_EVENT_TYPE_MOTION) {
    if ((source & (AINPUT_SOURCE_JOYSTICK | AINPUT_SOURCE_GAMEPAD)) != 0) {
      float x = AMotionEvent_getAxisValue(ev, AMOTION_EVENT_AXIS_X, 0);
      float y = AMotionEvent_getAxisValue(ev, AMOTION_EVENT_AXIS_Y, 0);
      menu_set_stick(x, y);

      float trigger = AMotionEvent_getAxisValue(ev, AMOTION_EVENT_AXIS_LTRIGGER, 0);
      float brake = AMotionEvent_getAxisValue(ev, AMOTION_EVENT_AXIS_BRAKE, 0);
      bool down = trigger > 0.5f || brake > 0.5f;
      if (down && !g_trigger_down) menu_click();
      g_trigger_down = down;
    }
  }
  return result;
}

int32_t hook_pre_dispatch(AInputQueue* queue, AInputEvent* event) {
  if (event && AInputEvent_getType(event) == AINPUT_EVENT_TYPE_KEY) {
    int32_t code = AKeyEvent_getKeyCode(event);
    int32_t action = AKeyEvent_getAction(event);
    int32_t repeat = AKeyEvent_getRepeatCount(event);
    if (code == AKEYCODE_BUTTON_Y && action == AKEY_EVENT_ACTION_DOWN && repeat == 0) {
      return 1;  // consumed: the game does not also get the Y press
    }
  }
  return g_real_pre_dispatch ? g_real_pre_dispatch(queue, event) : 0;
}

}  // namespace

void input_install_hooks() {
  static bool installed = false;
  if (installed) return;
  installed = true;

  void* libandroid = dlopen("libandroid.so", RTLD_NOW | RTLD_GLOBAL);
  if (!libandroid) {
    __android_log_print(ANDROID_LOG_ERROR, LOG_TAG, "libandroid.so not found");
    return;
  }
  g_real_get_event =
      reinterpret_cast<get_event_fn>(dlsym(libandroid, "AInputQueue_getEvent"));
  g_real_pre_dispatch =
      reinterpret_cast<pre_dispatch_fn>(dlsym(libandroid, "AInputQueue_preDispatchEvent"));
  if (g_real_get_event) {
    int slots = hook_symbol("AInputQueue_getEvent", reinterpret_cast<void*>(hook_get_event));
    __android_log_print(ANDROID_LOG_INFO, LOG_TAG,
                        "AInputQueue_getEvent hooked in %d GOT slots", slots);
  } else {
    __android_log_print(ANDROID_LOG_WARN, LOG_TAG, "AInputQueue_getEvent not found");
  }
  if (g_real_pre_dispatch) {
    int slots = hook_symbol("AInputQueue_preDispatchEvent",
                            reinterpret_cast<void*>(hook_pre_dispatch));
    __android_log_print(ANDROID_LOG_INFO, LOG_TAG,
                        "AInputQueue_preDispatchEvent hooked in %d GOT slots", slots);
  }
}
