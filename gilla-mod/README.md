# Gilla mod (root — Frida + local server proxy)

Mods for **Gilla** (`com.playgilla.gilla`, version 0.1.0, versionCode 507154, APK
`Gilla_0.1.0_507154.apk`, 928,235,667 bytes, sha256
`f9cd1a80b7bdd10fbdc2d40d9637969b49978f6cc8dab9be28e14848a00cc511`).

No APK repack: both mods stay outside the APK — a Frida inject (root) and a local
proxy server the game talks to.

## What the APK is (from the analysis in `analysis/report.txt`)

- Unity IL2CPP, arm64-v8a only (`lib/arm64-v8a/libil2cpp.so`, `libunity.so`),
  OpenXR VR build (`libopenxr_loader.so`, `libUnityOpenXR.so`), minSdk 29,
  targetSdk 34, package `com.playgilla.gilla`.
- Networking: **Photon Fusion** (`Fusion.Unity.dll`, `Photon.Realtime.dll`) and
  **PlayFab** (`PlayFab.dll`) for the account / economy side.
- `assets/gilla/main.bundle` (639 MB) and `content.bundle` (209 MB) hold the
  content.
- The IL2CPP metadata is wrapped: `global-metadata.dat` starts with `GMW1`
  and `libgmw.so` (`GillaMetaWrap`, `GillaMeta`) decrypts it for `libil2cpp.so`,
  so file-based IL2CPP dumpers do not work on this build — the Frida script uses
  the IL2CPP API at runtime instead.
- Game classes listed in `RuntimeInitializeOnLoads.json` include:
  `GillaStash`, `GillaStashSave`, `GillaLevel`, `GillaLevelPanel`,
  `GillaOwned`, `GillaOutfits`, `GillaPurchases`, `GillaMonsterSkins`,
  `MonsterChoice`, `ModMenu`, `ModMenuAccess` (method `Report`),
  `GillaPlayFabRoute`, `GillaItemCheat`, `GillaItemProof`, `GillaIntegrity`,
  `GillaNetGuard`, `GillaNetWatch`, `GillaBackpack`, `GillaMeta`,
  `GillaRoundCheck`, `GillaQuests`, `GillaWinStreak`, `NameTitles`,
  `GillaMenuStand`, `GillaComputer`, `GillaBoombox`, `GillaStreakBoard`.
  Note the game already ships its own `ModMenu` and item-cheat / item-proof
  classes (`GillaItemCheat`, `GillaItemProof`, `GillaIntegrity`), which is why a
  server-side dupe has to look like the game's own proof path.

## 1. Frida inject (root)

`frida/gilla.js` — runs in the Gilla process with frida-server (root) or with
Frida's `frida-server` on a Quest:

```sh
frida -U -f com.playgilla.gilla -l gilla-mod/frida/gilla.js     # spawn + inject
frida -U com.playgilla.gilla -l gilla-mod/frida/gilla.js          # attach
```

It waits for the IL2CPP domain, finds the `Assembly-CSharp` image, prints and
writes `/data/local/tmp/gilla-dump.txt` with every matching class (Stash, Level,
Menu, Owned, Outfit, Monster, PlayFab, Item, Integrity, NetGuard, Backpack …),
their fields with offsets and all their methods with pointers, then hooks every
method of those classes and logs the calls.

RPC calls from the REPL:

```js
rpc.exports.list('Stash')          // classes + fields + methods matching a regex
rpc.exports.dump('GillaStash')     // text dump of the match
rpc.exports.hookAll('Stash')       // hook + log every method
rpc.exports.unhookAll()
rpc.exports.call('GillaStash', 'ForgetOwed', 0)   // il2cpp_runtime_invoke a static method
```

The dump is what gives the real method / field names for the dupe, max level and
menu hooks (the metadata is wrapped, so they can only be read at runtime).

## 2. Server-type mod (local HTTPS proxy)

`server/gilla_proxy.py` — a mitmproxy addon that sits between Gilla and its
backend and rewrites PlayFab JSON responses:

- **max level**: PlayFab statistics and user-data keys `Level`, `PlayerLevel`,
  `XP`, `Experience` are raised to `max_level` (100) / `max_xp` (100000000);
- **stash dupe**: list values stored in user-data keys like `Stash`, `Inventory`,
  `Backpack` get `dupe_copies` extra copies (default 1);
- **unlocks**: false boolean flags under keys like `Unlocked`, `Monsters`,
  `Skins`, `Menus`, `Shop`, `Owned`, `Cosmetics` are set to true.

Every PlayFab request / response is logged to `server/gilla_proxy.log` so the
real key names can be verified and the rules tuned (`server/gilla_rules.json` is
optional and overrides the defaults).

Setup on a rooted device (`server/install_proxy.sh`):

```sh
# PC running mitmproxy (first run creates ~/.mitmproxy/mitmproxy-ca-cert.pem)
mitmproxy -p 8080 -s gilla-mod/server/gilla_proxy.py

# rooted device / Quest, with the device and PC on the same Wi-Fi
PROXY_HOST=192.168.1.50 PROXY_PORT=8080 bash gilla-mod/server/install_proxy.sh
```

The script puts the mitmproxy CA into `/system/etc/security/cacerts` (Unity's
`UnityWebRequest` only trusts system certificates) and sets
`settings put global http_proxy`. Remove it later with
`adb shell su 0 settings put global http_proxy :0`.

## Status (honest)

- **Checked from the APK:** package, size/sha256, Unity IL2CPP + OpenXR, Photon
  Fusion + PlayFab, the wrapped `GMW1` metadata + `libgmw.so`, the full list of
  game classes above (from `RuntimeInitializeOnLoads.json`).
- **Written but not run on a device:** both mods. The real stash / level field
  names and the exact PlayFab data keys are not known yet — the Frida dump and
  the proxy log are the first step that reveals them (send either back and the
  hooks can be wired to the exact methods: e.g. `GillaStash` / `GillaLevel` /
  `GillaOwned` / `ModMenu`).
- "All menus" was read as the game's in-game menus/`ModMenu` (the game has a
  `ModMenu` class and menu stands); "max level" as the account/character level
  in the `GillaLevel` / PlayFab stats; "stash dupe" as duplicating the stash
  entries via the stash save / PlayFab user data.
