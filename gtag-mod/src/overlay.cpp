#include "overlay.h"

#include "font5x7.h"
#include "hook.h"
#include "menu.h"
#include "player.h"

#include <EGL/egl.h>
#include <GLES3/gl3.h>
#include <android/log.h>
#include <dlfcn.h>
#include <math.h>
#include <stdint.h>
#include <string.h>
#include <time.h>

#define LOG_TAG "gtmenu"

namespace {

typedef EGLBoolean (*swap_fn)(EGLDisplay, EGLSurface);
typedef EGLBoolean (*swap_damage_fn)(EGLDisplay, EGLSurface, EGLint*, EGLint);

swap_fn g_real_swap = nullptr;
swap_damage_fn g_real_swap_damage = nullptr;

struct Vertex {
  float x, y;
  float r, g, b, a;
};

constexpr int kMaxVerts = 32768;
Vertex g_verts[kMaxVerts];
int g_vert_count = 0;

GLuint g_program = 0;
GLint g_uniform_size = -1;
bool g_gl_ready = false;
bool g_gl_failed = false;
int g_es_major = 2;
double g_last_time = 0.0;

const char* const kVertexShader =
    "attribute vec2 aPos;\n"
    "attribute vec4 aCol;\n"
    "varying vec4 vCol;\n"
    "uniform vec2 uSize;\n"
    "void main() {\n"
    "  vec2 p = aPos / uSize;\n"
    "  gl_Position = vec4(p.x * 2.0 - 1.0, 1.0 - p.y * 2.0, 0.0, 1.0);\n"
    "  vCol = aCol;\n"
    "}\n";

const char* const kFragmentShader =
    "precision mediump float;\n"
    "varying vec4 vCol;\n"
    "void main() {\n"
    "  gl_FragColor = vCol;\n"
    "}\n";

double now_seconds() {
  struct timespec ts;
  clock_gettime(CLOCK_MONOTONIC, &ts);
  return static_cast<double>(ts.tv_sec) + static_cast<double>(ts.tv_nsec) / 1e9;
}

GLuint compile_shader(GLenum type, const char* source) {
  GLuint shader = glCreateShader(type);
  if (!shader) return 0;
  glShaderSource(shader, 1, &source, nullptr);
  glCompileShader(shader);
  GLint ok = 0;
  glGetShaderiv(shader, GL_COMPILE_STATUS, &ok);
  if (!ok) {
    char log[256];
    GLsizei len = 0;
    glGetShaderInfoLog(shader, sizeof(log), &len, log);
    __android_log_print(ANDROID_LOG_ERROR, LOG_TAG, "shader compile failed: %s", log);
    glDeleteShader(shader);
    return 0;
  }
  return shader;
}

bool gl_setup() {
  const char* version = reinterpret_cast<const char*>(glGetString(GL_VERSION));
  g_es_major = (version && strncmp(version, "OpenGL ES 3", 11) == 0) ? 3 : 2;

  GLuint vs = compile_shader(GL_VERTEX_SHADER, kVertexShader);
  GLuint fs = compile_shader(GL_FRAGMENT_SHADER, kFragmentShader);
  if (!vs || !fs) {
    if (vs) glDeleteShader(vs);
    if (fs) glDeleteShader(fs);
    return false;
  }
  g_program = glCreateProgram();
  if (!g_program) {
    glDeleteShader(vs);
    glDeleteShader(fs);
    return false;
  }
  glAttachShader(g_program, vs);
  glAttachShader(g_program, fs);
  glBindAttribLocation(g_program, 0, "aPos");
  glBindAttribLocation(g_program, 1, "aCol");
  glLinkProgram(g_program);
  glDetachShader(g_program, vs);
  glDetachShader(g_program, fs);
  glDeleteShader(vs);
  glDeleteShader(fs);
  GLint ok = 0;
  glGetProgramiv(g_program, GL_LINK_STATUS, &ok);
  if (!ok) {
    char log[256];
    GLsizei len = 0;
    glGetProgramInfoLog(g_program, sizeof(log), &len, log);
    __android_log_print(ANDROID_LOG_ERROR, LOG_TAG, "program link failed: %s", log);
    glDeleteProgram(g_program);
    g_program = 0;
    return false;
  }
  g_uniform_size = glGetUniformLocation(g_program, "uSize");
  __android_log_print(ANDROID_LOG_INFO, LOG_TAG, "GL overlay ready (GLES %d, program %u)",
                      g_es_major, g_program);
  return true;
}

void push_rect(float x, float y, float w, float h, float r, float g, float b, float a) {
  if (g_vert_count + 6 > kMaxVerts) return;
  Vertex* v = &g_verts[g_vert_count];
  v[0].x = x;         v[0].y = y;         v[0].r = r; v[0].g = g; v[0].b = b; v[0].a = a;
  v[1].x = x + w;     v[1].y = y;         v[1].r = r; v[1].g = g; v[1].b = b; v[1].a = a;
  v[2].x = x;         v[2].y = y + h;     v[2].r = r; v[2].g = g; v[2].b = b; v[2].a = a;
  v[3].x = x + w;     v[3].y = y;         v[3].r = r; v[3].g = g; v[3].b = b; v[3].a = a;
  v[4].x = x + w;     v[4].y = y + h;     v[4].r = r; v[4].g = g; v[4].b = b; v[4].a = a;
  v[5].x = x;         v[5].y = y + h;     v[5].r = r; v[5].g = g; v[5].b = b; v[5].a = a;
  g_vert_count += 6;
}

float text_width_px(const char* text, float scale) {
  int n = 0;
  while (text[n] != '\0') ++n;
  if (n <= 0) return 0.0f;
  return static_cast<float>(n * 6 - 1) * scale;
}

void draw_text_px(float x, float y, const char* text, float scale,
                  float r, float g, float b, float a) {
  float cx = x;
  for (const char* p = text; *p != '\0'; ++p) {
    char c = *p;
    if (c >= 'a' && c <= 'z') c = static_cast<char>(c - 32);
    const uint8_t* rows = font_rows(c);
    if (rows) {
      for (int row = 0; row < 7; ++row) {
        for (int col = 0; col < 5; ++col) {
          if (rows[row] & (1u << (4 - col))) {
            push_rect(cx + static_cast<float>(col) * scale, y + static_cast<float>(row) * scale,
                      scale, scale, r, g, b, a);
          }
        }
      }
    }
    cx += 6.0f * scale;
  }
}

void draw_menu_row(float ox, float oy, float u, const char* label,
                    float bx, float by, float bw, float bh, bool on) {
  const float label_scale = 2.0f * u;
  const float text_y = oy + (by + (bh - 14.0f) / 2.0f) * u;
  draw_text_px(ox + 16.0f * u, text_y, label, label_scale, 1.0f, 1.0f, 1.0f, 1.0f);

  if (on) {
    push_rect(ox + bx * u, oy + by * u, bw * u, bh * u, 0.15f, 0.65f, 0.30f, 0.95f);
  } else {
    push_rect(ox + bx * u, oy + by * u, bw * u, bh * u, 0.28f, 0.28f, 0.32f, 0.95f);
  }
  const char* state = on ? "ON" : "OFF";
  const float state_scale = 2.0f * u;
  const float tw = text_width_px(state, state_scale);
  draw_text_px(ox + (bx + bw / 2.0f) * u - tw / 2.0f, text_y, state, state_scale,
               1.0f, 1.0f, 1.0f, 1.0f);
}

void draw_menu(float ox, float oy, float u, const MenuSnapshot* ms) {
  // Background and border.
  push_rect(ox, oy, kMenuW * u, kMenuH * u, 0.05f, 0.05f, 0.07f, 0.88f);
  push_rect(ox, oy, kMenuW * u, 2.0f * u, 0.30f, 0.50f, 0.85f, 0.95f);
  push_rect(ox, oy + (kMenuH - 2.0f) * u, kMenuW * u, 2.0f * u, 0.30f, 0.50f, 0.85f, 0.95f);
  push_rect(ox, oy, 2.0f * u, kMenuH * u, 0.30f, 0.50f, 0.85f, 0.95f);
  push_rect(ox + (kMenuW - 2.0f) * u, oy, 2.0f * u, kMenuH * u, 0.30f, 0.50f, 0.85f, 0.95f);

  // Header bar and title.
  push_rect(ox + 2.0f * u, oy + 2.0f * u, (kMenuW - 4.0f) * u, 28.0f * u,
            0.16f, 0.45f, 0.85f, 0.95f);
  const char* title = "GORILLA TAG MENU";
  const float title_scale = 2.0f * u;
  const float title_w = text_width_px(title, title_scale);
  draw_text_px(ox + (kMenuW * u - title_w) / 2.0f, oy + 9.0f * u, title, title_scale,
               1.0f, 1.0f, 1.0f, 1.0f);

  // The two toggles.
  draw_menu_row(ox, oy, u, "SPEED BOOST", kSpeedBtnX, kSpeedBtnY, kSpeedBtnW, kSpeedBtnH,
                ms->speed);
  draw_menu_row(ox, oy, u, "LONG ARMS", kArmsBtnX, kArmsBtnY, kArmsBtnW, kArmsBtnH,
                ms->long_arms);

  // Footer hint.
  draw_text_px(ox + 16.0f * u, oy + 150.0f * u, "Y:CLOSE  STICK:MOVE  TRIG:SELECT",
               1.4f * u, 0.85f, 0.85f, 0.90f, 0.95f);

  // Pointer.
  push_rect(ox + (ms->pointer_x - 3.0f) * u, oy + (ms->pointer_y - 3.0f) * u, 6.0f * u,
            6.0f * u, 1.0f, 1.0f, 0.2f, 1.0f);
}

void draw_overlay(EGLDisplay dpy, EGLSurface surface) {
  if (!g_gl_ready) {
    if (g_gl_failed) return;
    if (!gl_setup()) {
      g_gl_failed = true;
      return;
    }
    g_gl_ready = true;
  }

  const double now = now_seconds();
  double dt = g_last_time > 0.0 ? now - g_last_time : 0.0;
  g_last_time = now;
  if (dt > 0.1) dt = 0.1;
  if (dt < 0.0) dt = 0.0;

  menu_tick(static_cast<float>(dt));
  MenuSnapshot ms;
  menu_snapshot(&ms);
  player_tick(ms.open && ms.speed, ms.open && ms.long_arms);
  if (!ms.open) return;

  EGLint w = 0;
  EGLint h = 0;
  if (eglQuerySurface(dpy, surface, EGL_WIDTH, &w) != EGL_TRUE) return;
  if (eglQuerySurface(dpy, surface, EGL_HEIGHT, &h) != EGL_TRUE) return;
  if (w <= 0 || h <= 0) return;

  g_vert_count = 0;
  float u = static_cast<float>(h) / 720.0f;
  if (u < 1.0f) u = 1.0f;
  if (w >= (h * 3) / 2) {
    // Double-wide stereo buffer: draw one copy in each eye half.
    const float half = static_cast<float>(w) / 2.0f;
    const float ox = (half - kMenuW * u) / 2.0f;
    const float oy = (static_cast<float>(h) - kMenuH * u) / 2.0f;
    draw_menu(ox, oy, u, &ms);
    draw_menu(half + ox, oy, u, &ms);
  } else {
    const float ox = (static_cast<float>(w) - kMenuW * u) / 2.0f;
    const float oy = (static_cast<float>(h) - kMenuH * u) / 2.0f;
    draw_menu(ox, oy, u, &ms);
  }
  if (g_vert_count == 0) return;

  // Save the GL state the overlay touches.
  GLint prev_viewport[4] = {0, 0, 0, 0};
  glGetIntegerv(GL_VIEWPORT, prev_viewport);
  GLint prev_program = 0;
  glGetIntegerv(GL_CURRENT_PROGRAM, &prev_program);
  GLint prev_array_buffer = 0;
  glGetIntegerv(GL_ARRAY_BUFFER_BINDING, &prev_array_buffer);
  GLint prev_fbo = 0;
  glGetIntegerv(GL_FRAMEBUFFER_BINDING, &prev_fbo);
  GLint prev_vao = 0;
  if (g_es_major >= 3) glGetIntegerv(GL_VERTEX_ARRAY_BINDING, &prev_vao);
  GLint prev_src_rgb = 0;
  GLint prev_dst_rgb = 0;
  GLint prev_src_a = 0;
  GLint prev_dst_a = 0;
  glGetIntegerv(GL_BLEND_SRC_RGB, &prev_src_rgb);
  glGetIntegerv(GL_BLEND_DST_RGB, &prev_dst_rgb);
  glGetIntegerv(GL_BLEND_SRC_ALPHA, &prev_src_a);
  glGetIntegerv(GL_BLEND_DST_ALPHA, &prev_dst_a);
  const bool prev_blend = glIsEnabled(GL_BLEND) == GL_TRUE;
  const bool prev_depth = glIsEnabled(GL_DEPTH_TEST) == GL_TRUE;
  const bool prev_cull = glIsEnabled(GL_CULL_FACE) == GL_TRUE;
  const bool prev_scissor = glIsEnabled(GL_SCISSOR_TEST) == GL_TRUE;

  if (prev_fbo != 0) glBindFramebuffer(GL_FRAMEBUFFER, 0);
  if (g_es_major >= 3 && prev_vao != 0) glBindVertexArray(0);
  glViewport(0, 0, w, h);
  glDisable(GL_DEPTH_TEST);
  glDisable(GL_CULL_FACE);
  glDisable(GL_SCISSOR_TEST);
  glEnable(GL_BLEND);
  glBlendFuncSeparate(GL_SRC_ALPHA, GL_ONE_MINUS_SRC_ALPHA, GL_SRC_ALPHA, GL_ONE_MINUS_SRC_ALPHA);
  glUseProgram(g_program);
  if (g_uniform_size >= 0) {
    glUniform2f(g_uniform_size, static_cast<float>(w), static_cast<float>(h));
  }
  glBindBuffer(GL_ARRAY_BUFFER, 0);
  glEnableVertexAttribArray(0);
  glEnableVertexAttribArray(1);
  glVertexAttribPointer(0, 2, GL_FLOAT, GL_FALSE, sizeof(Vertex), &g_verts[0].x);
  glVertexAttribPointer(1, 4, GL_FLOAT, GL_FALSE, sizeof(Vertex), &g_verts[0].r);
  glDrawArrays(GL_TRIANGLES, 0, g_vert_count);
  glDisableVertexAttribArray(0);
  glDisableVertexAttribArray(1);

  // Restore.
  glUseProgram(static_cast<GLuint>(prev_program));
  glBindBuffer(GL_ARRAY_BUFFER, static_cast<GLuint>(prev_array_buffer));
  glBlendFuncSeparate(static_cast<GLenum>(prev_src_rgb), static_cast<GLenum>(prev_dst_rgb),
                      static_cast<GLenum>(prev_src_a), static_cast<GLenum>(prev_dst_a));
  if (prev_blend) glEnable(GL_BLEND); else glDisable(GL_BLEND);
  if (prev_depth) glEnable(GL_DEPTH_TEST); else glDisable(GL_DEPTH_TEST);
  if (prev_cull) glEnable(GL_CULL_FACE); else glDisable(GL_CULL_FACE);
  if (prev_scissor) glEnable(GL_SCISSOR_TEST); else glDisable(GL_SCISSOR_TEST);
  glViewport(prev_viewport[0], prev_viewport[1], prev_viewport[2], prev_viewport[3]);
  if (g_es_major >= 3) glBindVertexArray(static_cast<GLuint>(prev_vao));
  if (prev_fbo != 0) glBindFramebuffer(GL_FRAMEBUFFER, static_cast<GLuint>(prev_fbo));
}

EGLBoolean hook_swap(EGLDisplay dpy, EGLSurface surface) {
  draw_overlay(dpy, surface);
  return g_real_swap ? g_real_swap(dpy, surface) : EGL_TRUE;
}

EGLBoolean hook_swap_damage(EGLDisplay dpy, EGLSurface surface, EGLint* rects, EGLint n_rects) {
  draw_overlay(dpy, surface);
  if (g_real_swap_damage) return g_real_swap_damage(dpy, surface, rects, n_rects);
  return g_real_swap ? g_real_swap(dpy, surface) : EGL_TRUE;
}

}  // namespace

