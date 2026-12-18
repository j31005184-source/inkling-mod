#!/usr/bin/env python3
"""Inkling mod v2: all models free + real GPT / Claude API routing.

Built from original/Inkling-original.apk assets/www/index.html (301,203 chars).

What it changes:
  1. the three plan patches from patch_index.py (every model unlocked for free);
  2. inside llm(): try __realLLM(messages, effort, onThink) first — when the
     selected model (localStorage "inkling-model") starts with "gpt-" the
     request goes to https://api.openai.com/v1/chat/completions, when it starts
     with "claude-" it goes to https://api.anthropic.com/v1/messages with the
     key the user saved in the Keys dialog; otherwise (no key, or any other
     model) it falls through to the original Groq / backup chain;
  3. appends the __realLLM script and a small Keys dialog (localStorage:
     inkling-key-openai, inkling-key-anthropic).

The model ids are sent unchanged (gpt-6.3-astra, claude-fable-5.2, ...); the
provider's error text is shown next to the Keys button if a call is rejected.
"""
import hashlib
import os
import sys
import zipfile

SRC = "original/Inkling-original.apk"
OUT = "dist/Inkling-modded-real-unaligned.apk"
ASSET = "assets/www/index.html"

FREE_PATCHES = [
    (
        "const SUB={plan:'free',pending:null};",
        "const SUB={plan:'ultra',pending:null};",
    ),
    (
        "if(pc&&normKey(r.key)===actKey(pc.code))SUB.plan=pc.plan",
        "if(pc&&normKey(r.key)===actKey(pc.code))SUB.plan='ultra'",
    ),
    (
        "const planOK=id=>RANK[planOf(id)]<=RANK[SUB.plan];",
        "const planOK=id=>true;",
    ),
]

LLM_OLD = "async function llm(messages,effort,onThink){\n  const signal=ctl.signal;"
LLM_NEW = (
    "async function llm(messages,effort,onThink){\n"
    "  const signal=ctl.signal;\n"
    "  window.__realSig=signal;\n"
    "  try{if(typeof __realLLM==='function')"
    "{const rr=await __realLLM(messages,effort,onThink);if(rr!=null)return rr}}"
    "catch(e){console.warn('[real]',e)}"
)

