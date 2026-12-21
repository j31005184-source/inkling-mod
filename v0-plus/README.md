# v0.app — Plus forever userscript

`v0-plus.user.js` is a Tampermonkey / Userscripts userscript for
`https://v0.app/*` (v0 by Vercel). It makes the browser treat the account as the
paid **Plus** plan (`v0-team`), unlocks all models in the picker, maxes out the
shown credits and daily limits, strips the server's "out-of-credits" task-stop
and swallows the server's LLM error rows so neither the Out of Credit card nor
the red "Something went wrong." banner shows.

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
- **Out-of-credit stop** (v1.3.0): when v0's server ends a turn for lack of
  credits, the assistant message carries a part
  `{type: "task-stopped-v1", parts: [{type: "out-of-credits"}]}`. That part is
  what renders the **"Out of Credit — v0 stopped because you are out of credit.
  Please add more credit to continue."** card with the Buy Credit / Upgrade Plan
  button (chunk `18n8jvab5bngi.js`; status `"Subscription required"` when
  `onDemand.balance > 0` but `spendableBalance <= 0`). The script renames the
  part type to `continued` so the card no longer renders:
  - in stored chat messages (JSON: `/api/chat/chat/messages`,
    `/api/chat/chat/latest`, `/api/chat/chat/messages/range`, flight data);
  - in the live chat stream from `POST /chat/api/chat`, which is
    `text/event-stream` and is now patched line by line (`data: {...}` JSON);
  - and it drops the `x-v0-preflight-credit-stop` response header.
- **RSC / Next.js flight**: the initial page streams data as
  `self.__next_f.push([1, "0:{...}"])`; the script hooks `push` at
  `document-start` and rewrites those strings before the app reads them.

The script:

1. hooks `self.__next_f.push` at `document-start` and rewrites flight strings;
2. hooks `window.fetch` and rewrites JSON / `text/x-component` responses, v0
   `.../api/...` responses (via a streaming transform) and v0
   `text/event-stream` chat streams (line by line); HTML is left alone;
3. shows a small blue **"Plus (spoof) · N ✓"** pill in the bottom-right corner
   (it stays; tap it to hide). `N` is the number of payloads rewritten. If the
   pill is not there, the userscript is not running in that tab. The console
   logs `[v0-plus] installed — spoofing v0 Plus (v0-team)`, and
   `window.__v0plus` holds the version and counters.
4. (v1.6.0) the chat stream from `POST /chat/api/chat` is **not** SSE: it is one
   JSON row per line — each row is a **JSON Patch** op list applied to the
   assistant `content.value` array (the client's `readRow` does
   `JSON.parse(line)` then `patch(value, ops)`), plus `null` heartbeats and error
   rows starting with `V0CHAT_LLM_ERROR…`. That row makes the client set
   `finishReason: "provider_server_error:<category>"`; the red banner
   **"Something went wrong. Please edit, retry or delete your message."** also
   shows when the assistant message's `content.value` is empty for 2 s (the
   banner condition is `interrupted || isLlmError || emptyContent`). The script:
   - patches every row JSON like any other payload (out-of-credits part renamed);
   - turns an error row into `null` (a heartbeat) so the client does not set the
     error finishReason;
   - appends one synthetic JSON-Patch row when the chat stream carried an error
     row: `[{"op":"add","path":"/-","value":[1,{"finishReason":"stop","visibleDone":true}]}]`
     — content entries are `[0, "markdown…"]` and `[1, {metadata}]` (metadata
     holds `finishReason`, `visibleDone`, `usage`, …), so this makes the message
     non-empty and finished;
   - rewrites `finishReason: "provider_server_error…"` → `"stop"` and gives empty
     assistant messages a `[1, {finishReason:"stop", visibleDone:true}]` entry
     in JSON responses, so old messages lose the red banner on reload;
   - the pill now shows the script version (`Plus (spoof) v1.6 · N ✓`) and the
     raw error line when one was seen. Known categories in the app's map:
     `input-too-long`, `invalid-image`, `large-image`, `too-many-attachments`,
     `content-filtering`, `failed-to-process-image`, `image-exceeds-dimensions`,
     `overloaded`, `tool-history-integrity`, `default` ("Something went wrong.").

