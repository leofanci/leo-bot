"""config.py: engine settings, in gitignored team/engines.json (owner-only, 0600).

{"providers": [{id, name, format, base_url, key, models: {fast, strong}}],
 "default": "claude-code" | "api:<id>" | ...,      the owner's turns
 "people": "api:<id>" | "",                        invited people, and shared threads an engine cannot serve
 "workspaces": {slug: engine id}, "bots": {"slug/bot" | "*/bot": engine id},
 "acp_agents": [{id, name, command, args}],
 "terminal": "shell" | "claude" | "codex",
 "access": {"slug/bot" | "*/bot": "ask" | "edits" | "approve" | "full"},   a bot's permission level (ACCESS)
 "models": {"slug/bot" | "*/bot": "fast" | "strong"},   a bot's model (MODELS; unset is auto)
 "cli_models": {"codex": {"fast", "strong"}},   a CLI engine's two models ("" is its login's default)
 "search": {"provider": "tavily" | "brave", "key"}}   web search for engines with none of their own

"*/bot" is the bot's default for every workspace; "slug/bot" overrides it in one workspace.

Keys never leave this module except to the api driver: public() shows the last
four characters only. team/ is already denied to bots and to osctl read-file.
"""
import functools
import json
import threading
import os
import re
import tempfile
from pathlib import Path

from core import paths

ROOT = paths.DATA
FORMATS = ("anthropic", "openai")
TERMINALS = ("shell", "claude", "codex")
# A bot's permission level on the owner's private turns (a shared thread, an invited person's
# turn and another person's Mac never get more than "ask"). Unset is DEFAULT_ACCESS: a bot works
# end to end on the owner's own turns unless the owner lowers it.
#   ask      changes files only when tagged (@bot, /skill, its DM); its shell runs osctl only
#   edits    changes files in its edit folders on any private turn
#   approve  edits, plus a shell in those folders, each command approved by a reviewer (Claude
#            Code's auto mode, Codex's automatic review, or on an API key a call to its model)
#   full     edits, plus any shell command in those folders, on every engine with a shell
#   Each shell command is checked by Leo Bot's gate first (dashboard/shell_rules.py). An Auto
#   job gets its bot's level too.
ACCESS = ("ask", "edits", "approve", "full")
DEFAULT_ACCESS = "full"
# A bot's model: auto (unset) lets the server pick per turn (a cheap model for quick turns, a
# stronger one for real work); fast and strong pin the engine's fast or strong model.
MODELS = ("fast", "strong")
# A workspace may also save "ask" or "auto" for a bot: that beats the bot's default for every
# workspace. Unset means inherit it.
EVERY = "*"  # the workspace part of a bot's default for every workspace: "*/cmo"
_ID_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,31}$")

# name: format, base url, needs a key, fast model, strong model
PRESETS = {
    "anthropic": {"name": "Anthropic", "format": "anthropic", "base_url": "https://api.anthropic.com",
                  "models": {"fast": "claude-haiku-5-5", "strong": "claude-sonnet-5-5"}},
    "openai": {"name": "OpenAI", "format": "openai", "base_url": "https://api.openai.com/v1",
               "models": {"fast": "gpt-5-mini", "strong": "gpt-5"}},
    "openrouter": {"name": "OpenRouter", "format": "openai", "base_url": "https://openrouter.ai/api/v1",
                   "models": {"fast": "anthropic/claude-haiku-5.5", "strong": "anthropic/claude-sonnet-5.5"}},
    "ollama": {"name": "Ollama (local)", "format": "openai", "base_url": "http://127.0.0.1:11434/v1",
               "no_key": True, "models": {"fast": "", "strong": ""}},
}


# ACP agents people commonly have: name, command, args.
ACP_PRESETS = {
    "opencode": {"name": "OpenCode", "command": "opencode", "args": ["acp"]},
    "gemini": {"name": "Gemini CLI", "command": "gemini", "args": ["--acp"]},
}


_LOCK = threading.RLock()  # every change reads, edits and rewrites engines.json: one at a time


def _locked(fn):
    @functools.wraps(fn)
    def run(*a, **kw):
        with _LOCK:
            return fn(*a, **kw)
    return run


def _file(root):
    return Path(root) / "team" / "engines.json"