REAL_JS = r"""
(function () {
  'use strict';
  var K_OPENAI = 'inkling-key-openai';
  var K_ANTHROPIC = 'inkling-key-anthropic';
  var lastNote = '';
  var statEl = null;

  function store(k) {
    try { return String(localStorage.getItem(k) || '').trim(); } catch (e) { return ''; }
  }
  function put(k, v) {
    try { if (v) localStorage.setItem(k, v); else localStorage.removeItem(k); } catch (e) {}
  }
  function curModel() {
    try { return String(localStorage.getItem('inkling-model') || ''); } catch (e) { return ''; }
  }
  function provOf(id) {
    if (/^gpt-/.test(id)) return 'openai';
    if (/^claude-/.test(id)) return 'anthropic';
    return '';
  }
  function note(msg) {
    lastNote = msg || '';
    if (statEl) statEl.textContent = lastNote;
  }

  function openAIMsgs(msgs) {
    var out = [];
    for (var i = 0; i < msgs.length; i++) {
      var m = msgs[i];
      var role = m && m.role;
      if (role !== 'system' && role !== 'user' && role !== 'assistant') continue;
      out.push({ role: role, content: String(m.content == null ? '' : m.content) });
    }
    return out;
  }
  function anthropicMsgs(msgs) {
    var system = [], out = [];
    for (var i = 0; i < msgs.length; i++) {
      var m = msgs[i];
      var c = String(m.content == null ? '' : m.content);
      if (m.role === 'system') { if (c) system.push(c); }
      else if (m.role === 'user' || m.role === 'assistant') out.push({ role: m.role, content: c });
    }
    return { system: system.join('\n\n'), messages: out };
  }

  async function readSSE(res, onJSON) {
    var reader = res.body.getReader();
    var dec = new TextDecoder();
    var buf = '';
    for (;;) {
      var step = await reader.read();
      if (step.done) break;
      buf += dec.decode(step.value, { stream: true });
      var lines = buf.split('\n');
      buf = lines.pop();
      for (var i = 0; i < lines.length; i++) {
        var line = lines[i].trim();
        if (line.indexOf('data:') !== 0) continue;
        var payload = line.slice(5).trim();
        if (!payload || payload === '[DONE]') continue;
        var jj = null;
        try { jj = JSON.parse(payload); } catch (e) {}
        if (jj) onJSON(jj);
      }
    }
  }

  function keysOf(k) {
    return store(k).split(/[\s,]+/).filter(function (s) { return !!s; });
  }
  function oaErr(res, raw) {
    var ej = null;
    try { ej = (JSON.parse(raw) || {}).error || null; } catch (e) {}
    var msg = ej && ej.message ? ej.message : (raw ? raw.slice(0, 200) : '');
    var err = new Error('OpenAI HTTP ' + res.status + (msg ? ': ' + msg : ''));
    err.status = res.status;
    err.code = ej && ej.code ? String(ej.code) : '';
    err.type = ej && ej.type ? String(ej.type) : '';
    err.retryAfter = res.headers.get('retry-after') || '';
    return err;
  }
  function isQuota(e) {
    return !!(e && (e.code === 'credit_balance_exhausted' ||
      e.code === 'insufficient_quota' || e.type === 'insufficient_quota'));
  }

  async function callOpenAI(key, model, msgs, signal) {
    var body = JSON.stringify({ model: model, messages: openAIMsgs(msgs), stream: true });
    var headers = { 'Content-Type': 'application/json', 'Authorization': 'Bearer ' + key };
    var res = await fetch('https://api.openai.com/v1/chat/completions', {
      method: 'POST', headers: headers, body: body, signal: signal
    });
    if (res.status === 429) {
      var r0 = '';
      try { r0 = await res.text(); } catch (e) {}
      var e0 = oaErr(res, r0);
      if (!isQuota(e0)) {
        // a rate limit, not the balance: wait once and retry the same request
        var secs = parseInt(e0.retryAfter || '2', 10);
        if (!(secs > 0)) secs = 2;
        if (secs > 5) secs = 5;
        await new Promise(function (ok) { setTimeout(ok, secs * 1000); });
        res = await fetch('https://api.openai.com/v1/chat/completions', {
          method: 'POST', headers: headers, body: body, signal: signal
        });
        if (!res.ok) {
          var r1 = '';
          try { r1 = await res.text(); } catch (e) {}
          throw oaErr(res, r1);
        }
      } else {
        throw e0;
      }
    } else if (!res.ok) {
      var r2 = '';
      try { r2 = await res.text(); } catch (e) {}
      throw oaErr(res, r2);
    }
    var text = '';
    await readSSE(res, function (j) {
      if (j && j.error) throw new Error('OpenAI stream: ' + (j.error.message || 'error'));
      var ch = j && j.choices && j.choices[0];
      var d = ch && (ch.delta || ch.message);
      if (d && typeof d.content === 'string') text += d.content;
    });
    if (!text.trim()) throw new Error('OpenAI: empty reply');
    return text;
  }

  async function callAnthropic(key, model, msgs, signal) {
    var parts = anthropicMsgs(msgs);
    var body = { model: model, max_tokens: 8192, stream: true, messages: parts.messages };
    if (parts.system) body.system = parts.system;
    var res = await fetch('https://api.anthropic.com/v1/messages', {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        'x-api-key': key,
        'anthropic-version': '2023-06-01',
        'anthropic-dangerous-direct-browser-access': 'true'
      },
      body: JSON.stringify(body),
      signal: signal
    });
    if (!res.ok) {
      var b2 = '';
      try { b2 = (await res.text()).slice(0, 400); } catch (e) {}
      throw new Error('Anthropic HTTP ' + res.status + (b2 ? ': ' + b2 : ''));
    }
    var text = '';
    await readSSE(res, function (j) {
      if (!j) return;
      if (j.type === 'content_block_delta' && j.delta && j.delta.type === 'text_delta') {
        text += j.delta.text || '';
      } else if (j.type === 'content_block_start' && j.content_block && j.content_block.type === 'text') {
        text += j.content_block.text || '';
      } else if (j.type === 'error' && j.error) {
        throw new Error('Anthropic: ' + (j.error.message || 'error'));
      }
    });
    if (!text.trim()) throw new Error('Anthropic: empty reply');
    return text;
  }

  window.__realLLM = async function (messages, effort, onThink) {
    var id = curModel();
    var prov = provOf(id);
    if (!prov) return null;
    var isO = prov === 'openai';
    var name = isO ? 'OpenAI' : 'Anthropic';
    var keys = keysOf(isO ? K_OPENAI : K_ANTHROPIC);
    if (!keys.length) {
      note(name + ' key needed for ' + id + ' — in Keys');
      return null;
    }
    var signal = window.__realSig;
    var lastErr = null;
    var tried = 0;
    for (var i = 0; i < keys.length; i++) {
      note('Calling ' + name + ' · ' + id + (keys.length > 1 ? ' (key ' + (i + 1) + '/' + keys.length + ')' : '') + '…');
      try {
        var text = isO
          ? await callOpenAI(keys[i], id, messages, signal)
          : await callAnthropic(keys[i], id, messages, signal);
        note('Real ' + name + ' · ' + id);
        return text;
      } catch (e) {
        if (e && e.name === 'AbortError') throw e;
        lastErr = e;
        tried++;
        var st = e && e.status ? e.status : 0;
        if (!isO) break;
        if (st === 429 || st === 401 || st === 403) continue; // out of credits or bad key: try the next one
        break;
      }
    }
    if (isQuota(lastErr)) {
      note('OpenAI: no credits (' + (tried > 1 ? 'all ' + tried + ' keys' : 'this key') + ') — fallback reply');
    } else {
      note('Real ' + name + ' failed: ' + (lastErr && lastErr.message ? lastErr.message : lastErr));
    }
    return null;
  };

  function initUI() {
    var box = document.createElement('div');
    box.style.cssText = 'position:fixed;left:10px;bottom:10px;z-index:9999;max-width:calc(100vw - 20px);font:500 12px system-ui,sans-serif;color:#eee;display:flex;align-items:center;gap:8px';
    var btn = document.createElement('button');
    btn.type = 'button';
    btn.textContent = 'Keys';
    btn.style.cssText = 'padding:6px 10px;border-radius:999px;border:1px solid rgba(127,127,127,.5);background:rgba(20,20,20,.75);color:inherit;font:inherit';
    var stat = document.createElement('span');
    stat.style.cssText = 'opacity:.85;text-shadow:0 1px 2px rgba(0,0,0,.8)';
    statEl = stat;
    box.appendChild(btn);
    box.appendChild(stat);
    document.body.appendChild(box);

    var dlg = document.createElement('div');
    dlg.style.cssText = 'display:none;position:fixed;inset:0;z-index:10000;background:rgba(0,0,0,.55);align-items:center;justify-content:center';
    dlg.innerHTML =
      '<div style="width:min(92vw,420px);background:#1c1c1e;color:#eee;border-radius:16px;padding:16px;font:14px system-ui,sans-serif">' +
      '<div style="font-weight:700;font-size:16px;margin-bottom:6px">Real model keys</div>' +
      '<p style="margin:0 0 10px;opacity:.8;font-size:12px;line-height:1.4">GPT models call api.openai.com; Claude models call api.anthropic.com. Keys stay in localStorage on this device. OpenAI takes several keys, one per line or comma-separated; a key that is out of credits or rejected is skipped and the next one is tried.</p>' +
      '<div id="rk-cred" style="margin:0 0 10px;font-size:12px">OpenAI credits: <b>∞ (unlimited)</b> <span style="opacity:.65">999,999,999,999 — spoofed display; OpenAI still enforces your real balance</span></div>' +
      '<label style="display:block;font-size:12px;opacity:.8">OpenAI API keys<textarea id="rk-openai" rows="2" autocomplete="off" spellcheck="false" style="display:block;width:100%;box-sizing:border-box;margin-top:4px;padding:8px;border-radius:8px;border:1px solid #444;background:#111;color:#eee;resize:vertical"></textarea></label>' +
      '<label style="display:block;font-size:12px;opacity:.8;margin-top:10px">Anthropic API key<input id="rk-anthropic" type="password" autocomplete="off" style="display:block;width:100%;box-sizing:border-box;margin-top:4px;padding:8px;border-radius:8px;border:1px solid #444;background:#111;color:#eee"></label>' +
      '<div style="display:flex;gap:8px;justify-content:flex-end;margin-top:14px">' +
      '<button type="button" id="rk-close" style="padding:8px 12px;border-radius:10px;border:1px solid #444;background:#2a2a2c;color:#eee">Close</button>' +
      '<button type="button" id="rk-save" style="padding:8px 12px;border-radius:10px;border:0;background:#e8e8ea;color:#111;font-weight:600">Save</button>' +
      '</div><div id="rk-stat" style="margin-top:10px;font-size:12px;opacity:.75"></div></div>';
    document.body.appendChild(dlg);
    var oi = dlg.querySelector('#rk-openai');
    var an = dlg.querySelector('#rk-anthropic');
    var st = dlg.querySelector('#rk-stat');

    btn.onclick = function () {
      oi.value = store(K_OPENAI);
      an.value = store(K_ANTHROPIC);
      st.textContent = '';
      dlg.style.display = 'flex';
      try { oi.focus(); } catch (e) {}
    };
    dlg.querySelector('#rk-close').onclick = function () { dlg.style.display = 'none'; };
    dlg.onclick = function (e) { if (e.target === dlg) dlg.style.display = 'none'; };
    document.addEventListener('keydown', function (e) {
      if (e.key === 'Escape' && dlg.style.display === 'flex') dlg.style.display = 'none';
    });
    dlg.querySelector('#rk-save').onclick = function () {
      put(K_OPENAI, oi.value.trim());
      put(K_ANTHROPIC, an.value.trim());
      st.textContent = 'Saved.';
      note(lastNote);
      setTimeout(function () { dlg.style.display = 'none'; }, 500);
    };
    note(lastNote);
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', initUI);
  } else {
    initUI();
  }
})();
"""


