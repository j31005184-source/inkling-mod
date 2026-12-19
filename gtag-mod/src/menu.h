#pragma once

// Menu geometry in menu units (the overlay scales these to pixels).
constexpr float kMenuW = 320.0f;
constexpr float kMenuH = 180.0f;

constexpr float kSpeedBtnX = 208.0f;
constexpr float kSpeedBtnY = 48.0f;
constexpr float kSpeedBtnW = 96.0f;
constexpr float kSpeedBtnH = 32.0f;

constexpr float kArmsBtnX = 208.0f;
constexpr float kArmsBtnY = 96.0f;
constexpr float kArmsBtnW = 96.0f;
constexpr float kArmsBtnH = 32.0f;

struct MenuSnapshot {
  bool open;
  bool speed;
  bool long_arms;
  float pointer_x;
  float pointer_y;
};

// Y on the left controller: opens the menu, or closes it and turns the mods off.
void menu_toggle_open();
// Left thumbstick axes (-1..1); the pointer moves while the menu is open.
void menu_set_stick(float x, float y);
// Selects the toggle under the pointer when the menu is open.
void menu_click();
// Moves the pointer with the stick; called from the render hook.
void menu_tick(float dt);
void menu_snapshot(MenuSnapshot* out);