def load(root=ROOT):
    try:
        data = json.loads(_file(root).read_text())
    except (OSError, ValueError):
        data = {}
    if not isinstance(data, dict):
        data = {}
    # A hand-edited file never crashes a turn: rows of the wrong shape are dropped here.
    data["providers"] = [p for p in data.get("providers") or [] if _provider_ok(p)]
    data["acp_agents"] = [a for a in data.get("acp_agents") or [] if _acp_ok(a)]
    for key in ("workspaces", "bots"):
        raw = data.get(key) if isinstance(data.get(key), dict) else {}
        data[key] = {k: v for k, v in raw.items() if isinstance(k, str) and isinstance(v, str) and v}
    raw = data.get("access") if isinstance(data.get("access"), dict) else {}
    data["access"] = {k: v for k, v in raw.items() if isinstance(k, str) and v in ACCESS
                      and not (v == DEFAULT_ACCESS and _every(k))}
    raw = data.get("models") if isinstance(data.get("models"), dict) else {}
    data["models"] = {k: v for k, v in raw.items() if isinstance(k, str)
                      and (v in MODELS or (v == "auto" and not _every(k)))}
    raw = data.get("cli_models") if isinstance(data.get("cli_models"), dict) else {}
    data["cli_models"] = {e: {t: m[t] for t in ("fast", "strong") if _model_name_ok(m.get(t))}
                          for e, m in raw.items() if e in CLI_MODEL_ENGINES and isinstance(m, dict)}
    raw = data.get("search") if isinstance(data.get("search"), dict) else {}
    data["search"] = ({"provider": raw["provider"], "key": raw["key"]}
                      if raw.get("provider") in SEARCH_PROVIDERS and isinstance(raw.get("key"), str) and raw["key"]
                      else {})
    for key in ("default", "people", "terminal"):
        if not isinstance(data.get(key), str):
            data.pop(key, None)
    return data


# CLI engines whose fast and strong models the owner names (an API key names its own per provider).
CLI_MODEL_ENGINES = ("codex",)
_MODEL_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:/-]{0,79}$")


def _model_name_ok(name):
    return isinstance(name, str) and bool(_MODEL_RE.match(name))


def set_cli_models(engine_id, fast, strong, root=ROOT):
    """A CLI engine's fast and strong models; "" leaves that one to its login's default."""
    if engine_id not in CLI_MODEL_ENGINES:
        raise ValueError("unknown engine")
    picked = {}
    for tier, name in (("fast", fast), ("strong", strong)):
        name = str(name or "").strip()
        if name and not _model_name_ok(name):
            raise ValueError(f"{tier} model: letters, digits and . _ : / - only")
        if name:
            picked[tier] = name
    data = load(root)
    if picked:
        data["cli_models"][engine_id] = picked
    else:
        data["cli_models"].pop(engine_id, None)
    save(data, root)


SEARCH_PROVIDERS = ("tavily", "brave")


def set_search(provider, key, root=ROOT):
    """The search key engines without their own search use. No provider clears it; an empty key
    keeps the saved one (the screen never shows it)."""
    provider, key = str(provider or ""), str(key or "").strip()
    data = load(root)
    if not provider:
        data["search"] = {}
    elif provider not in SEARCH_PROVIDERS:
        raise ValueError(f"search: one of {', '.join(SEARCH_PROVIDERS)}")
    else:
        key = key or (data["search"].get("key") if data["search"].get("provider") == provider else "")
        if not key or len(key) > 300 or any(ch.isspace() for ch in key):
            raise ValueError("search: a key is required")
        data["search"] = {"provider": provider, "key": key}
    save(data, root)


def search(root=ROOT):
    """{"provider", "key"} the owner added, or {}."""
    return dict(load(root)["search"])


def cli_models(engine_id, root=ROOT):
    """{"fast", "strong"} the owner named for a CLI engine, each possibly missing."""
    return dict(load(root)["cli_models"].get(engine_id) or {})


def _every(key):
    return key.startswith(f"{EVERY}/")


def _provider_ok(p):
    return (isinstance(p, dict) and isinstance(p.get("id"), str) and _ID_RE.match(p["id"])
            and p.get("format") in FORMATS and isinstance(p.get("base_url"), str) and base_url_ok(p["base_url"])
            and isinstance(p.get("key", ""), str) and isinstance(p.get("models"), dict)
            and all(isinstance(p["models"].get(t, ""), str) for t in ("fast", "strong")))


def _acp_ok(a):
    return (isinstance(a, dict) and isinstance(a.get("id"), str) and _ID_RE.match(a["id"])
            and isinstance(a.get("command"), str) and command_ok(a["command"])
            and isinstance(a.get("args", []), list) and all(isinstance(x, str) for x in a.get("args", [])))