void overlay_install() {
  static bool installed = false;
  if (installed) return;
  installed = true;

  void* egl = dlopen("libEGL.so", RTLD_NOW | RTLD_GLOBAL);
  if (!egl) {
    __android_log_print(ANDROID_LOG_ERROR, LOG_TAG, "libEGL.so not found");
    return;
  }
  g_real_swap = reinterpret_cast<swap_fn>(dlsym(egl, "eglSwapBuffers"));
  if (g_real_swap) {
    int slots = hook_symbol("eglSwapBuffers", reinterpret_cast<void*>(hook_swap));
    __android_log_print(ANDROID_LOG_INFO, LOG_TAG,
                        "eglSwapBuffers hooked in %d GOT slots", slots);
  } else {
    __android_log_print(ANDROID_LOG_WARN, LOG_TAG, "eglSwapBuffers not found in libEGL");
  }
  g_real_swap_damage =
      reinterpret_cast<swap_damage_fn>(dlsym(egl, "eglSwapBuffersWithDamageKHR"));
  if (g_real_swap_damage) {
    int slots = hook_symbol("eglSwapBuffersWithDamageKHR",
                            reinterpret_cast<void*>(hook_swap_damage));
    __android_log_print(ANDROID_LOG_INFO, LOG_TAG,
                        "eglSwapBuffersWithDamageKHR hooked in %d GOT slots", slots);
  }
}
