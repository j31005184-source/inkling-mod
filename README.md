# Modding notes — Inkling + Claude

## Inkling Mod (WebView)

Modded build of `Inkling-inkilingai.apk-20261216-204102-307-3130-1797424867525.apk`
to unlock the paid models.

## What the APK is

An Android WebView shell (`inkilingai.apk`, targetSdk 37) that loads
`assets/www/index.html` (301 KB). Every model and every "plan" check lives in
that HTML file — there is no billing SDK, no server-side subscription check.

- `MODELS` — the model list.
- `TIER` / `planOf(id)` — which tier ('pro', 'max', 'ultra') owns a model.
- `SUB.plan` — the active plan, read from `localStorage["inkling-plan"]` and verified
  locally with `parseCode` / `actKey`.
- `planOK(id)` — the single gate: `RANK[planOf(id)] <= RANK[SUB.plan]`.

All requests go to Groq (embedded key, `qwen/qwen3.8-27b` + `gpt-oss-120b/20b` fallback)
or the keyless `api.jarvisclaw.ai` backup, regardless of which model the UI shows.

## Patch (`tools/patch_index.py`)

Three exact-string edits in `assets/www/index.html`:

| # | old | new |
|---|-----|-----|
| 1 | `const SUB={plan:'free',pending:null};` | `const SUB={plan:'ultra',pending:null};` |
| 2 | `if(pc&&normKey(r.key)===actKey(pc.code))SUB.plan=pc.plan` | `if(pc&&normKey(r.key)===actKey(pc.code))SUB.plan='ultra'` |
| 3 | `const planOK=id=>RANK[planOf(id)]<=RANK[SUB.plan];` | `const planOK=id=>true;` |

The script aborts unless each old string occurs exactly once, rebuilds the ZIP
(keeping every entry as-is except `assets/www/index.html`), drops the old v1
signature files (`META-INF/MANIFEST.MF`, `META-INF/DEBUG.SF`, `META-INF/DEBUG.RSA`),
then the workflow zipaligns and signs with APK Signature Scheme v2.

## Build

GitHub Actions (`.github/workflows/build-modded-apk.yml`), on push to `main`:

1. `python3 tools/patch_index.py`
2. `zipalign -p -f 4`
3. `apksigner sign --v2-signing-enabled true --v1-signing-enabled false` (fresh
   keystore, debug-only password `inkling`)
4. Verifies the signed APK and the patched HTML strings
5. Uploads `Inkling-modded.apk` as the `Inkling-modded-apk` artifact

Download the artifact from the run page on GitHub. It is signed with a generated
debug keystore, so uninstall the original app first if the signatures clash.

## Provenance

- Build: `Inkling-inkilingai.apk-20261216-204102-307-3130-1797424867525.apk`
- Size: 8,503,780 bytes
- SHA-256: `f73115e345b1e2eafd7c12448c31437aa2188eec40a96fbbdc966542b378f4cc`
  (matches the MediaFire `hash` for quickkey `7pf3kmc977okt59`)

The patch does not edit `AndroidManifest.xml`, `classes*.dex`, `resources.arsc`,
or any resource — only the WebView asset.



---

# Claude Mod (real Anthropic app, subscription level)

Modded build of `Claude.apk` (GoFile `u90jZAnC`): the real Anthropic Claude
Android app (`com.anthropic.claude`, versionName 1.261216.19, minSdk 32,
targetSdk 37) with the client-side subscription level forced to `MAX`.

## What the APK is

- 72,917,920 bytes, MD5 `7ed361e3223652d6fe4dd6f2566e0b9d`; 7 dex files
  (`classes.dex` … `classes7.dex`, ~70 MB of dex), R8-obfuscated class names.
- Original signature: `CN=Android, OU=Android, O=Google Inc. …` (AOSP test key),
  so the upload was already re-signed by whoever put it on GoFile.
- Models are not listed in the app — the model picker data comes from the
  server. "opus" in the code is the Opus audio codec (voice), not the model.

## Where the plan state lives (jadx output of this build)

- `c82.g9` — the `SubscriptionLevel` enum, fields obfuscated: `CG` (free),
  `CH` (pro), `CJ` (max), `CK` (raven); string values `free` / `pro` / `max` /
  `raven`; type label `com.anthropic.claude.api.account.SubscriptionLevel`.
- `c82.cf.H(dt)` — the single mapping from account tags to the enum:
  `"raven"` → `CK`, `"claude_max"` → `CJ`, `"claude_pro"` → `CH`, else `CG`.
  `D(dt)` = `dt.G != null` (RavenType TEAM/ENTERPRISE);
  `P(dt)` = `!H(dt).B() || D(dt)`; `M(dt)` = `dt.N == "google_play_subscription"`.
- `f22.cp6.B()` — consumer paid check: `{PRO, MAX}.contains(H(dt))` and not a
  Team/Enterprise org.
- `i95.cz` — `GooglePlaySubscriptionManager`: upgrade flow picked from
  `H(dt).ordinal()` (0 paid conversion, 1 pro_to_max, 2 max tier change, else
  the error "startBilling reached with non-IAP subscription level").
- `j23.m.B6(g9, fc)` — plan display-name string resource per level;
  `e80.b1` — `UsagePlan` {level, rateLimitTier}; `j49.b4` — subscription
  details model; `j49.b5` — plan-change target (PRO / MAX).

Server-side limits (messages, model access, usage) still belong to the account
on Anthropic's servers — the patch only changes the level the client derives.

## Patch (`claude/build_claude_mod.py`)

```
.method public static final H(Lc82/dt;)Lc82/g9;
    .locals 1

    sget-object v0, Lc82/g9;->CJ:Lc82/g9;   # MAX — field name from the claude_max branch

    return-object v0
.end method
```

The enum fields are obfuscated, so `->MAX` would be an unresolved reference
(`NoSuchFieldError` at runtime). The script reads the field name from the
original `claude_max` branch and asserts it exists in `c82/g9.smali`.

## Build (.github/workflows/build-claude-mod.yml)

1. Download the APK from GoFile (guest `accountToken` cookie).
2. Find the dex that *defines* `Lc82/cf;` via its `class_defs` (`classes.dex`).
3. `baksmali d` (baksmali/smali 3.0.10 fat jars) into `claude/smali`.
4. Patch `c82/cf.smali` `H`, `smali a` → patched `classes.dex`.
5. Rebuild the zip with the same entry properties (the APK has no v1
   signature files to drop), `zipalign -p -f 4`.
6. Fresh keystore, `apksigner sign` (v3 only — minSdk 32 so no v2 block is
   written), `verify`, `zipalign -c 4`.
7. Re-baksmali the patched dex out of the signed APK and print `H` as proof.
8. Upload `dist/Claude-modded.apk` as the `Claude-modded-apk` artifact.

Result: 73,163,617 bytes, SHA-256
`a77a97d99d1e7c59279c373d9b3b24c619f9d2cb32c57cbe3e8e2958f90b01bb`
(artifact `17166502101`, run 50162662806). `zipalign -c 4` clean; v3 signer
`CN=Claude Mod`; patched `H` re-disassembled from the signed APK.
