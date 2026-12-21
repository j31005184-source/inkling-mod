# v0.app — Plus forever userscript

`v0-plus.user.js` is a Tampermonkey / Userscripts userscript for
`https://v0.app/*` (v0 by Vercel). It makes the browser treat the account as the
paid **Plus** plan (`v0-team`).

## Install

Save [v0-plus.user.js](v0-plus.user.js) into Tampermonkey (desktop) or the
Userscripts app (iOS Safari), enabled for `v0.app`, then reload v0.app.

## What it patches (taken from v0's own JS)

- **Plan map** (bundle: `"v0-free"` = Free, `"v0-level0"` = Free,
  `"v0-level3"` = Premium, **`"v0-team"` = Plus** (credits 30, price 30),
  `"v0-business"`, `"v0-enterprise"`).
- **What v0 reads**: `scopeUserDetails` has `v0plan` / `realv0Plan`; `planInfo`
  has `plan` / `livePlan` / `realPlan`; `teamRole`; `hasV0Entitlement`.
  The UI checks the free-plan set (`v0-free`, `v0-level0`) to show the Free
  badge and the upgrade prompts.
- **Daily limit**: `GET /chat/api/rate-limit` returns `{remaining, limit}`
  (Free plan: limited messages/day); the app blocks sending when
  `remaining <= 0`.
- **RSC / Next.js flight**: the initial page streams plan data as
  `self.__next_f.push([1, "0:{...\"v0plan\":\"v0-free\"...}"])`.

The script:

1. hooks `self.__next_f.push` at `document-start` and rewrites those flight
   strings before the app reads them;
2. hooks `window.fetch` and rewrites JSON / `text/x-component` responses and all
   `v0.app/api/...` responses (via a streaming transform, so streams keep
   streaming; SSE chat streams and HTML are left untouched):
   - `plan` / `realv0Plan` / `v0plan` / `scopeVercelPlan` / `livePlan` /
     `realPlan` / `slug` values `v0-free`, `v0-level0`, `free`, `anon` become
     `v0-team`;
   - `hasV0Entitlement: false` becomes `true`;
   - small `{remaining, limit}` objects (the rate-limit endpoint and daily usage)
     become `{remaining: 999999, limit: 999999}`, and `{usage, limit}` objects get
     `usage: 0` and `isWithinGracePeriod: true`;
3. shows a small blue **"Plus (spoof)"** pill for 5 seconds when the page loads.

## Limits (honest)

- This is a client-side spoof. v0's **server** enforces the real plan, message
  limits and credits, so a free account can still be told "you're out of credits /
  upgrade" by the backend even if the UI shows Plus. The script only changes
  what the browser thinks and shows.
- The plan labels/limits were read from the shipped JS; the actual JSON shapes
  returned by `/chat/api/rate-limit`, `/api/auth/info` (null when logged out) and
  the flight payload were checked while logged out — logged-in responses and the
  real server-side checks were not verified here.
