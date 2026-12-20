"""integrations.py — connected apps state (Composio), in gitignored team/integrations.json.

  composio.api_key     the user's own Composio project key; write-only (public() never returns it)
  people.<pid>         Composio user id (random, never personal) + one session per workspace
                       (sessions.<ws>), each pinned to that workspace's accounts
  known.<account id>   {"toolkit", "label"}: the ACTIVE accounts Composio listed last time
  access.<ws>.<bot>    account id -> "read" | "write" (non-reads wait on approval) | "act" (non-reads
                       run at once, except the ones that always ask: core.app_rules.decide)

An account is connected once and nobody can use it until the owner lets one bot
use it in one project. A project's session is pinned by Composio to the accounts
its bots may use; which of those a bot may name is checked on every call
(dashboard/apps_relay.py).

A file from before access was per account holds `accounts` (a project's picks)
and `grants` (a bot's apps): load() turns the pair into `access`, so every bot
keeps what it could use. Bots are denied Read on this file
(chat_session.SECRET_FILE_GLOBS).
"""
import json
import re
import secrets
import threading
import time
from pathlib import Path

from core import app_rules, bots

LOCK = threading.Lock()
# read: reads only. write: other calls wait for a click. act: other calls run at once,
# except deletes, money, code, access changes and paid toolkits (core.app_rules.decide).
SCOPES = ("read", "write", "act")
_WIDTH = {s: i for i, s in enumerate(SCOPES)}
# What HQ's Chief of Staff could use with no stored grant, before access was per account.
_OLD_DEFAULT = {"gmail": "write", "googlecalendar": "write"}
_SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,63}$")
_ACCOUNT_RE = re.compile(r"[A-Za-z0-9_-]{1,64}")
LINK_WS = "_link"  # the session that only makes connect links; never a bot's
MAX_ACCOUNTS = 10  # Composio's multi-account cap per toolkit and session
DEFAULT_SEND_CAP = 50  # sends a day per connected account when the owner set none
MAX_SEND_CAP = 500


def _path(root):
    return Path(root) / "team" / "integrations.json"


def load(root=bots.ROOT):
    try:
        data = json.loads(_path(root).read_text())
    except (OSError, ValueError):
        return {}
    if not isinstance(data, dict):
        return {}
    if "access" not in data and ("accounts" in data or "grants" in data):
        data["access"] = _from_old(_dict(data.pop("accounts", None)), _dict(data.pop("grants", None)))
        data.pop("seen", None)
    return data


def _dict(value):
    return value if isinstance(value, dict) else {}


def _from_old(accounts, grants):
    """Each bot's access from a project's picked accounts and the bot's apps: the accounts it
    could use before, at the same level."""
    out = {}
    for ws, picks in accounts.items():
        by_bot = _dict(grants.get(ws))
        if ws == bots.HQ:
            by_bot = {bots.ROOT_BOT: _OLD_DEFAULT, **by_bot}
        for bot, apps in by_bot.items():
            mine = {aid: _dict(apps)[tk] for tk, ids in _dict(picks).items() if _dict(apps).get(tk) in SCOPES
                    for aid in ids}
            if mine:
                out.setdefault(ws, {})[bot] = mine
    return out


def _save(root, data):
    # mkstemp creates the temp file 0600 and os.replace keeps that mode.
    bots._atomic_write(_path(root), json.dumps(data, indent=2) + "\n")


def _update(root, fn):
    with LOCK:
        data = load(root)
        out = fn(data)
        _save(root, data)
        return out


def public(root=bots.ROOT):
    c = load(root).get("composio") or {}
    return {"configured": bool(c.get("api_key")), "saved": c.get("saved")}


def api_key(root=bots.ROOT):
    return (load(root).get("composio") or {}).get("api_key") or None


def set_key(key, root=bots.ROOT):
    if not isinstance(key, str) or not key.strip():
        raise ValueError("api_key required")
    _update(root, lambda d: d.__setitem__("composio", {"api_key": key.strip(), "saved": time.time()}))


