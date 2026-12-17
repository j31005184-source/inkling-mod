# Inkling Mod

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
