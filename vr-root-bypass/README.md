# vr-root-bypass

A universal root / debug / instrumentation-detection hider for VR games on
Meta Quest (and other Android headsets): a Frida script (`bypass.js`) and a
POSIX shell runner (`run.sh`) that finds the game's PID and injects it.

Tested targets in mind: Unity IL2CPP and Unity Mono VR games (Gorilla Tag,
GILLA and similar), and native C/C++ games. Nothing here is specific to one
game or one build — the runner looks at the device's process table and the
Frida script resolves every function by exported symbol name at runtime.

## Files

| file | what it is |
|------|------------|
| `bypass.js` | Frida agent: hides root/debug traces from the game process |
| `run.sh` | POSIX `sh` runner: picks the game PID and injects `bypass.js` |
| `README.md` | this file |

## Quick start

On a computer with `adb` and a Frida CLI matching the `frida-server` on the
headset (USB or wireless adb):

```sh
sh run.sh                # auto: foreground VR game, else Unity/IL2CPP scan
sh run.sh --list         # show the candidates first
sh run.sh --dry-run      # show what would be injected
sh run.sh --package com.example.game
sh run.sh --pid 12345
sh run.sh --spawn --package com.example.game   # Frida starts the game itself
```

On the headset itself (Termux / `adb shell`, with a device-side
`frida-inject` available):

```sh
sh run.sh                # same script, local /proc detection, no adb needed
```

The runner checks `adb get-state`: if an adb device is attached it talks to it
over adb, otherwise it treats the current shell as the device.

## How the PID is chosen