def remove_key(root=bots.ROOT):
    """Forget the key and every session made with it; who may use what stays."""
    def fn(d):
        d.pop("composio", None)
        for row in (d.get("people") or {}).values():
            for k in ("session_id", "mcp_url", "sessions"):
                row.pop(k, None)
    _update(root, fn)


def person(pid, root=bots.ROOT):
    def fn(d):
        row = d.setdefault("people", {}).setdefault(pid, {})
        row.setdefault("composio_user_id", "leobot-" + secrets.token_hex(8))
        return json.loads(json.dumps(row))
    return _update(root, fn)


def session(pid, ws, root=bots.ROOT):
    """{"session_id", "mcp_url", "pin"} saved for this person and workspace, or {}."""
    return dict(((person(pid, root).get("sessions") or {}).get(ws)) or {})


def save_session(pid, ws, session_id, mcp_url, pin, root=bots.ROOT):
    person(pid, root)

    def fn(d):
        row = d["people"][pid]
        row.pop("session_id", None)  # one shared session from before workspaces had their own
        row.pop("mcp_url", None)
        row.setdefault("sessions", {})[ws] = {"session_id": session_id, "mcp_url": mcp_url, "pin": pin}
    _update(root, fn)


def forget_session(pid, ws, root=bots.ROOT):
    _update(root, lambda d: (((d.get("people") or {}).get(pid) or {}).get("sessions") or {}).pop(ws, None))


def is_account_id(value):
    return isinstance(value, str) and bool(_ACCOUNT_RE.fullmatch(value))


def note_known(rows, root=bots.ROOT):
    """Replace the known ACTIVE accounts with Composio's current list. A new one is open to
    nobody until the owner lets a bot use it."""
    known = {r["id"]: {"toolkit": r["toolkit"], "label": r["label"]}
             for r in rows if is_account_id(r.get("id")) and _SLUG_RE.match(r.get("toolkit") or "")}
    _update(root, lambda d: d.__setitem__("known", known))
    return known


def forget_account(account_id, root=bots.ROOT):
    """Drop a disconnected account from the known list and every bot's access."""
    def fn(d):
        (d.get("known") or {}).pop(account_id, None)
        (d.get("send_caps") or {}).pop(account_id, None)
        for ws, by_bot in list(_dict(d.get("access")).items()):
            for bot in list(_dict(by_bot)):
                _drop(d, ws, bot, account_id)
    _update(root, fn)


def forget_workspace(ws, root=bots.ROOT):
    """A deleted project: a new one with the same slug starts with no apps."""
    if ws in (bots.HQ, LINK_WS):
        return

    def fn(d):
        _dict(d.get("access")).pop(ws, None)
        for row in (d.get("people") or {}).values():
            (row.get("sessions") or {}).pop(ws, None)
    _update(root, fn)


def set_label(account_id, label, root=bots.ROOT):
    def fn(d):
        row = (d.get("known") or {}).get(account_id)
        if row:
            row["label"] = label
    _update(root, fn)


def send_cap(account, root=bots.ROOT):
    """Sends a day this account may make, across every bot and workspace (the account is what
    an app flags, not the workspace)."""
    cap = (load(root).get("send_caps") or {}).get(account)
    return cap if isinstance(cap, int) and not isinstance(cap, bool) and 1 <= cap <= MAX_SEND_CAP \
        else DEFAULT_SEND_CAP


def set_send_cap(account, daily, root=bots.ROOT):
    """Set (or with None reset to the default) one known account's daily send cap."""
    if daily is not None and (not isinstance(daily, int) or isinstance(daily, bool)
                              or not 1 <= daily <= MAX_SEND_CAP):
        raise ValueError(f"sends per day is a whole number from 1 to {MAX_SEND_CAP}")

    def fn(d):
        if account not in (d.get("known") or {}):
            raise ValueError("unknown account: reload Apps")
        caps = d.setdefault("send_caps", {})
        if daily is None:
            caps.pop(account, None)
        else:
            caps[account] = daily
    _update(root, fn)
    return send_cap(account, root)


