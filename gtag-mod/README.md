# Gorilla Tag mod menu .so (for Quest Tools)

`libgtmenu.so` is an arm64-v8a Android shared library meant to be loaded into
Gorilla Tag on Meta Quest by Quest Tools. It is built with the Android NDK in
GitHub Actions and uploaded as the `GorillaTag-mod-menu-lib` artifact.

## What it does

- Draws a small menu in the headset over the game (GLES2 overlay drawn in the
  `eglSwapBuffers` hook; a copy is drawn in each eye half when the surface is
  double-wide).
- **Y on the left controller** opens the menu, and the next Y press closes it.
  Closing the menu turns the mods off and puts the player values back.
- Two toggles:
  - **Speed boost** — multiplies `GorillaLocomotion.Player.maxJumpSpeed` and
    `jumpMultiplier` by 4 while the menu is open and the toggle is on.
  - **Long arms** — multiplies `GorillaLocomotion.Player.maxArmLength` by 2
    while the menu is open and the toggle is on.
- Pointer: the left thumbstick moves it (`STICK:MOVE`), the left trigger (or
  `KEYCODE_BUTTON_L2` / the thumbstick click) selects a toggle (`TRIG:SELECT`).

## How it attaches

The library has a `__attribute__((constructor))` that starts a thread and
waits up to 120 s for `libunity.so` (Gorilla Tag seen from another process is
not a target). Then it:

1. hooks `eglSwapBuffers` and `eglSwapBuffersWithDamageKHR` by rewriting the
   GOT/relocation slots of the loaded libraries (plain RELA and Android packed
   APS2 relocations are both read);
2. hooks `AInputQueue_getEvent` and `AInputQueue_preDispatchEvent` from
   `libandroid.so` to see the Y key, left stick axes and left trigger, and
   consumes the Y key event so the game does not also get it;
3. resolves the IL2CPP API from `libil2cpp.so` (`il2cpp_domain_get`,
   `il2cpp_class_from_name`, `il2cpp_class_get_method_from_name` for
   `get_Instance`, `il2cpp_field_get_value` / `il2cpp_field_set_value`) and
   applies/restores the player fields from the render hook.

`JNI_OnLoad` is exported too, in case the loader uses `System.loadLibrary`.

## Build

```sh
bash gtag-mod/build.sh        # needs ANDROID_NDK_HOME (or the runner's SDK NDK)
```

The script builds `dist/libgtmenu.so` with
`aarch64-linux-android29-clang++ -shared` and `-nostdlib++` (no libc++ shared
dependency). The workflow `.github/workflows/build-gtag-mod.yml` runs the
script, checks the ELF with `gtag-mod/tools/verify_so.py`, and uploads the
`.so` artifact.

## Loading with Quest Tools

Put `libgtmenu.so` where Quest Tools loads Gorilla Tag mods from (or let Quest
Tools `dlopen` it into the Gorilla Tag process). It has to run inside Gorilla
Tag's own process, after `libunity.so` is loaded.

## Logs

```sh
adb logcat -s gtmenu
```

prints: library loaded, waiting for libunity, hook slot counts, GL overlay
ready, Y presses and toggle clicks, and the player instance values it found.

## Not verified yet

Built and ELF-checked in CI only; nothing here was run on a Quest. The player
lookup expects `GorillaLocomotion.Player` (also tries `GTPlayer` /
`GorillaPlayer`) with `maxArmLength`, `maxJumpSpeed`, `jumpMultiplier`, and
`KEYCODE_BUTTON_Y` for the left Y button. If a Gorilla Tag build differs, the
log lines above show which lookup failed. This is only the menu + Speed boost
+ Long arms; the anti-cheat bypass, sliders and saved settings are not part
of this library yet.
