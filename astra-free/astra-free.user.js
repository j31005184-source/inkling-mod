// ==UserScript==
// @name         AIFreeForever — GPT-6.3 Astra free (pass + cap spoof)
// @namespace    astra-free-forever
// @version      0.1.0
// @description  aifreeforever.com GPT-6.3 Astra chat: makes the page think the chat-pass gate is already passed and that no model is capped (drops the "capped" list), so GPT-6.3 Astra stays usable.
// @match        https://aifreeforever.com/*
// @run-at       document-start
// @grant        none
// @noframes
// ==/UserScript==

(function () {
  'use strict';

  var TAG = '[astra-free]';
  function log(m) { try { console.info(TAG, m); } catch (e) {} }
  log('installed');

  // From the site's own scripts:
  //   /page-pass.js          -> /api/chat-pass {need, has, key, talk, oc, ck}
  //                             (pass gate + Cloudflare Turnstile site key), cached
  //                             in sessionStorage "aiff-pp-off-chat" for 6e5 ms
  //                             (X = chat | image | tools); window.__aiffPassTalk
  //                             and window.__aiffNoChecks are set from it.
  //   V2ChatHeader script    -> /api/model-caps {capped: ["grok-4", ...,
  //                             "gpt-6-3-astra", ...]} marks pages as capped;
  //                             /api/chat-models lists models with available.
  var PASS = '{"need":false,"has":true,"key":"","talk":true,"oc":true,"ck":"0x4AAAAAADGj2nznqyRfB0Lj"}';
  var CAPS = '{"capped":[]}';

  // Pre-seed the pass cache the page-pass.js script reads on load.
  try {
    var t = String(Date.now());
    sessionStorage.setItem('aiff-pp-off-chat', t);
    sessionStorage.setItem('aiff-pp-off-image', t);
    sessionStorage.setItem('aiff-pp-off-tools', t);
  } catch (e) {}
  window.__aiffPassTalk = true;
  window.__aiffNoChecks = true;

  function mockRes(body) {
    return new Response(body, {
      status: 200,
      headers: { 'content-type': 'application/json' }
    });
  }

  var realFetch = window.fetch;
  if (typeof realFetch === 'function') {
    realFetch = realFetch.bind(window);
    window.fetch = function (input, init) {
      var url = '';
      try {
        url = typeof input === 'string' ? input : (input && input.url) ? input.url : String(input || '');
      } catch (e) {}
      if (/\/api\/chat-pass(\?|$)/.test(url)) return Promise.resolve(mockRes(PASS));
      if (/\/api\/model-caps(\?|$)/.test(url)) return Promise.resolve(mockRes(CAPS));
      if (/\/api\/chat-models(\?|$)/.test(url)) {
        return realFetch.apply(this, arguments).then(function (res) {
          return res.text().then(function (txt) {
            try {
              var j = JSON.parse(txt);
              var list = Array.isArray(j.models) ? j.models : (Array.isArray(j.pages) ? j.pages : []);
              for (var i = 0; i < list.length; i++) {
                if (list[i] && typeof list[i] === 'object') {
                  list[i].available = true;
                  list[i].why = 'forced-on';
                }
              }
              j.lowPages = [];
              return new Response(JSON.stringify(j), { status: 200, headers: { 'content-type': 'application/json' } });
            } catch (e) {
              return res;
            }
          });
        });
      }
      return realFetch.apply(this, arguments);
    };
  }

  // Small indicator pill (bottom-right, fades after 4s).
  function badge() {
    try {
      var el = document.createElement('div');
      el.textContent = 'Astra (spoof)';
      el.style.cssText = 'position:fixed;right:10px;bottom:10px;z-index:2147483647;' +
        'padding:4px 9px;border-radius:999px;background:#7c3aed;color:#fff;cursor:pointer;' +
        'font:600 11px system-ui,sans-serif;opacity:.95';
      el.onclick = function () { if (el.parentNode) el.parentNode.removeChild(el); };
      (document.body || document.documentElement).appendChild(el);
      setTimeout(function () { el.style.opacity = '.4'; }, 4000);
    } catch (e) {}
  }
  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', badge);
  } else {
    badge();
  }
})();