def send_caps(root=bots.ROOT):
    """{account id: its daily send cap} for every known account, the default filled in."""
    return {aid: send_cap(aid, root) for aid in known(root)}


def known(root=bots.ROOT):
    return dict(load(root).get("known") or {})


def _drop(d, ws, bot, account_id):
    """Take one account from one bot in loaded data, leaving no empty rows behind."""
    by_bot = _dict(_dict(d.get("access")).get(ws))
    _dict(by_bot.get(bot)).pop(account_id, None)
    if not by_bot.get(bot):
        by_bot.pop(bot, None)
    if not by_bot:
        _dict(d.get("access")).pop(ws, None)


def _usable(data, ws, bot):
    """{account id: scope}: the bot's accounts in this project that are still ACTIVE."""
    live = _dict(data.get("known"))
    mine = _dict(_dict(_dict(data.get("access")).get(ws)).get(bot))
    return {aid: scope for aid, scope in mine.items()
            if scope in SCOPES and aid in live and live[aid].get("toolkit") not in app_rules.BLOCKED_TOOLKITS}


def access(ws, bot, root=bots.ROOT):
    """{account id: "read" | "write" | "act"} this bot may use in this project."""
    return _usable(load(root), ws, bot)


def _by_app(ids, data):
    out = {}
    for aid in ids:
        out.setdefault(data["known"][aid]["toolkit"], []).append(aid)
    return out


def accounts_of(ws, bot, root=bots.ROOT):
    """{toolkit: [account id, ...]} this bot may use in this project."""
    data = load(root)
    return _by_app(_usable(data, ws, bot), data)


def accounts_for(ws, root=bots.ROOT):
    """{toolkit: [account id, ...]} any bot of this project may use: what its session is pinned to."""
    data = load(root)
    ids = {aid: None for bot in _dict(_dict(data.get("access")).get(ws)) for aid in _usable(data, ws, bot)}
    return _by_app(ids, data)


def effective_grant(ws, bot, root=bots.ROOT):
    """{toolkit: scope} for this bot here: its widest level over the accounts it may use. One
    call is judged by its own account's level (dashboard/apps_relay.py)."""
    data = load(root)
    out = {}
    for aid, scope in _usable(data, ws, bot).items():
        tk = data["known"][aid]["toolkit"]
        if tk not in out or _WIDTH[scope] > _WIDTH[out[tk]]:
            out[tk] = scope
    return out


def all_access(root=bots.ROOT):
    """Every project's access as stored: {ws: {bot: {account id: scope}}}."""
    return json.loads(json.dumps(_dict(load(root).get("access"))))


def set_access(ws, bot, account_id, scope, root=bots.ROOT):
    """Let one bot use one known account in one project (None takes it away); returns the
    bot's accounts there."""
    if not is_account_id(account_id):
        raise ValueError("bad account")
    if scope is not None and scope not in SCOPES:
        raise ValueError(f"bad access level: {scope!r}")

    def fn(d):
        row = _dict(d.get("known")).get(account_id)
        if not row:
            raise ValueError("unknown account: reload Apps")
        tk = row["toolkit"]
        if scope is None:
            _drop(d, ws, bot, account_id)
        elif tk in app_rules.BLOCKED_TOOLKITS:
            raise ValueError(f"{tk} cannot be used by a bot")
        else:
            by_bot = d.setdefault("access", {}).setdefault(ws, {})
            same_app = {a for mine in by_bot.values() for a in _dict(mine)
                        if _dict(d["known"].get(a)).get("toolkit") == tk}
            if account_id not in same_app and len(same_app) >= MAX_ACCOUNTS:
                raise ValueError(f"at most {MAX_ACCOUNTS} {tk} accounts per project")
            by_bot.setdefault(bot, {})[account_id] = scope
        return _usable(d, ws, bot)
    return _update(root, fn)