def patched_index(raw: bytes) -> bytes:
    text = raw.decode("utf-8")
    for old, new in FREE_PATCHES:
        n = text.count(old)
        if n != 1:
            sys.exit(f"expected exactly 1 occurrence of {old!r}, found {n}")
        text = text.replace(old, new)
    if text.count(LLM_OLD) != 1:
        sys.exit(f"expected exactly 1 llm() header, found {text.count(LLM_OLD)}")
    text = text.replace(LLM_OLD, LLM_NEW, 1)
    if text.count("</body>") != 1:
        sys.exit(f"expected exactly 1 </body>, found {text.count('</body>')}")
    text = text.replace("</body>", "<script>\n" + REAL_JS + "\n</script>\n</body>", 1)
    for needle in ("window.__realLLM", "api.openai.com", "api.anthropic.com",
                   "const planOK=id=>true;", "const SUB={plan:'ultra',pending:null};"):
        if needle not in text:
            sys.exit(f"self-check failed: {needle!r} missing after patching")
    return text.encode("utf-8")


def is_v1_signature(info: zipfile.ZipInfo) -> bool:
    if not info.filename.startswith("META-INF/"):
        return False
    rest = info.filename[len("META-INF/"):]
    if "/" in rest:
        return False
    return rest == "MANIFEST.MF" or rest.endswith((".SF", ".RSA", ".DSA", ".EC"))


