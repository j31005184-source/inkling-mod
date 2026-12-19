#!/usr/bin/env python3
"""Gilla "server" mod — a local HTTPS proxy (mitmproxy addon) for the Gilla app.

It sits between the Gilla app and its backend (PlayFab / Photon) and rewrites the
JSON responses so the client sees:
  * max level:  PlayFab statistics / user data keys like Level, XP, Experience
  * stash dupe: list values stored in user data keys like Stash / Inventory /
                Backpack (each entry is copied `dupe_copies` extra times)
  * unlocks:    boolean flags in user data keys like Unlocked / Monsters / Skins /
                Menus / Shop / Owned / Cosmetics are set to true

Everything it sees is logged to gilla_proxy.log so the real PlayFab keys can be
checked and the rules tuned.

Run (rooted device, or a PC on the same Wi-Fi):
    mitmproxy -p 8080 -s gilla_proxy.py            (interactive)
    mitmdump  -p 8080 -s gilla_proxy.py            (headless)

Then make the device trust the mitmproxy CA (see install_proxy.sh for the root
steps) and point it at the proxy.
"""
import json
import os
import re
import time

from mitmproxy import http

HERE = os.path.dirname(os.path.abspath(__file__))
LOG_PATH = os.path.join(HERE, "gilla_proxy.log")
RULES_PATH = os.path.join(HERE, "gilla_rules.json")

DEFAULTS = {
    "enabled": True,
    "max_level": 100,
    "max_xp": 100000000,
    "dupe_copies": 1,
    "unlock_all": True,
    "hosts": ["playfabapi.com", "playfab.com", "photon", "playgilla", "gilla"],
}

LEVEL_RE = re.compile(r"(?i)^(player[_-]?)?level$|^level[_-]?id$|^account[_-]?level$|^accountlevel$")
XP_RE = re.compile(r"(?i)^(total[_-]?)?(xp|exp|experience|experiencepoints)$")
STASH_RE = re.compile(r"(?i)(stash|inventory|backpack|storage|items)")
UNLOCK_RE = re.compile(r"(?i)(unlock|monster|skin|menu|shop|owned|cosmetic|purchase|entitlement)")


def log(msg):
    line = f"{time.strftime('%H:%M:%S')} {msg}"
    print(line)
    try:
        with open(LOG_PATH, "a", encoding="utf-8") as f:
            f.write(line + "\n")
    except OSError:
        pass


def load_rules():
    rules = dict(DEFAULTS)
    try:
        with open(RULES_PATH, "r", encoding="utf-8") as f:
            rules.update(json.load(f))
    except (OSError, ValueError):
        pass
    return rules


def is_level_key(key):
    return isinstance(key, str) and (LEVEL_RE.match(key) or XP_RE.match(key))


def target_for(key, rules):
    if isinstance(key, str) and XP_RE.match(key):
        return rules["max_xp"]
    return rules["max_level"]


def dupe_list(items, copies):
    if not isinstance(items, list) or not items:
        return None
    extra = []
    for _ in range(copies):
        extra.extend(items)
    return items + extra


def rewrite(node, rules, parent_key=None):
    """Recursively rewrite level / stash / unlock values. Returns True if changed."""
    changed = False
    if isinstance(node, dict):
        # PlayFab statistics: {"StatisticName": "Level", "Value": 12}
        if "StatisticName" in node and "Value" in node and is_level_key(node.get("StatisticName")):
            target = target_for(node["StatisticName"], rules)
            if isinstance(node["Value"], (int, float)) and node["Value"] < target:
                node["Value"] = target
                changed = True
            elif isinstance(node["Value"], str) and node["Value"].isdigit() and int(node["Value"]) < target:
                node["Value"] = str(target)
                changed = True
            return changed
        # PlayFab user data: {"Level": {"Value": "12"}}
        for key, value in list(node.items()):
            if isinstance(value, dict) and set(value.keys()) & {"Value", "value"}:
                vkey = "Value" if "Value" in value else "value"
                raw = value.get(vkey)
                if is_level_key(key) and isinstance(raw, str) and raw.strip().lstrip("-").isdigit():
                    target = target_for(key, rules)
                    if int(raw) < target:
                        value[vkey] = str(target)
                        changed = True
                if rules.get("unlock_all") and UNLOCK_RE.search(key) and isinstance(raw, str):
                    try:
                        parsed = json.loads(raw)
                    except ValueError:
                        parsed = None
                    if parsed is not None:
                        if rewrite_stash_or_flags(parsed, key, rules):
                            value[vkey] = json.dumps(parsed)
                            changed = True
                if isinstance(raw, str) and STASH_RE.search(key) and rules.get("dupe_copies", 0) > 0:
                    try:
                        parsed = json.loads(raw)
                    except ValueError:
                        parsed = None
                    if isinstance(parsed, list):
                        doubled = dupe_list(parsed, rules["dupe_copies"])
                        if doubled is not None:
                            value[vkey] = json.dumps(doubled)
                            changed = True
            if rewrite(value, rules, key):
                changed = True
    elif isinstance(node, list):
        for item in node:
            if rewrite(item, rules, parent_key):
                changed = True
    return changed


def rewrite_stash_or_flags(obj, key, rules):
    """Patch a decoded user-data JSON value: booleans -> true, stash lists -> duped."""
    changed = False
    if isinstance(obj, dict):
        for k, v in list(obj.items()):
            if isinstance(v, bool) and v is False and UNLOCK_RE.search(str(k)):
                obj[k] = True
                changed = True
            if isinstance(v, list) and STASH_RE.search(str(k)) and rules.get("dupe_copies", 0) > 0:
                doubled = dupe_list(v, rules["dupe_copies"])
                if doubled is not None:
                    obj[k] = doubled
                    changed = True
            if isinstance(v, (dict, list)) and rewrite_stash_or_flags(v, str(k), rules):
                changed = True
    elif isinstance(obj, list):
        for item in obj:
            if isinstance(item, (dict, list)) and rewrite_stash_or_flags(item, key, rules):
                changed = True
    return changed


class GillaServer:
    rules = DEFAULTS

    def running(self):
        self.rules = load_rules()
        log(f"Gilla server mod ready: max_level={self.rules['max_level']} "
            f"max_xp={self.rules['max_xp']} dupe_copies={self.rules['dupe_copies']} "
            f"unlock_all={self.rules['unlock_all']}")

    def _interesting(self, flow):
        host = flow.request.pretty_host.lower()
        return any(h in host for h in self.rules["hosts"])

    def request(self, flow: http.HTTPFlow):
        if not self._interesting(flow):
            return
        body = flow.request.get_text(strict=False) or ""
        log(f"REQ  {flow.request.method} {flow.request.pretty_url[:160]} body={body[:400]!r}")

    def response(self, flow: http.HTTPFlow):
        if not self._interesting(flow):
            return
        if not self.rules.get("enabled", True):
            return
        ctype = (flow.response.headers.get("content-type") or "").lower()
        text = flow.response.get_text(strict=False) or ""
        log(f"RESP {flow.response.status_code} {flow.request.pretty_url[:160]} body={text[:400]!r}")
        if "json" not in ctype and not text.lstrip().startswith(("{", "[")):
            return
        try:
            data = json.loads(text)
        except ValueError:
            return
        host = flow.request.pretty_host.lower()
        if rewrite(data, self.rules):
            flow.response.set_text(json.dumps(data))
            log(f"PATCHED {flow.request.pretty_url[:160]}")


addons = [GillaServer()]