1. `--pid N` — use it as is.
2. `--package P` / `--pkg P` — `pidof P`, first PID.
3. `--spawn --package P` — `frida -U -f P -l bypass.js` (hooks load before
   the game's own startup checks run).
4. `--match REGEX` — first process whose `/proc/<pid>/maps` matches `REGEX`.
5. Default, in order:
   - the resumed activity from `dumpsys activity activities`
     (`mResumedActivity` / `topResumedActivity`), unless it is the shell
     (`com.oculus.*`, `com.android.*`, `com.google.android.*`, `com.meta.*`);
   - otherwise every process whose maps load a Unity/IL2CPP/OVR/OpenXR library
     (`libil2cpp|libunity|libmono|libovr|libopenxr|libvr|libquest`) and whose
     uid is `>= 10000` (an installed app, not a system process).

The default is a heuristic: it picks the game that is in front of the user,
or the only Unity/IL2CPP app that is running. When two such games run at
once, pass `--package` or `--pid` from `--list`.

## What `bypass.js` hides

Everything is resolved at runtime — no addresses, no offsets, no game data.

- **libc paths** — `access`, `faccessat`, `faccessat2`, `stat`, `lstat`,
  `stat64`, `lstat64`, `fstatat`, `fstatat64`, `statx`, `readlink`,
  `readlinkat` return `-1` / `ENOENT`; `open`, `open64`, `openat`, `openat64`,
  `fopen`, `fopen64` return `-1` / `NULL` for matching paths (with `O_CREAT`
  dropped so nothing is created, and any fd the call still got is closed).
  Matching paths: the usual `su` / `magisk` / `daemonsu` / `supersu` / `ksud` /
  `knox` locations, basenames `su`, `magisk`, `magiskhide`, `magiskpolicy`,
  `daemonsu`, `supersu`, `ksud`, `busybox`, and any path containing
  `magisk`, `riru`, `zygisk`, `shamiko`, `lsposed`, `xposed`, `substrate`,
  `frida`, `linjector`, `gum-js-loop`, `supersu`, `kingroot`, `rootcloak`,
  `/data/adb/`, `/su/`.
- **System properties** — `__system_property_get`: `ro.debuggable` → `0`,
  `ro.secure` → `1`, `ro.build.tags` / `ro.build.keys` → `release-keys`,
  `ro.build.type` → `user`, `ro.boot.verifiedbootstate` → `green`,
  `ro.boot.flash.locked` → `1`, `ro.boot.veritymode` → `enforcing`,
  `ro.boot.vbmeta.device_state` → `locked`, `ro.boot.warranty_bit` /
  `ro.warranty_bit` → `0`, `sys.oem_unlock_allowed` → `0`,
  `init.svc.su` / `init.svc.magiskd` → `stopped`.
- **`/proc` reads** — `read()` output is filtered for fds opened on
  `/proc/self/maps` and `/proc/mounts` / `/proc/self/mountinfo` (lines with
  `magisk`, `riru`, `zygisk`, `shamiko`, `lsposed`, `xposed`, `substrate`,
  `frida`, `frida-agent`, `libgadget`, `linjector`, `gum-js-loop`, `supersu`,
  `daemonsu`, `kingroot` are dropped), and on `/proc/self/status` and
  `/proc/self/task/<tid>/status` (`TracerPid` is set to `0`).
- **Frida thread names** — threads whose `/proc/self/task/<tid>/comm` reads
  `gum-js-loop`, `gmain`, `gdbus`, `pool-frida` or contains `frida` are
  renamed to `main`.
- **Java layer** (when the game ships a Java/ART layer — Unity apps do):
  - `java.io.File.exists`, `isFile`, `isDirectory`, `canExecute`, `canRead`,
    `canWrite` → `false` for the matching paths above;
  - `android.os.Build`: `TAGS` → `release-keys`, `TYPE` → `user`,
    `KEYS` → `release-keys`, `FINGERPRINT` cleaned of `test-keys`,
    `userdebug`, `eng`;
  - `android.os.SystemProperties.get` → the fake properties above;
  - `android.os.Debug.isDebuggerConnected` / `waitingForDebugger` → `false`;
  - `java.lang.Runtime.exec` overloads and `java.lang.ProcessBuilder.start`
    → `java.io.IOException` ("error=2, No such file or directory") for
    commands whose program or argument is `su`, `magisk`, `magiskpolicy`,
    `daemonsu`, `supersu`, `ksud` or `busybox`;
  - `PackageManager.getPackageInfo` / `getApplicationInfo` → `NameNotFoundException`
    for Magisk, SuperSU, KernelSU, APatch, KingRoot, RootCloak and the other
    common root-manager packages; `getInstalledPackages(int)` filters them out
    of the list;
  - `Settings.Secure.getString` / `Settings.Global.getString`: `adb_enabled`,
    `development_settings_enabled` → `0`.

## What it does not hide (read this before blaming the script)

- **Direct syscalls** — checks made with inline assembly or a raw `syscall()`
  never go through the libc exports above.
- **Pre-opened descriptors** — a `/proc` file opened before the script was
  injected is not tracked by the `read()` filter (the libc path hooks are
  installed at injection time and catch everything after that).
- **`fopen` / `fread` on `/proc/self/maps`** — the read filter tracks fds
  the libc `open` hooks saw; a maps file opened via `fopen` that does not go
  through the hooked `open` is not filtered.
- **SELinux, kernel logs, hardware IDs, emulator checks** (fingerprints of
  the emulator itself, GPU/CPU strings, sensors) are out of scope; this is a
  root/debug/Frida hider only.
- The game's own checks that ran *before* injection (e.g. the game was already
  running and cached results) stay cached — use `--spawn` so hooks are in
  place first, or restart the game after attaching.

## Requirements

- A Quest (or other Android headset) with Frida access to the game process:
  `frida-server` running as root on the device and a matching `frida` CLI on
  the computer (`frida --version` must match `frida-server --version`), or a
  device-side `frida-inject` and adb (or a local shell on the headset).
- No root on the device is needed if the game itself is debuggable; a
  stock, release-signed game needs a privileged `frida-server`.

## Status

- `bypass.js`: syntax checked with `node --check` in CI; **not run on a
  device or in a game yet**.
- `run.sh`: syntax checked with `sh -n` in CI; **not run against a device
  yet** — the detection paths are written from the Android/Quest process
  layout (`dumpsys activity activities`, `pidof`, `/proc/<pid>/maps`,
  `/proc/<pid>/status`), not measured on a headset.