_LOOPBACK = ("127.0.0.1", "localhost", "[::1]", "::1")


def base_url_ok(url):
    """An https address, or plain http only to this machine (Ollama): a key never crosses the
    network in clear text."""
    m = re.match(r"^(https?)://([^\s/?#@]+)", url or "")
    if not m:
        return False
    if m.group(1) == "https":
        return True
    host = m.group(2).lower()
    host = host.rsplit(":", 1)[0] if not host.startswith("[") else host.split("]")[0] + "]"
    return host in _LOOPBACK


def command_ok(command):
    """An absolute path, or a bare program name looked up on PATH: never a relative path,
    which would resolve inside the project folder a turn runs in."""
    return bool(command) and (os.path.isabs(command) or ("/" not in command and "\\" not in command))


def save(data, root=ROOT):
    path = _file(root)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, suffix=".tmp")  # mkstemp is 0600
    with os.fdopen(fd, "w") as f:
        json.dump(data, f, indent=1)
    os.replace(tmp, path)


def provider(provider_id, root=ROOT):
    return next((p for p in load(root)["providers"] if p["id"] == provider_id), None)


@_locked
def upsert_provider(fields, root=ROOT):
    """Add or edit one provider. An empty key on an edit keeps the saved key."""
    pid = str(fields.get("id") or "").strip().lower()
    if not _ID_RE.match(pid):
        raise ValueError("id: lowercase letters, digits and dashes")
    preset = PRESETS.get(pid, {})
    data = load(root)
    old = next((p for p in data["providers"] if p["id"] == pid), {})
    # An edit sends only what changed: what is saved fills in the rest.
    fmt = fields.get("format") or old.get("format") or preset.get("format")
    if fmt not in FORMATS:
        raise ValueError(f"format: one of {', '.join(FORMATS)}")
    base = str(fields.get("base_url") or old.get("base_url") or preset.get("base_url") or "").strip().rstrip("/")
    if not re.match(r"^https?://[^\s/]+", base):
        raise ValueError("base_url: an http(s) address")
    if not base_url_ok(base):
        raise ValueError("base_url: use https (plain http only for this machine, e.g. Ollama)")
    key = str(fields.get("key") or "").strip()
    if not key and old.get("key"):
        if old.get("base_url") != base:  # a saved key never follows a new address on its own
            raise ValueError("the address changed: enter the key again")
        key = old["key"]
    if not key and not (preset.get("no_key") or fields.get("no_key") or old.get("no_key")):
        raise ValueError("key required")
    wanted = fields.get("models") if isinstance(fields.get("models"), dict) else {}
    defaults = old.get("models") or preset.get("models") or {}
    models = {t: str(wanted.get(t) or defaults.get(t) or "").strip() for t in ("fast", "strong")}
    if not models["fast"] and not models["strong"]:
        raise ValueError("at least one model name required")
    models = {"fast": models["fast"] or models["strong"], "strong": models["strong"] or models["fast"]}
    row = {"id": pid, "name": str(fields.get("name") or old.get("name") or preset.get("name") or pid)[:60],
           "format": fmt, "base_url": base, "key": key, "models": models,
           **({"no_key": True} if not key else {})}
    data["providers"] = [p for p in data["providers"] if p["id"] != pid] + [row]
    save(data, root)
    return row


@_locked
def upsert_acp(fields, root=ROOT):
    """A CLI agent, from a preset or a command of your own. The server allows this from this machine only."""
    aid = str(fields.get("id") or "").strip().lower()
    if not _ID_RE.match(aid):
        raise ValueError("id: lowercase letters, digits and dashes")
    preset = ACP_PRESETS.get(aid, {})
    command = str(fields.get("command") or preset.get("command") or "").strip()
    args = fields.get("args") if isinstance(fields.get("args"), list) else preset.get("args") or []
    if not command or not all(isinstance(a, str) for a in args):
        raise ValueError("command required")
    if not command_ok(command):
        raise ValueError("command: a program name (found on PATH) or a full path, not a relative one")
    row = {"id": aid, "name": str(fields.get("name") or preset.get("name") or aid)[:60], "command": command, "args": args}
    data = load(root)
    data["acp_agents"] = [a for a in data["acp_agents"] if a["id"] != aid] + [row]
    save(data, root)
    return row


