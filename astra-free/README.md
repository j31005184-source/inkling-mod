# AIFreeForever — GPT-6.3 Astra chat userscript

`astra-free.user.js` is a Tampermonkey / Userscripts starter script for
`https://aifreeforever.com/*` (AIFreeForever, one of the sites that offers
OpenAI **GPT-6.3 Astra** in a free chat). It spoofs the two gates the page
checks before chatting.

## Sites that offer GPT-6.3 Astra (found by web search)

| Site | URL | Notes |
|---|---|---|
| **AIFreeForever** | https://aifreeforever.com/chat/gpt-6-3-astra | free messages, first few without sign-up — the one scripted here |
| EaseMate AI | https://www.easemate.ai/gpt-6-3-astra | free without account, more usage with sign-in / check-ins |
| 1min.AI | https://1min.ai/free-ai-chat-with-gpt-6-3-astra | free credit tier, no registration to start |
| PicLumen | https://www.piclumen.com/model/gpt-6-3-astra/ | free workspace, usage caps |
| ChatX | https://chatx.ai/chatgpt | Astra with a free account |
| Arena.ai | https://arena.ai/ | free chat mode (may ask for login) |
| DeepAI | https://deepai.org/chat | lists GPT-6.3 Astra |
| OpenRouter | https://openrouter.ai | paid API ($8 / 1M in, $40 / 1M out) |
| ChatGPT / Codex | https://chatgpt.com | GPT-6.3 Astra for Plus, Pro, Business, Edu, Enterprise |

GPT-6.3 Astra model id: `gpt-6.3-astra` (OpenAI), `openai/gpt-6.3-astra` on the
Vercel AI Gateway that v0 uses.

## What the AIFreeForever script patches (from the site's own JS)

- `GET /api/chat-pass` → `{need:false, has:true, key:"", talk:true, oc:true,
  ck:"0x4AAAAAADGj2nznqyRfB0Lj"}` — the chat-pass / Cloudflare Turnstile gate
  (`/page-pass.js`). That script caches a pass in sessionStorage
  `aiff-pp-off-chat` / `aiff-pp-off-image` / `aiff-pp-off-tools` for 6e5 ms and
  sets `window.__aiffPassTalk` / `window.__aiffNoChecks`. The userscript
  pre-seeds those and answers `/api/chat-pass` with `{need:false, has:true}`.
- `GET /api/model-caps` → `{capped:["grok-4","deepseek-v4-flash-0731",
  "inkling-2-mini","qwen-4","gpt-6-3-astra","kimi-k2-6"]}` — the header script
  marks these pages as capped; the userscript answers `{capped:[]}`.
- `GET /api/chat-models` → forces `available:true` / `why:"forced-on"` on all
  models and empties `lowPages`.

The script also shows a small purple **"Astra (spoof)"** pill (tap to hide).

## Status / limits (honest)

- This is a first version: I read `/api/chat-pass`, `/api/model-caps` and
  `/api/chat-models` from the live site, but the actual chat send endpoint and
  its own caps/rate-limit response were not captured here. If the send is
  capped server-side, the next step is to log the POST (DevTools → Network) and
  patch its response the same way the v0 script does.
- Everything is client-side; the server still enforces its own limits.