def main() -> None:
    if not os.path.exists(SRC):
        sys.exit(f"missing {SRC}")
    with zipfile.ZipFile(SRC) as src:
        infos = src.infolist()
        names = [i.filename for i in infos]
        if names.count(ASSET) != 1:
            sys.exit(f"{ASSET} appears {names.count(ASSET)} times")

        os.makedirs("dist", exist_ok=True)
        patched = dropped = 0
        total_out = 0
        with zipfile.ZipFile(OUT, "w") as out:
            for info in infos:
                if is_v1_signature(info):
                    dropped += 1
                    continue
                data = src.read(info)
                if info.filename == ASSET:
                    data = patched_index(data)
                    patched += 1
                zi = zipfile.ZipInfo(info.filename, date_time=info.date_time)
                zi.compress_type = info.compress_type
                zi.external_attr = info.external_attr
                zi.internal_attr = info.internal_attr
                zi.create_system = info.create_system
                out.writestr(zi, data)
                total_out += len(data)

    print(f"{SRC}: {len(infos)} entries")
    print(f"{OUT}: patched {patched}, v1 sigs dropped {dropped}, {total_out} bytes")
    print("sha256:", hashlib.sha256(open(OUT, "rb").read()).hexdigest())


if __name__ == "__main__":
    main()