@_locked
def remove_acp(agent_id, root=ROOT):
    data = load(root)
    data["acp_agents"] = [a for a in data["acp_agents"] if a["id"] != agent_id]
    _clear_engine(data, f"acp:{agent_id}")
    save(data, root)


def _clear_engine(data, gone):
    for key in ("default", "people"):
        if data.get(key) == gone:
            data[key] = ""
    for key in ("workspaces", "bots"):
        data[key] = {k: v for k, v in data[key].items() if v != gone}


@_locked
def forget_workspace(slug, root=ROOT):
    """A deleted workspace: its engine picks and its bots' picks go too."""
    data = load(root)
    data["workspaces"].pop(slug, None)
    data["bots"] = {k: v for k, v in data["bots"].items() if not k.startswith(f"{slug}/")}
    data["access"] = {k: v for k, v in data["access"].items() if not k.startswith(f"{slug}/")}
    data["models"] = {k: v for k, v in data["models"].items() if not k.startswith(f"{slug}/")}
    save(data, root)


@_locked
def remove_provider(provider_id, root=ROOT):
    data = load(root)
    data["providers"] = [p for p in data["providers"] if p["id"] != provider_id]
    _clear_engine(data, f"api:{provider_id}")
    save(data, root)


@_locked
def set_choice(name, value, scope=None, root=ROOT):
    """Set default | people | terminal, one workspace's or bot's engine, or a bot's access or
    model ("" clears it). A bot's scope is "slug/bot", or "*/bot" for every workspace."""
    data = load(root)
    value = str(value or "")
    if name == "terminal":
        if value not in TERMINALS:
            raise ValueError("unknown terminal")
        data["terminal"] = value
    elif name in ("default", "people"):
        if name == "people" and value and not value.startswith("api:"):
            raise ValueError("invited people run on an API key")
        data[name] = value
    elif name in ("workspaces", "bots"):
        if not scope:
            raise ValueError("scope required")
        if value:
            data[name][scope] = value
        else:
            data[name].pop(scope, None)
    elif name == "access":
        if not scope:
            raise ValueError("scope required")
        if value not in ("", *ACCESS):
            raise ValueError(f"access: one of {', '.join(ACCESS)}")
        if not value or (value == DEFAULT_ACCESS and _every(scope)):
            data["access"].pop(scope, None)
        else:
            data["access"][scope] = value
    elif name == "models":
        if not scope:
            raise ValueError("scope required")
        if value not in ("", "auto", *MODELS):
            raise ValueError(f"model: auto, {', '.join(MODELS)}")
        if not value or (value == "auto" and _every(scope)):
            data["models"].pop(scope, None)
        else:
            data["models"][scope] = value
    else:
        raise ValueError("unknown setting")
    save(data, root)


def _for_bot(table, ws, bot):
    """The workspace's own pick for a bot, else its pick for every workspace, else None."""
    return table.get(f"{ws}/{bot}") or table.get(f"{EVERY}/{bot}")


def access(ws, bot, root=ROOT):
    """A bot's permission level in a workspace (ACCESS): DEFAULT_ACCESS unless the owner set one."""
    return _for_bot(load(root)["access"], ws, bot) or DEFAULT_ACCESS


def model(ws, bot, root=ROOT):
    """A bot's model in a workspace: "fast", "strong", or "" for auto (the server picks)."""
    pick = _for_bot(load(root)["models"], ws, bot)
    return pick if pick in MODELS else ""


def public(root=ROOT):
    """The settings for the engines screen: never a key, only its last four characters."""
    data = load(root)
    rows = []
    for p in data["providers"]:
        key = p.get("key") or ""
        rows.append({**{k: p.get(k) for k in ("id", "name", "format", "base_url", "models")},
                     "key_hint": key[-4:] if key else "", "no_key": not key})
    return {"providers": rows, "default": data.get("default") or "", "people": data.get("people") or "",
            "workspaces": data["workspaces"], "bots": data["bots"], "access": data["access"],
            "access_default": DEFAULT_ACCESS,
            "models": data["models"], "cli_models": data["cli_models"],
            "search": ({"provider": data["search"]["provider"], "key_hint": data["search"]["key"][-4:]}
                       if data["search"] else {}),
            "terminal": data.get("terminal") or "shell", "acp_agents": data["acp_agents"],
            "acp_presets": ACP_PRESETS,
            "presets": {k: {f: v.get(f) for f in ("name", "format", "base_url", "models", "no_key")}
                        for k, v in PRESETS.items()}}