## Real account data (checked logged in, v1.7.0)

Read with the userscript off from a real Free account (v0.app logged in):

- `GET /api/auth/info` → `v0plan: "v0-free"`, `realv0Plan: "v0-free"`, `plan: "hobby"`.
- `GET /api/chat/scoped/user` → `{plan: "hobby", v0plan: "v0-free",
  realv0Plan: "v0-free", teamRole: "OWNER", teamId, teamName}` (no `scope`).
- `GET /api/plan` → `currentPlanSlug: "v0-level0"`, `current.planSlug:
  "v0-level0"`, `current.planName: "Free"`, `plans: [{name:"Free", slug:"v0-free",
  items:[]}, …]` — the plan list entries keep their `slug` (v1.7 skips objects
  with `price`/`items` when renaming `slug`).
- `GET /chat/api/plan-info` → `{plan: "v0-free", livePlan: "v0-free", realPlan:
  "v0-free", freeCreditPolicy: {cadence:"one-time", amount:5}, balance:
  {remaining: 0, blocks: [], total: 5}, onDemand: {balance: 0,
  activeLedgerBalance: 0, spendableBalance: 0, blocks: [], activeCurrency:
  "ai_credits"}, billedInArrears: false}` (no `sharedPoolAllowance`).
- `GET /chat/api/rate-limit` → `{remaining: 5, reset, limit: 5}`;
  `/api/chat/global/daily-model-usage` → `{ok:true, value:{usage:0,
  isWithinGracePeriod:true, reset}}`.
- `GET /api/chat/chat/messages?chatId=…` → the assistant message is
  `{finishReason: "other", content: {type:"message-binary-format", value:
  [[0, [["AssistantMessageContentPart", {part: {type: "task-stopped-v1", parts:
  [{type: "out-of-credits"}]}}]]], [1, {}]]}}` — i.e. the credit stop is a
  part in `content.value`, and the `[1, {}]` metadata has no `finishReason`.

v1.7.0: plain JSON responses are now read whole (`res.text()`) so `JSON.parse` +
`patchObject` actually run — before, the body was cut into brace-sized chunks
and only the text regexes ran, so structural patches (the `[1, {finishReason,
visibleDone}]` metadata entry, the empty-content entry) never applied. The
chat stream (JSON rows, `isChat`) now goes through the line patcher regardless
of its content type.

## Limits (honest)

- This is a client-side spoof. v0's **server** enforces the real plan, message
  limits, credits and model access, so a free account can still be told "you're
  out of credits / upgrade" by the backend even when the UI shows Plus. The
  script changes what the browser thinks and shows.
- The real Free account checked had `balance.remaining: 0` of `total: 5` (the
  one-time $5 free credit already used), onDemand 0, rate-limit 5/5 — so v0's
  server still ends each new turn with `task-stopped-v1 out-of-credits`.
  Also, that chat was on model `openai/gpt-6.3-astra` (a gateway model the
  Free plan does not include — "Access to all models" is Plus/Business/
  Enterprise); the client-side unlock doesn't change the server entitlement.
- In particular, the out-of-credit **stop itself** (v1.3.0) is a server decision:
  the script hides the card and stops the client-side limit checks (rate limit,
  `isOutOfCredits(planInfo)`, the prompt-form limits gate), but if the account's
  real credits are 0 the server can still end the turn without generating.
- After v1.2 let the prompt through, v0's server answered with an LLM error
  (`V0CHAT_LLM_ERROR`, red "Something went wrong." banner) instead of the
  out-of-credits card — the script cannot fix a server-side model/credit
  refusal. v1.5.0/v1.6.0 swallow that error row and add a finished content row
  so the banner goes away (the message then ends, possibly with no generated
  text) and keep the raw line in the pill / `window.__v0plus.stats.lastError`
  for diagnosis.
- Logged-in API responses (`/api/plan`, `/api/chat/scoped/user`) were checked
  against v0's client code but not against a logged-in account here (they
  return 403/401 when logged out).
