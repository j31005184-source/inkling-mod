# v0.app — Plus forever userscript

`v0-plus.user.js` is a Tampermonkey / Userscripts userscript for
`https://v0.app/*` (v0 by Vercel). It makes the browser treat the account as the
paid **Plus** plan (`v0-team`), unlocks all models in the picker and maxes out
the shown credits and daily limits.

## Which plan allows all models?

From v0's pricing cards (https://v0.app/pricing) and the app's own JS:

| Plan | Slug | Price | Models |
|---|---|---|---|
| Free | `v0-free` / `v0-level0` | $0 | **all models only for the first 30 days**; after that only `allowedModelIds` (the app's text says "v0 Mini" by default) |
| **Plus** | `v0-team` | **$30/user/month** | **"Access to all models"** — cheapest plan that lists it |
| Business | `v0-business` | $100/user/month | "Access to all models" |
| Enterprise | `v0-enterprise` | Custom | "Access to all models" |

So **Plus (`v0-team`) is the one** — it's the cheapest plan whose card says
"Access to all models" (plus "Everything from Free", 30 credits, daily login
credits, etc.). The script spoofs Plus.

Also on the site: "Use your ChatGPT plan in v0" (login) links a ChatGPT plan,
which adds `chatgptAllowanceModelIds` to the model picker on top of the free
plan.

The in-app notice confirms the Free rule: "After your first 30 days, the free
plan includes only v0 Mini. Upgrade to unlock every model."

## Install

Save [v0-plus.user.js](v0-plus.user.js) into Tampermonkey (desktop) or the
Userscripts app (iOS Safari), enabled for `v0.app`, then reload v0.app. The
script has `@downloadURL` / `@updateURL` pointing at the raw file in this repo,
so Tampermonkey can update it.

## What it patches (taken from v0's own JS)

- **Plan map**: `"v0-free"` / `"v0-level0"` = Free, `"v0-level3"` = Premium,
  `"v0-team"` = Plus (credits 30, price 30), `"v0-business"`, `"v0-enterprise"`,
  `"v0-platform"`.
- **Where the app reads the plan from**:
  - `GET /api/plan` → **`currentPlanSlug`** — this is `planSlug`, and the
    `userOnFree` check is `isFreePlan(planSlug)`. (v1.0 missed this key — that is
    why the plan stayed Free in the UI.)
  - `GET /api/chat/scoped/user` → `v0plan` / `realv0Plan`, `scopeVercelPlan`,
    `hasV0Entitlement`.
  - flight / RSC payloads → `plan`, `livePlan`, `realPlan`, `teamPlan`, `slug`.
- **Model picker (free-tier restriction)**:
  - flags `lmmo` (`lowWTPMiniModelOnlyEnabled`) → `false`;
  - flag `ftr` (`freeTierModelRestrictions`, `{active, allowedModelIds,
    restrictsAt, windowDays}`) → `null` (no restriction);
  - `shouldRestrictToMini` → `false`.
- **Daily limits**:
  - `GET /chat/api/rate-limit` → `{remaining, limit}` (3/day logged out);
  - `GET /api/chat/global/daily-model-usage` → `{usage, isWithinGracePeriod}`
    (v1.0 didn't match this shape, only `{remaining, limit}`);
  - `GET /api/chat/global/free-fix-with-v0-usage` → `{usage, limit, remaining}`.
- **Credits** (v1.2.0): `GET /chat/api/plan-info` returns the billing object
  the app reads credits from:
  - `balance: { remaining, total, blocks }` → `remaining` and `total` become
    999999 (`remaining / total` is the "credits" line shown in the sidebar);
  - `onDemand: { balance, spendableBalance, blocks }` → both become 999999
    (the "purchased credits" line);
  - `sharedPoolAllowance: { access, monthlyCredits, limit, remaining }` →
    `access` `"none"` becomes `"limited"`, `monthlyCredits` / `limit` /
    `remaining` become 999999;
  - `GET /v1/credits` (AI Gateway) `{balance, total_used}` → `balance`
    becomes `"999999"`.
  `999999` is the script's `BIG` constant — edit it to any other ceiling.
- **RSC / Next.js flight**: the initial page streams data as
  `self.__next_f.push([1, "0:{...}"])`; the script hooks `push` at
  `document-start` and rewrites those strings before the app reads them.

The script:

1. hooks `self.__next_f.push` at `document-start` and rewrites flight strings;
2. hooks `window.fetch` and rewrites JSON / `text/x-component` responses and
   v0 `.../api/...` responses (via a streaming transform; SSE
   `text/event-stream` and HTML are left alone);
3. shows a small blue **"Plus (spoof) · N ✓"** pill in the bottom-right corner
   (it stays; tap it to hide). `N` is the number of payloads rewritten. If the
   pill is not there, the userscript is not running in that tab. The console
   logs `[v0-plus] installed — spoofing v0 Plus (v0-team)`, and
   `window.__v0plus` holds the version and counters.

## Limits (honest)

- This is a client-side spoof. v0's **server** enforces the real plan, message
  limits, credits and model access, so a free account can still be told "you're
  out of credits / upgrade" by the backend even when the UI shows Plus. The
  script changes what the browser thinks and shows.
- Logged-in API responses (`/api/plan`, `/api/chat/scoped/user`) were checked
  against v0's client code but not against a logged-in account here (they
  return 403/401 when logged out).
