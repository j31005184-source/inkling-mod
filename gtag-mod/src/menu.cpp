#include "menu.h"

#include <android/log.h>
#include <pthread.h>

#define LOG_TAG "gtmenu"

namespace {

pthread_mutex_t g_mutex = PTHREAD_MUTEX_INITIALIZER;
bool g_open = false;
bool g_speed = false;
bool g_arms = false;
float g_pointer_x = kMenuW / 2.0f;
float g_pointer_y = kMenuH / 2.0f;
float g_stick_x = 0.0f;
float g_stick_y = 0.0f;

float dead_zone(float v) {
  if (v > -0.2f && v < 0.2f) return 0.0f;
  return v;
}

bool inside(float x, float y, float rx, float ry, float rw, float rh) {
  return x >= rx && x <= rx + rw && y >= ry && y <= ry + rh;
}

}  // namespace

void menu_toggle_open() {
  pthread_mutex_lock(&g_mutex);
  bool open;
  if (!g_open) {
    g_open = true;
    g_pointer_x = kMenuW / 2.0f;
    g_pointer_y = kMenuH / 2.0f;
    open = true;
  } else {
    g_open = false;
    g_speed = false;
    g_arms = false;
    open = false;
  }
  pthread_mutex_unlock(&g_mutex);
  __android_log_print(ANDROID_LOG_INFO, LOG_TAG, "Y pressed: menu %s",
                      open ? "open" : "closed, mods off");
}

void menu_set_stick(float x, float y) {
  if (x < -1.0f) x = -1.0f;
  if (x > 1.0f) x = 1.0f;
  if (y < -1.0f) y = -1.0f;
  if (y > 1.0f) y = 1.0f;
  pthread_mutex_lock(&g_mutex);
  g_stick_x = dead_zone(x);
  g_stick_y = dead_zone(y);
  pthread_mutex_unlock(&g_mutex);
}

void menu_click() {
  bool open = false;
  bool speed = false;
  bool arms = false;
  pthread_mutex_lock(&g_mutex);
  open = g_open;
  if (open) {
    if (inside(g_pointer_x, g_pointer_y, kSpeedBtnX, kSpeedBtnY, kSpeedBtnW, kSpeedBtnH)) {
      g_speed = !g_speed;
    } else if (inside(g_pointer_x, g_pointer_y, kArmsBtnX, kArmsBtnY, kArmsBtnW, kArmsBtnH)) {
      g_arms = !g_arms;
    }
    speed = g_speed;
    arms = g_arms;
  }
  pthread_mutex_unlock(&g_mutex);
  if (open) {
    __android_log_print(ANDROID_LOG_INFO, LOG_TAG, "click: Speed boost %s, Long arms %s",
                        speed ? "ON" : "OFF", arms ? "ON" : "OFF");
  }
}

void menu_tick(float dt) {
  pthread_mutex_lock(&g_mutex);
  if (g_open) {
    g_pointer_x += g_stick_x * 200.0f * dt;
    g_pointer_y += g_stick_y * 200.0f * dt;
    if (g_pointer_x < 6.0f) g_pointer_x = 6.0f;
    if (g_pointer_x > kMenuW - 6.0f) g_pointer_x = kMenuW - 6.0f;
    if (g_pointer_y < 6.0f) g_pointer_y = 6.0f;
    if (g_pointer_y > kMenuH - 6.0f) g_pointer_y = kMenuH - 6.0f;
  }
  pthread_mutex_unlock(&g_mutex);
}

void menu_snapshot(MenuSnapshot* out) {
  pthread_mutex_lock(&g_mutex);
  out->open = g_open;
  out->speed = g_speed;
  out->long_arms = g_arms;
  out->pointer_x = g_pointer_x;
  out->pointer_y = g_pointer_y;
  pthread_mutex_unlock(&g_mutex);
}
