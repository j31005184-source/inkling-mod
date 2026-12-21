// ==UserScript==
// @name         v0.app — Plus forever (plan spoof)
// @namespace    v0-plus-forever
// @version      1.7.0
// @description  Makes v0.app treat this browser as the paid Plus plan (v0-team): rewrites the plan fields (/api/plan currentPlanSlug, scoped user/team, flight payload), unlocks all models (lmmo / ftr flags), maxes out the credits + rate limits, strips the out-of-credits task-stop, and marks messages finished (adds finishReason/visibleDone to the [1,{...}] metadata entry) so the red "Something went wrong" banner does not render.
// @match        https://v0.app/*
// @match        https://v0.dev/*
// @run-at       document-start
// @grant        none
// @noframes
// @downloadURL  https://raw.githubusercontent.com/j31005184-source/inkling-mod/main/v0-plus/v0-plus.user.js
// @updateURL    https://raw.githubusercontent.com/j31005184-source/inkling-mod/main/v0-plus/v0-plus.user.js
// ==/UserScript==

(function () {
  'use strict';

  // Plan slugs from v0's own JS: v0-free / v0-level0 = Free, v0-level3 = Premium,
  // v0-team = Plus ($30, credits 30), v0-business, v0-enterprise, v0-platform.
  // Plus is the cheapest plan whose pricing card lists "Access to all models".
  var PLUS = 'v0-team';
  var FREE_PLANS = ['v0-free', 'v0-level0', 'free', 'anon', ''];
  // Where the app reads the plan from:
  //   GET /api/plan            -> currentPlanSlug (this is what useIsUserOnFree checks)
  //   GET /api/chat/scoped/user -> v0plan / realv0Plan
  //   other payloads           -> plan / livePlan / realPlan / ...
  var PLAN_KEYS = ['plan', 'realv0Plan', 'v0plan', 'scopeVercelPlan', 'livePlan',
    'realPlan', 'teamPlan', 'currentPlanSlug', 'planSlug', 'currentPlan'];
  var BIG = 999999;
  var TAG = '[v0-plus]';

  var stats = { json: 0, text: 0, lastError: '' };
  var llmErrorCount = 0;
  window.__v0plus = { version: '1.7.0', plan: PLUS, stats: stats };

  function log(msg) {
    try { console.info(TAG, msg); } catch (e) {}
  }
  log('installed — spoofing v0 Plus (' + PLUS + ')');

  // ------------------------------------------------------------ JSON patcher --
  function patchObject(obj, depth) {
    if (!obj || typeof obj !== 'object' || depth > 14) return;
    if (Array.isArray(obj)) {
      // content.value entries: [0, ...] = parts, [1, {metadata}] = metadata
      // ({finishReason, visibleDone, usage, ...}). The real stored message from
      // /api/chat/chat/messages has [1, {}] (no finishReason) and a
      // task-stopped-v1 {type:"out-of-credits"} part. Mark the metadata as a
      // normal finish so the app's "interrupted || isLlmError || emptyContent"
      // banner condition stays false.
      if (obj.length === 2 && obj[0] === 1 && obj[1] && typeof obj[1] === 'object' && !Array.isArray(obj[1])) {
        if (obj[1].finishReason === undefined || obj[1].finishReason === null) obj[1].finishReason = 'stop';
        if (obj[1].visibleDone === undefined) obj[1].visibleDone = true;
      }
      for (var i = 0; i < obj.length; i++) patchObject(obj[i], depth + 1);
      return;
    }
    var keys = Object.keys(obj);
    var num = function (k) { return typeof obj[k] === 'number'; };

    // "v0 stopped because you are out of credit" — the server ends the turn
    // with a task-stopped-v1 part {type:"out-of-credits"}. Rename the part type
    // so the app's out-of-credit card / Buy Credit action never renders.
    if (obj.type === 'out-of-credits') obj.type = 'continued';
    // Assistant message with no content at all (failed turn): the app renders
    // "Something went wrong." red banner when content.value.length === 0.
    // Content entries are [0, "markdown"] / [1, {metadata}] — add a finished
    // metadata entry so the message is non-empty and looks finished.
    if (obj.role === 'assistant' && obj.content && typeof obj.content === 'object' &&
        Array.isArray(obj.content.value) && obj.content.value.length === 0) {
      obj.content.value.push([1, { finishReason: 'stop', visibleDone: true }]);
    }
    // A failed model call is reported as finishReason "provider_server_error:<cat>"
    // and renders the red "Something went wrong. Please edit, retry or delete
    // your message." banner (see the errorCategory map in the app).
    if (typeof obj.finishReason === 'string' && obj.finishReason.indexOf('provider_server_error') !== -1) {
      obj.finishReason = 'stop';
    }

    for (var j = 0; j < keys.length; j++) {
      var key = keys[j];
      var val = obj[key];
      if (PLAN_KEYS.indexOf(key) !== -1 && typeof val === 'string' && FREE_PLANS.indexOf(val) !== -1) {
        obj[key] = PLUS;
      } else if (key === 'slug' && typeof val === 'string' && FREE_PLANS.indexOf(val) !== -1 &&
                 !('price' in obj) && !('items' in obj)) {
        // (plan entries in /api/plan `plans: [{name, slug, items}]` keep their slug)
        obj[key] = PLUS;
      } else if (key === 'hasV0Entitlement' && val === false) {
        obj[key] = true;
      } else if (key === 'lmmo' && val === true) {
        // lowWTPMiniModelOnlyEnabled — free plan limited to v0 Mini
        obj[key] = false;
      } else if (key === 'ftr' && val && typeof val === 'object') {
        // freeTierModelRestrictions {active, allowedModelIds, restrictsAt, windowDays}
        obj[key] = null;
      } else if (key === 'shouldRestrictToMini' && val === true) {
        obj[key] = false;
      }
      if (val && typeof val === 'object') patchObject(val, depth + 1);
    }

    // Credits and usage counters (small objects only).
    // v0's plan info (/chat/api/plan-info) carries:
    //   balance: { remaining, total, blocks: [{currentBalance, metadata:{promo}}] }
    //   onDemand: { balance, spendableBalance, blocks }
    //   sharedPoolAllowance: { access: "none"|"limited"|..., monthlyCredits, limit, remaining }
    // and out-of-credits is decided from balance.remaining / onDemand.spendableBalance.
    if (keys.length <= 12) {
      var hasBlocks = Array.isArray(obj.blocks);
      if (num('remaining') && (num('limit') || num('total') || hasBlocks)) {
        obj.remaining = BIG;
        if (num('limit')) obj.limit = BIG;
        if (num('total')) obj.total = BIG;
      }
      if (hasBlocks || (num('balance') && num('spendableBalance'))) {
        if (num('balance')) obj.balance = BIG;
        if (num('spendableBalance')) obj.spendableBalance = BIG;
        if (num('total')) obj.total = BIG;
      }
      if ('access' in obj && (num('monthlyCredits') || num('limit'))) {
        if (num('remaining')) obj.remaining = BIG;
        if (num('limit')) obj.limit = BIG;
        if (num('monthlyCredits')) obj.monthlyCredits = BIG;
        if (obj.access === 'none') obj.access = 'limited';
      }
      if (num('usage')) {
        // daily-model-usage: {usage, isWithinGracePeriod}; free-fix / rate limit:
        // {usage, limit, remaining}
        obj.usage = 0;
        if (typeof obj.isWithinGracePeriod === 'boolean') obj.isWithinGracePeriod = true;
        if (num('limit')) obj.limit = BIG;
        if (num('remaining')) obj.remaining = BIG;
      }
    }
    // AI Gateway credits (/v1/credits): { balance: "12.34", total_used: "..." }
    if (typeof obj.balance === 'string' && typeof obj.total_used === 'string' &&
        /^\d+(\.\d+)?$/.test(obj.balance)) {
      obj.balance = String(BIG);
    }
  }

  var FREE_RE = '(?:v0-free|v0-level0|free|anon)';
  var KEY_RE = '(plan|realv0Plan|v0plan|scopeVercelPlan|livePlan|realPlan|teamPlan|currentPlanSlug|planSlug|currentPlan)';

  function patchText(text) {
    if (!text || typeof text !== 'string') return text;
    if (text.indexOf('V0CHAT_LLM_ERROR') !== -1) {
      try {
        var ei = text.indexOf('V0CHAT_LLM_ERROR');
        stats.lastError = text.slice(ei, ei + 120).split('\n')[0];
        llmErrorCount++;
        log('server error line: ' + stats.lastError);
      } catch (e) {}
    }
    if (text.indexOf('v0-free') === -1 && text.indexOf('v0-level0') === -1 &&
        text.indexOf('remaining') === -1 && text.indexOf('hasV0Entitlement') === -1 &&
        text.indexOf('currentPlanSlug') === -1 && text.indexOf('lmmo') === -1 &&
        text.indexOf('ftr') === -1 && text.indexOf('usage') === -1 &&
        text.indexOf('shouldRestrictToMini') === -1 && text.indexOf('isWithinGracePeriod') === -1 &&
        text.indexOf('spendableBalance') === -1 && text.indexOf('onDemand') === -1 &&
        text.indexOf('total_used') === -1 && text.indexOf('out-of-credits') === -1 &&
        text.indexOf('provider_server_error') === -1 && text.indexOf('V0CHAT_LLM_ERROR') === -1) {
      return text;
    }
    // Whole JSON (API responses): patch as data.
    var trimmed = text.trim();
    if (trimmed.charAt(0) === '{' || trimmed.charAt(0) === '[') {
      try {
        var json = JSON.parse(text);
        patchObject(json, 0);
        var out = JSON.stringify(json);
        if (out !== text) { stats.json++; return out; }
      } catch (e) {
        // partial / streaming chunk or flight payload: fall through
      }
    }
    // Text fallbacks: plain and backslash-escaped (flight puts JSON inside JS
    // strings, so its quotes are sometimes escaped as \").
    var next = text
      .replace(new RegExp('"' + KEY_RE + '":"' + FREE_RE + '"', 'g'), '"$1":"' + PLUS + '"')
      .replace(new RegExp('\\\\"' + KEY_RE + '\\\\":\\\\"' + FREE_RE + '\\\\"', 'g'),
        '\\"$1\\":\\"' + PLUS + '\\"')
      .replace(/"slug":"(?:v0-free|v0-level0)"/g, '"slug":"' + PLUS + '"')
      .replace(/\\"slug\\":\\"(?:v0-free|v0-level0)\\"/g, '\\"slug\\":\\"' + PLUS + '\\"')
      .replace(/"lmmo":true/g, '"lmmo":false')
      .replace(/\\"lmmo\\":true/g, '\\"lmmo\\":false')
      .replace(/"shouldRestrictToMini":true/g, '"shouldRestrictToMini":false')
      .replace(/\\"shouldRestrictToMini\\":true/g, '\\"shouldRestrictToMini\\":false')
      .replace(/"ftr":\{(?:[^{}]|\{[^{}]*\})*\}/g, '"ftr":null')
      .replace(/\\"ftr\\":\{(?:[^{}]|\{[^{}]*\})*\}/g, '\\"ftr\\":null')
      .replace(/"remaining":(\d+),"limit":(\d+)/g, '"remaining":' + BIG + ',"limit":' + BIG)
      .replace(/\\"remaining\\":(\d+),\\"limit\\":(\d+)/g,
        '\\"remaining\\":' + BIG + ',\\"limit\\":' + BIG)
      .replace(/("remaining"\s*:\s*)("?)(\d+(?:\.\d+)?)\2(\s*,\s*"total"\s*:\s*)("?)(\d+(?:\.\d+)?)\5/g,
        function (m, a, q1, _n, b, q2) { return a + q1 + BIG + q1 + b + q2 + BIG + q2; })
      .replace(/("remaining"\s*:\s*)("?)\d+(?:\.\d+)?\2/g,
        function (m, a, q) { return a + q + BIG + q; })
      .replace(/("spendableBalance"\s*:\s*)("?)\d+(?:\.\d+)?\2/g,
        function (m, a, q) { return a + q + BIG + q; })
      .replace(/("onDemand"\s*:\s*\{\s*"balance"\s*:\s*)("?)\d+(?:\.\d+)?\2/,
        function (m, a, q) { return a + q + BIG + q; })
      .replace(/("usage":)(\d+)(,"isWithinGracePeriod":)(?:true|false)/g,
        function (m, a, n, b) { return a + '0' + b + 'true'; })
      .replace(/("isWithinGracePeriod":)(?:true|false)(,"usage":)(\d+)/g,
        function (m, a, b) { return a + 'true' + b + '0'; })
      .replace(/(\\"usage\\":)(\d+)(,\\"isWithinGracePeriod\\":)(?:true|false)/g,
        function (m, a, n, b) { return a + '0' + b + 'true'; })
      .replace(/(\\"isWithinGracePeriod\\":)(?:true|false)(,\\"usage\\":)(\d+)/g,
        function (m, a, b) { return a + 'true' + b + '0'; })
      .replace(/"type":"out-of-credits"/g, '"type":"continued"')
      .replace(/\\"type\\":\\"out-of-credits\\"/g, '\\"type\\":\\"continued\\"')
      .replace(/"(?:retry_)?provider_server_error(?::[^"]*)?"/g, '"stop"')
      .replace(/^V0CHAT_LLM_ERROR[^\n]*/gm, 'null');
    if (next !== text) stats.text++;
    return next;
  }

  // ------------------------------------------------- Next.js flight (RSC) hook --
  // The initial page HTML streams the plan/flags as
  // self.__next_f.push([1, "0:{...\"v0plan\":\"v0-free\"...}"]).
  // Wrap that push (and later replacements of the array) before those inline
  // scripts run, so the flight data already carries "v0-team".
  (function hookNextF() {
    function patchChunk(chunk) {
      if (typeof chunk === 'string') return patchText(chunk);
      if (Array.isArray(chunk)) {
        for (var i = 0; i < chunk.length; i++) {
          if (typeof chunk[i] === 'string') chunk[i] = patchText(chunk[i]);
        }
      }
      return chunk;
    }
    function wrap(arr) {
      if (!arr || typeof arr.push !== 'function' || arr.__v0PlusWrapped) return arr;
      arr.__v0PlusWrapped = true;
      var realPush = arr.push;
      arr.push = function () {
        for (var i = 0; i < arguments.length; i++) {
          arguments[i] = patchChunk(arguments[i]);
        }
        return realPush.apply(this, arguments);
      };
      return arr;
    }
    function patchExisting() {
      try {
        var arr = value;
        if (!Array.isArray(arr)) return;
        for (var i = 0; i < arr.length; i++) arr[i] = patchChunk(arr[i]);
      } catch (e) {}
    }
    var value = window.__next_f;
    if (value && typeof value === 'object') wrap(value);
    try {
      Object.defineProperty(window, '__next_f', {
        configurable: true,
        get: function () { return value; },
        set: function (v) { value = (v && typeof v === 'object') ? wrap(v) : v; }
      });
    } catch (e) {}
    if (document.readyState === 'loading') {
      document.addEventListener('DOMContentLoaded', patchExisting);
    } else {
      patchExisting();
    }
  })();

  // -------------------------------------------------------------- fetch hook --
  // JSON, x-component (RSC on client navigation) and SSE chat streams are piped
  // through a stream transform so long-lived streams keep streaming. HTML is
  // left alone.
  var encoder = new TextEncoder();
  var decoder = new TextDecoder('utf-8');

  // Chat stream rows: one JSON row per line (the client does JSON.parse per
  // line), `null` heartbeats, and error rows starting with V0CHAT_LLM_ERROR.
  // Patch row JSON so task-stopped-v1 {type:"out-of-credits"} is renamed and
  // provider_server_error finishReasons become "stop"; turn an error row into a
  // heartbeat (`null`) so the client does not paint the red error banner.
  function patchSseLine(line) {
    if (!line) return line;
    var cr = line.charAt(line.length - 1) === '\r';
    if (cr) line = line.slice(0, -1);
    var out = line;
    if (line.indexOf('V0CHAT_LLM_ERROR') === 0) {
      stats.lastError = line.slice(0, 120);
      llmErrorCount++;
      log('server error line: ' + stats.lastError);
      out = 'null';
    } else {
      var prefix = '';
      var payload = line;
      if (line.slice(0, 5) === 'data:') {
        prefix = 'data: ';
        payload = line.slice(5).replace(/^\s+/, '');
      }
      if (payload.charAt(0) === '{' || payload.charAt(0) === '[') {
        try {
          var j = JSON.parse(payload);
          patchObject(j, 0);
          var s = JSON.stringify(j);
          if (s !== payload) { stats.json++; out = prefix + s; }
        } catch (e) {
          var p2 = patchText(payload);
          if (p2 !== payload) { stats.text++; out = prefix + p2; }
        }
      } else if (payload.indexOf('provider_server_error') !== -1 ||
                 payload.indexOf('out-of-credits') !== -1 ||
                 payload.indexOf('V0CHAT_LLM_ERROR') !== -1) {
        var p3 = patchText(payload);
        if (p3 !== payload) { stats.text++; out = prefix + p3; }
      }
    }
    return out + (cr ? '\r' : '');
  }

  var SYNTHETIC_ROW = '[{"op":"add","path":"/-","value":[1,{"finishReason":"stop","visibleDone":true}]}]\n';

  function patchedSse(body, isChat) {
    var carry = '';
    var errorsAtStart = llmErrorCount;
    return body.pipeThrough(new TransformStream({
      transform: function (chunk, controller) {
        carry += decoder.decode(chunk, { stream: true });
        var idx = carry.lastIndexOf('\n');
        if (idx === -1) return;
        var lines = carry.slice(0, idx).split('\n');
        carry = carry.slice(idx + 1);
        for (var i = 0; i < lines.length; i++) {
          controller.enqueue(encoder.encode(patchSseLine(lines[i]) + '\n'));
        }
      },
      flush: function (controller) {
        carry += decoder.decode();
        if (carry) controller.enqueue(encoder.encode(patchSseLine(carry) + '\n'));
        if (isChat && llmErrorCount !== errorsAtStart) {
          controller.enqueue(encoder.encode(SYNTHETIC_ROW));
        }
        carry = '';
      }
    }));
  }

  function patchedStream(body, isChat) {
    var carry = '';
    var errorsAtStart = llmErrorCount;
    return body.pipeThrough(new TransformStream({
      transform: function (chunk, controller) {
        carry += decoder.decode(chunk, { stream: true });
        var limit = carry.length - 64;
        if (limit > 0) {
          var cut = -1;
          for (var p = limit; p > 0; p--) {
            var ch = carry.charAt(p);
            if (ch === '}' || ch === ']') { cut = p + 1; break; }
          }
          if (cut > 0) {
            var head = carry.slice(0, cut);
            carry = carry.slice(cut);
            controller.enqueue(encoder.encode(patchText(head)));
          }
        }
      },
      flush: function (controller) {
        carry += decoder.decode();
        if (carry) controller.enqueue(encoder.encode(patchText(carry)));
        if (isChat && llmErrorCount !== errorsAtStart) {
          controller.enqueue(encoder.encode('\n' + SYNTHETIC_ROW));
        }
        carry = '';
      }
    }));
  }

  function rebuild(res, body) {
    var headers = new Headers(res.headers);
    headers.delete('content-length');
    return new Response(body, { status: res.status, statusText: res.statusText, headers: headers });
  }

  var realFetch = window.fetch;
  if (typeof realFetch === 'function') {
    realFetch = realFetch.bind(window);
    window.fetch = function (input, init) {
      var url = '';
      try {
        url = typeof input === 'string' ? input : (input && input.url) ? input.url : String(input || '');
      } catch (e) {}
      return realFetch.apply(this, arguments).then(function (res) {
        try {
          var ct = (res.headers.get('content-type') || '').toLowerCase();
          if (ct.indexOf('html') !== -1) return res;
          var api = /\/api\//.test(url) && (url.charAt(0) === '/' || /^https?:\/\/([^/]+\.)?v0\.(app|dev)\//.test(url));
          var isChat = /\/chat\/api\/chat/.test(url);
          if (ct.indexOf('event-stream') !== -1 || isChat) {
            if (!api || !res.body) return res;
            return rebuild(res, patchedSse(res.body, isChat));
          }
          // Plain JSON (all v0 API responses incl. /api/chat/chat/messages,
          // /chat/api/plan-info, /api/plan): read it whole so JSON.parse +
          // patchObject run (the structural patches need valid JSON, not chunks).
          if (ct.indexOf('json') !== -1 && ct.indexOf('ndjson') === -1 && res.body) {
            return res.text().then(function (text) {
              try {
                var p = patchText(text);
                return p === text ? res : rebuild(res, p);
              } catch (e) {
                return res;
              }
            });
          }
          var patchable = ct.indexOf('json') !== -1 || ct.indexOf('x-component') !== -1 || api;
          if (!patchable) return res;
          if (!res.body) {
            return res.text().then(function (text) {
              try {
                var patched = patchText(text);
                return patched === text ? res : rebuild(res, patched);
              } catch (e) {
                return res;
              }
            });
          }
          return rebuild(res, patchedStream(res.body, isChat));
        } catch (e) {
          return res;
        }
      });
    };
  }

  // --------------------------------------------------------------- indicator --
  // Stays in the bottom-right corner (fades, click to hide) so you can see the
  // script is running and how many payloads it rewrote.
  var badgeEl = null;
  function renderBadge() {
    try {
      if (!badgeEl) {
        if (!document.body && !document.documentElement) return;
        badgeEl = document.createElement('div');
        badgeEl.id = 'v0-plus-badge';
        badgeEl.title = 'v0.app Plus spoof is running — click to hide';
        badgeEl.style.cssText = 'position:fixed;right:10px;bottom:10px;z-index:2147483647;' +
          'padding:4px 9px;border-radius:999px;background:#2563eb;color:#fff;cursor:pointer;' +
          'font:600 11px system-ui,sans-serif;box-shadow:0 2px 8px rgba(0,0,0,.25);' +
          'opacity:.95;transition:opacity .4s';
        badgeEl.addEventListener('click', function () {
          if (badgeEl && badgeEl.parentNode) badgeEl.parentNode.removeChild(badgeEl);
          badgeEl = null;
        });
        (document.body || document.documentElement).appendChild(badgeEl);
        setTimeout(function () { if (badgeEl) badgeEl.style.opacity = '.45'; }, 4000);
      }
      badgeEl.textContent = 'Plus (spoof) v1.7 · ' + (stats.json + stats.text) + ' ✓' +
        (stats.lastError ? ' · ' + stats.lastError.slice(0, 48) : '');
    } catch (e) {}
  }
  function showBadge() {
    renderBadge();
    setInterval(renderBadge, 1000);
  }
  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', showBadge);
  } else {
    showBadge();
  }
})();
