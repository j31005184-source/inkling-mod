// ==UserScript==
// @name         v0.app — Plus forever (plan spoof)
// @namespace    v0-plus-forever
// @version      1.0.0
// @description  Makes v0.app treat this browser as the paid Plus plan (v0-team): rewrites the plan fields in API JSON, the Next.js flight (RSC) payloads, and the /chat/api/rate-limit response.
// @match        https://v0.app/*
// @match        https://v0.dev/*
// @run-at       document-start
// @grant        none
// @noframes
// ==/UserScript==

(function () {
  'use strict';

  // v0's plan map (chunk "PlanInfo"): "v0-free" / "v0-level0" = Free,
  // "v0-level3" = Premium, "v0-team" = Plus (credits 30, price 30),
  // "v0-business" / "v0-enterprise" above that.
  var PLUS = 'v0-team';
  var FREE_PLANS = ['v0-free', 'v0-level0', 'free', 'anon', ''];
  var PLAN_KEYS = ['plan', 'realv0Plan', 'v0plan', 'scopeVercelPlan', 'livePlan', 'realPlan', 'teamPlan'];
  var BIG = 999999;
  var TAG = '[v0-plus]';

  function log(msg) {
    try { console.info(TAG, msg); } catch (e) {}
  }
  log('installed — spoofing v0 Plus (' + PLUS + ')');

  // ------------------------------------------------------------ JSON patcher --
  function patchObject(obj, depth) {
    if (!obj || typeof obj !== 'object' || depth > 12) return;
    if (Array.isArray(obj)) {
      for (var i = 0; i < obj.length; i++) patchObject(obj[i], depth + 1);
      return;
    }
    var keys = Object.keys(obj);
    var num = function (k) { return typeof obj[k] === 'number'; };

    for (var j = 0; j < keys.length; j++) {
      var key = keys[j];
      var val = obj[key];
      if (PLAN_KEYS.indexOf(key) !== -1 && typeof val === 'string' && FREE_PLANS.indexOf(val) !== -1) {
        obj[key] = PLUS;
      } else if (key === 'slug' && typeof val === 'string' && FREE_PLANS.indexOf(val) !== -1) {
        obj[key] = PLUS;
      } else if (key === 'hasV0Entitlement' && val === false) {
        obj[key] = true;
      }
      if (val && typeof val === 'object') patchObject(val, depth + 1);
    }

    // Daily message rate limit / usage counters (small objects only).
    if (keys.length <= 8) {
      if (num('remaining') && num('limit')) {
        obj.remaining = BIG;
        obj.limit = BIG;
      }
      if (num('usage') && (num('limit') || num('remaining'))) {
        obj.usage = 0;
        if (num('limit')) obj.limit = BIG;
        if (num('remaining')) obj.remaining = BIG;
        if (typeof obj.isWithinGracePeriod === 'boolean') obj.isWithinGracePeriod = true;
      }
    }
  }

  function patchText(text) {
    if (!text || typeof text !== 'string') return text;
    if (text.indexOf('v0-free') === -1 && text.indexOf('v0-level0') === -1 &&
        text.indexOf('remaining') === -1 && text.indexOf('hasV0Entitlement') === -1) {
      return text;
    }
    // Whole JSON (API responses): patch as data.
    var trimmed = text.trim();
    if (trimmed.charAt(0) === '{' || trimmed.charAt(0) === '[') {
      try {
        var json = JSON.parse(text);
        patchObject(json, 0);
        var out = JSON.stringify(json);
        if (out !== text) return out;
      } catch (e) {
        // partial / streaming chunk or flight payload: fall through
      }
    }
    // Text fallbacks: plain and backslash-escaped (Next.js flight puts JSON
    // inside JS strings, so its quotes are escaped as \").
    return text
      .replace(/"(plan|realv0Plan|v0plan|scopeVercelPlan|livePlan|realPlan)":"(?:v0-free|v0-level0|free|anon)"/g,
        '"$1":"' + PLUS + '"')
      .replace(/\\"(plan|realv0Plan|v0plan|scopeVercelPlan|livePlan|realPlan)\\":\\"(?:v0-free|v0-level0|free|anon)\\"/g,
        '\\"$1\\":\\"' + PLUS + '\\"')
      .replace(/"slug":"(?:v0-free|v0-level0)"/g, '"slug":"' + PLUS + '"')
      .replace(/\\"slug\\":\\"(?:v0-free|v0-level0)\\"/g, '\\"slug\\":\\"' + PLUS + '\\"')
      .replace(/"remaining":(\d+),"limit":(\d+)/g, '"remaining":' + BIG + ',"limit":' + BIG)
      .replace(/\\"remaining\\":(\d+),\\"limit\\":(\d+)/g,
        '\\"remaining\\":' + BIG + ',\\"limit\\":' + BIG);
  }

  // ------------------------------------------------- Next.js flight (RSC) hook --
  // The initial page HTML streams the plan as self.__next_f.push([1, "0:{...}"]).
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
    var value = window.__next_f;
    if (value && typeof value === 'object') wrap(value);
    try {
      Object.defineProperty(window, '__next_f', {
        configurable: true,
        get: function () { return value; },
        set: function (v) { value = (v && typeof v === 'object') ? wrap(v) : v; }
      });
    } catch (e) {}
    function patchExisting() {
      try {
        var arr = window.__next_f;
        if (!Array.isArray(arr)) return;
        for (var i = 0; i < arr.length; i++) arr[i] = patchChunk(arr[i]);
      } catch (e) {}
    }
    if (document.readyState === 'loading') {
      document.addEventListener('DOMContentLoaded', patchExisting);
    } else {
      patchExisting();
    }
  })();

  // -------------------------------------------------------------- fetch hook --
  // API and x-component (RSC on client navigation) responses are piped through
  // a stream transform so long-lived streams keep streaming; SSE chat streams
  // and HTML are left alone.
  var encoder = new TextEncoder();
  var decoder = new TextDecoder('utf-8');

  function patchedStream(body) {
    var carry = '';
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
        controller.enqueue(encoder.encode(patchText(carry)));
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
          var api = /v0\.(app|dev)\/(chat\/)?api\//.test(url);
          var patchable = ct.indexOf('json') !== -1 || ct.indexOf('x-component') !== -1 || api;
          if (!patchable) return res;
          if (!res.body) {
            return res.text().then(function (text) {
              var patched = patchText(text);
              return patched === text ? res : rebuild(res, patched);
            });
          }
          return rebuild(res, patchedStream(res.body));
        } catch (e) {
          return res;
        }
      });
    };
  }

  // --------------------------------------------------------------- indicator --
  function showBadge() {
    try {
      if (document.getElementById('v0-plus-badge')) return;
      var el = document.createElement('div');
      el.id = 'v0-plus-badge';
      el.textContent = 'Plus (spoof)';
      el.style.cssText = 'position:fixed;right:10px;bottom:10px;z-index:2147483647;' +
        'padding:4px 8px;border-radius:999px;background:#2563eb;color:#fff;' +
        'font:600 11px system-ui,sans-serif;pointer-events:none;opacity:.95;' +
        'transition:opacity .5s';
      (document.body || document.documentElement).appendChild(el);
      setTimeout(function () {
        el.style.opacity = '0';
        setTimeout(function () { if (el.parentNode) el.parentNode.removeChild(el); }, 600);
      }, 5000);
    } catch (e) {}
  }
  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', showBadge);
  } else {
    showBadge();
  }
})();
