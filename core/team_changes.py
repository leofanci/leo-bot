"""Team changes: a `TEAM:` block a bot ends its reply with, to change the team.

    TEAM: <short title>
    why: <one line the owner reads>
    1. create: data-analyst | name: Data Analyst | reports_to: research | skills: market-sizing | model: strong | instructions: <role text>
    2. update: cmo | model: fast | instructions+: <text appended to the role text>
    3. access: data-analyst | level: ask
    4. switch: support | on: no
    5. channel: t-launch | lead: gtm | members: gtm, social, data-analyst

extract() cuts the block out of a reply (only a block that ends it), parse() reads it into a
Change, problems() checks it against the team before any card shows. The owner's Approve applies
it.
"""
import dataclasses
import json
import os
import re
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from core import bot_store, bots, memory, rooms, skill_loads
from dashboard.engines import config

MAX_OPS = 12
MAX_CREATE = 4
TITLE_MAX = 80
WHY_MAX = 300
NOTICE = "The team change did not hold up: {why}"
FRESH_THREAD = "Start a fresh thread for this change: this one has read outside content."

KINDS = ("create", "update", "access", "switch", "channel", "skill")
_BOT_KEYS = ("name", "icon", "title", "reports_to", "skills", "default_skill", "model", "engine", "scope")
_KEYS = {
    "create": _BOT_KEYS + ("instructions",),
    "update": _BOT_KEYS + ("instructions", "instructions+"),
    "access": ("level", "scope"),
    "switch": ("on",),
    "channel": ("lead", "members"),
    "skill": ("members", "instructions"),
}
_TEXT_KEYS = ("instructions", "instructions+")
# What a bot may change about itself.
SELF_KEYS = frozenset({"name", "icon", "title", "body", "body_append", "model", "scope"})

_HEAD_RE = re.compile(r"^[ \t>#*_-]*TEAM[*_ \t]*:[*_ \t]*(.*)$")
_WHY_RE = re.compile(r"^[ \t>*_-]*why[*_ \t]*:[*_ \t]*(.*)$", re.I)
_OP_RE = re.compile(r"^\s*\d+\.\s+(.*)$")
_FENCE_RE = re.compile(r"^\s*(```|~~~)[\w-]*\s*$")
_KV_RE = re.compile(r"^\s*([A-Za-z_]+\+?)\s*:\s*(.*)$", re.S)
_YES, _NO = ("yes", "on", "true", "y"), ("no", "off", "false", "n")


@dataclass(frozen=True)
class Op:
    kind: str     # create | update | access | switch | channel
    target: str   # a bot id; for channel `t-<name>`
    fields: dict  # create/update: name icon title reports_to skills(list) default_skill model engine
                  # body body_append scope("every"); access: level scope; switch: on(bool);
                  # channel: lead members(list). Only keys the block carried are present.


@dataclass(frozen=True)
class Change:
    title: str
    why: str
    ops: tuple


def _block_end(lines, start):
    """Index of the block's last line: the last `why:` or operation line after the head."""
    end = start
    for i in range(start + 1, len(lines)):
        if _WHY_RE.match(lines[i]) or _OP_RE.match(lines[i]):
            end = i
        elif lines[i].strip():
            break
    return end


def extract(text):
    """(reply without the block, the block's text or None). Only a block that ends the reply counts
    (a closing code fence may follow it); a code fence directly around it is cut with it."""
    text = text or ""
    lines = text.splitlines()
    head = next((i for i in range(len(lines) - 1, -1, -1) if _HEAD_RE.match(lines[i])), None)
    if head is None:
        return text, None
    end = _block_end(lines, head)
    nxt = end + 1
    while nxt < len(lines) and not lines[nxt].strip():
        nxt += 1
    closing = None
    if nxt < len(lines) and _FENCE_RE.match(lines[nxt]):
        closing, nxt = nxt, nxt + 1
        while nxt < len(lines) and not lines[nxt].strip():
            nxt += 1
    if nxt < len(lines):
        return text, None
    keep = lines[:head]
    prev = len(keep) - 1
    while prev >= 0 and not keep[prev].strip():
        prev -= 1
    opener = prev >= 0 and sum(bool(_FENCE_RE.match(x)) for x in keep[:prev + 1]) % 2 == 1
    if opener and closing is not None:
        if _FENCE_RE.match(keep[prev]):
            del keep[prev:]
        else:  # the block sat inside a longer code body: keep that body's closing fence
            keep.append(lines[closing])
    clean = re.sub(r"\n{3,}", "\n\n", "\n".join(keep)).strip()
    return clean, "\n".join(lines[head:end + 1]).strip()


def _handle(value):
    return value.strip().lower().lstrip("@").strip()


def _handles(value):
    return list(dict.fromkeys(h for h in (_handle(x) for x in value.split(",")) if h))


def _split_fields(n, kind, rest):
    """{key: value} from the `|` parts after the first; a part that opens with no known key of this
    kind continues the role text before it, so a `|` inside role text survives."""
    allowed, fields, last = _KEYS[kind], {}, None
    for part in rest:
        m = _KV_RE.match(part)
        key = m.group(1).lower() if m else None
        if key in allowed:
            if key in fields:
                raise ValueError(f"operation {n}: {key} given twice")
            fields[key], last = m.group(2), key
        elif last in _TEXT_KEYS:
            fields[last] += "|" + part
        else:
            raise ValueError(f"operation {n}: {kind} has no field {key or part.strip()[:20]!r}")
    return {k: v.strip() for k, v in fields.items()}


def _parse_op(n, line):
    first, *rest = line.split("|")
    kind, sep, target = first.partition(":")
    kind, target = kind.strip().lower(), _handle(target)
    if not sep or kind not in KINDS:
        raise ValueError(f"operation {n}: start with one of {', '.join(KINDS)}")
    if not target:
        raise ValueError(f"operation {n}: {kind} names no bot" if kind != "channel"
                         else f"operation {n}: channel names no channel")
    raw = _split_fields(n, kind, rest)
    out = {}
    for key, value in raw.items():
        if key == "instructions":
            out["body"] = value
        elif key == "instructions+":
            out["body_append"] = value
        elif key == "skills":
            out[key] = _handles(value)
        elif key == "members":
            out[key] = _handles(value)
        elif key in ("reports_to", "default_skill", "lead"):
            out[key] = _handle(value)
        elif key in ("model", "engine", "level"):
            out[key] = value.strip() if key == "engine" else value.strip().lower()
        elif key == "scope":
            if value.strip().lower() != "every":
                raise ValueError(f"operation {n}: scope is only `every`")
            out[key] = "every"
        elif key == "on":
            v = value.strip().lower()
            if v not in _YES + _NO:
                raise ValueError(f"operation {n}: on is yes or no")
            out[key] = v in _YES
        else:
            out[key] = value
    if kind == "access" and "level" not in out:
        raise ValueError(f"operation {n}: access needs a level")
    if kind == "switch" and "on" not in out:
        raise ValueError(f"operation {n}: switch needs on: yes or no")
    if kind == "update" and not out:
        raise ValueError(f"operation {n}: update changes nothing")
    if kind in ("create", "update") and "scope" in out and not ({"model", "engine"} & out.keys()):
        raise ValueError(f"operation {n}: scope goes with model or engine")
    if "body" in out and "body_append" in out:
        raise ValueError(f"operation {n}: instructions and instructions+ together")
    if kind == "channel" and (not target.startswith("t-")
                              or not rooms._NAME_RE.match(target[2:])):
        raise ValueError(f"operation {n}: a channel is named t-<name>")
    return Op(kind, target, out)


def parse(block):
    """The block as a Change; ValueError with a one-line reason when it does not hold up."""
    title, why, ops = "", "", []
    for line in (block or "").splitlines():
        head, w, op = _HEAD_RE.match(line), _WHY_RE.match(line), _OP_RE.match(line)
        if head and not title and not ops:
            title = head.group(1).strip().strip("*_` ").strip()
        elif w and not why and not ops:
            why = w.group(1).strip().strip("*_` ").strip()
        elif op:
            if len(ops) >= 4 * MAX_OPS:
                raise ValueError(f"more than {4 * MAX_OPS} operations")
            ops.append(_parse_op(len(ops) + 1, op.group(1).strip()))
    if not title:
        raise ValueError("no title")
    if not ops:
        raise ValueError("no operations")
    return Change(title[:TITLE_MAX], why[:WHY_MAX], tuple(ops))


# ---- the check ------------------------------------------------------------ #

def engine_ready(engine_id, root):
    """Whether `engine_id` resolves to a configured, live engine. Shells out (15s timeout):
    call this before taking any lock, never while holding one."""
    from dashboard.engines import registry
    try:
        return bool(registry.get(engine_id, root).status().get("ok"))
    except Exception:  # EngineRefused, or a provider row that no longer builds
        return False


def _engine_problem(engine_id, root, status_cache=None):
    """Whether `engine_id` is configured and ready. `status_cache`, a {engine_id: ready} map
    from `engine_ready` probed before any lock was taken, is used when given; else this probes
    live itself (fine when `problems` is not called under TEAM_LOCK/config._LOCK)."""
    ok = status_cache[engine_id] if status_cache is not None and engine_id in status_cache \
        else engine_ready(engine_id, root)
    return None if ok else f"engine {engine_id} is not set up"


def _model_problem(value):
    return None if value in ("auto", *config.MODELS) else f"model: auto, {', '.join(config.MODELS)}"


def _store_fields(fields, bot):
    """The bot_store field dict for an op's fields; `bot` is the bot before the op (body_append)."""
    out = {k: fields[k] for k in ("name", "icon", "title", "reports_to", "skills", "default_skill")
           if k in fields}
    if "body" in fields:
        out["body"] = fields["body"]
    elif "body_append" in fields:
        out["body"] = (bot.body.rstrip() + "\n\n" + fields["body_append"]).strip() if bot else fields["body_append"]
    return out


def problems(change, proposer, team, ws, outside, access_of: Callable[[str], str], root=None,
             engine_status=None):
    """One line per reason `change` cannot be shown or applied; [] when it holds up. `team`: a
    bots.Team (never changed here); `access_of(bot)`: a bot's level in `ws`; `outside`: the thread
    has read outside content; `root`: the data folder (default bots.ROOT); `engine_status`: a
    {engine_id: ready} map from `engine_ready`, probed before any lock the caller holds (default
    None: probe live here, fine when this call is not made under TEAM_LOCK/config._LOCK)."""
    root = bots.ROOT if root is None else root
    out = []
    ops = change.ops
    if len(ops) > MAX_OPS:
        out.append(f"at most {MAX_OPS} operations in one block")
    if sum(o.kind == "create" for o in ops) > MAX_CREATE:
        out.append(f"at most {MAX_CREATE} new bots in one block")
    if outside and any(o.kind in ("access", "create", "skill")
                       or {"body", "body_append", "skills", "reports_to"} & o.fields.keys()
                       for o in ops):
        out.append(FRESH_THREAD)
    defs = {k: dataclasses.replace(b) for k, b in team.bots.items()}
    active = {k: b.active for k, b in defs.items()}
    if not active.get(proposer) and proposer == bots.ROOT_BOT:
        out.append("Leo is off in this project")
    stored_def = {}
    level = access_of(proposer)
    cap = config.ACCESS.index(level) if level in config.ACCESS else 0
    if any(_writes_ws(o) for o in ops):
        try:
            bots.ws_dir(ws, root)
        except ValueError:
            out.append(f"unknown workspace: {ws}")
    caps = (cap, _every_cap(proposer, cap, root))
    skills = [op.target for op in ops if op.kind == "skill"]
    new_bots = {op.target for op in ops if op.kind == "create"}
    if len(skills) != len(set(skills)):
        out.append("give each skill only once")
    for n, op in enumerate(ops, 1):
        if op.kind == "switch" and op.target == team.lead and not op.fields["on"] and team.lead != bots.ROOT_BOT:
            found = ["choose a different project lead first"]
        elif op.kind == "skill":
            found = (["invalid or reserved skill name"] if op.target in new_bots
                     else _skill_problems(op, proposer, active, ws, root))
        elif op.kind == "create" and proposer != bots.ROOT_BOT and proposer == team.lead and active.get(proposer):
            found = _create(op, defs, active, stored_def, root, engine_status)
        else:
            found = _op_problems(op, proposer, defs, active, stored_def, caps, ws, root, engine_status)
        out += [f"op {n}: {p}" for p in found]
    return out


def _skill_problems(op, proposer, active, ws, root):
    name, members = op.target, op.fields.get("members")
    if not active.get(proposer) or not members or not all(active.get(b) for b in members):
        return ["skill needs an active proposer and active members here"]
    if (not re.fullmatch(r"[a-z][a-z0-9-]{1,49}", name) or name in active
            or name in bots.RESERVED_NEW_NAMES or name in bot_store._workflow_names(root)):
        return ["invalid or reserved skill name"]
    try:
        old = bots.private_skills(ws, root).get(name, {})
    except (ValueError, OSError):
        return ["cannot read workspace skills"]
    body = op.fields.get("body", old.get("body", ""))
    if name in skill_loads.names():
        if body:
            return ["use a new name for a variant of a built-in skill"]
    elif not body or len(body) > 8000:
        return ["skill needs instructions of 1 to 8000 characters"]
    return []


def _writes_ws(op):
    """Whether the op writes a per-workspace value (so the workspace must exist)."""
    if op.kind in ("switch", "channel", "create", "skill"):
        return True
    scoped = "scope" not in op.fields
    return scoped and (op.kind == "access" or bool({"model", "engine"} & op.fields.keys()))


def _every_cap(proposer, here, root):
    """Index of the lowest access level the proposer holds anywhere: this workspace (`here`), its
    machine-wide level and each workspace override. A `scope: every` raise may not pass it."""
    table = config.load(root)["access"]
    levels = [table.get(f"{config.EVERY}/{proposer}", config.DEFAULT_ACCESS)]
    levels += [v for k, v in table.items() if k.endswith(f"/{proposer}") and not config._every(k)]
    return min([here] + [config.ACCESS.index(v) for v in levels if v in config.ACCESS])


def _rights(op, proposer):
    """Why `proposer` may not make `op`, or None."""
    if op.kind == "channel" or op.kind == "create":
        return None if proposer == bots.ROOT_BOT else f"only @{bots.ROOT_BOT} can {op.kind}"
    if op.target == proposer:
        if op.kind != "update":
            return f"a bot cannot {op.kind} itself"
        extra = sorted(set(op.fields) - SELF_KEYS)
        if extra:
            names = ", ".join(k.replace("body_append", "role text").replace("body", "role text")
                              for k in extra)
            return (f"@{proposer} may change only its name, icon, title, role text and model, "
                    f"not {names}")
        return None
    if proposer != bots.ROOT_BOT:
        return f"@{proposer} may change only itself, not @{op.target}"
    return None


def _op_problems(op, proposer, defs, active, stored_def, caps, ws, root, engine_status=None):
    why = _rights(op, proposer)
    if why:
        return [why]
    if op.kind == "create":
        return _create(op, defs, active, stored_def, root, engine_status)
    if op.kind == "channel":
        return _channel(op, defs, active, ws, root)
    if op.target not in defs:
        return [f"@{op.target} is not on the team"]
    if op.kind == "update":
        return _update(op, defs, stored_def, root, engine_status)
    if op.kind == "access":
        if op.fields["level"] not in config.ACCESS:
            return [f"access level: one of {', '.join(config.ACCESS)}"]
        every = op.fields.get("scope") == "every"
        if config.ACCESS.index(op.fields["level"]) > caps[1 if every else 0]:
            return [f"access {op.fields['level']} is above @{proposer}'s own level"
                    + (" in some workspace" if every else "")]
        return []
    if op.kind == "switch":
        if op.target == bots.ROOT_BOT and not op.fields["on"]:
            return [f"@{bots.ROOT_BOT} is always on"]
        active[op.target] = op.fields["on"] or op.target == bots.ROOT_BOT
        return []
    return [f"unknown operation {op.kind}"]


def _setting_problems(fields, root, engine_status=None):
    out = []
    if "model" in fields and _model_problem(fields["model"]):
        out.append(_model_problem(fields["model"]))
    if "engine" in fields:
        p = _engine_problem(fields["engine"], root, engine_status)
        if p:
            out.append(p)
    return out


def _apply_memory(bot, fields):
    new = _store_fields(fields, bot)
    for key, value in new.items():
        if key == "skills":
            bot.skills = tuple(value)
            bot.data_skills = bool(value)
            if bot.default_skill not in bot.skills:
                bot.default_skill = bot.skills[0] if bot.skills else ""
        else:
            setattr(bot, key, value)
    if new.get("default_skill") in bot.skills:
        bot.default_skill = new["default_skill"]


def _create(op, defs, active, stored_def, root, engine_status=None):
    why = bot_store.id_problem(op.target, defs, root)
    if why:
        return [why]
    fields = _store_fields(op.fields, None)
    fields.setdefault("reports_to", bots.ROOT_BOT)
    out = bot_store.field_problems(op.target, fields, defs) + _setting_problems(op.fields, root, engine_status)
    if not out:
        bot = bots.Bot(id=op.target, name=fields.get("name") or op.target, handle=op.target,
                       icon=fields.get("icon") or "●", reports_to=fields["reports_to"], skills=(),
                       default_skill="", custom=True)
        defs[op.target], active[op.target] = bot, True
        _apply_memory(bot, fields)
        stored_def[op.target] = fields.get("default_skill")
    return out


def _update(op, defs, stored_def, root, engine_status=None):
    bot = defs[op.target]
    fields = _store_fields(op.fields, bot)
    stored = stored_def[op.target] if op.target in stored_def else bot_store.stored_default(root, op.target)
    out = bot_store.field_problems(op.target, fields, defs, stored) + _setting_problems(op.fields, root, engine_status)
    if not out:
        _apply_memory(bot, fields)
        if "default_skill" in fields:
            stored_def[op.target] = fields["default_skill"]
    return out


def _channel(op, defs, active, ws, root):
    out = []
    names = [op.fields["lead"]] if op.fields.get("lead") else []
    names += op.fields.get("members") or []
    for name in dict.fromkeys(names):
        if name not in defs:
            out.append(f"@{name} is not on the team")
        elif not active.get(name):
            out.append(f"@{name} is switched off in this workspace")
    return out


# ---- apply and undo --------------------------------------------------------- #

_TABLES = {"engine": "bots", "model": "models"}  # op field -> engines.json table


def _rel(path, root):
    return Path(path).relative_to(Path(root)).as_posix()


def _history_path(root, rel):
    """Path(root)/rel, refused (ValueError) when `rel` (a "file" value from a history row) does
    not resolve inside root: defense in depth should history.jsonl ever hold a tampered row."""
    root_r = Path(root).resolve()
    full = (root_r / rel).resolve()
    if full != root_r and root_r not in full.parents:
        raise ValueError(f"invalid path in history: {rel}")
    return full


def _project(ws):
    """Slug of the workspace's project, None for HQ (memory and file paths)."""
    return None if not ws or ws == bots.HQ else ws


def _bot_value(root, bot, key):
    got = bot_store._read(bot_store._file(root, bot))
    fm, body = got or ({}, "")
    if key == "body":
        return body.strip() or None
    return fm.get(key)


def _after_value(key, value):
    if key == "body":
        return (value or "").strip() or None
    stored = bot_store._store(value)
    return stored.strip() if isinstance(stored, str) else stored


def _read_json(path):
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _state_value(path, bot):
    active = _read_json(path).get("active")
    return active.get(bot) if isinstance(active, dict) else None


def _set_state(path, bot, value):
    data = _read_json(path)
    active = data.get("active") if isinstance(data.get("active"), dict) else {}
    if value is None:
        active.pop(bot, None)
    else:
        active[bot] = bool(value)
    data["active"] = active
    bots._atomic_write(path, json.dumps(data, indent=2) + "\n")


def _setting(table, scope, root):
    return config.load(root)[table].get(scope)


def _snapshot(root, ws, change):
    paths = {config._file(root), bots.ws_dir(ws, root) / "state.json", bots.ws_dir(ws, root) / "rooms.json"}
    if any(op.kind == "skill" for op in change.ops):
        paths.add(bots.ws_dir(ws, root) / "skills.json")
    paths |= {bot_store._file(root, o.target) for o in change.ops if o.kind in ("create", "update")}
    out = {}
    for p in paths:
        try:
            out[p] = p.read_bytes()
        except OSError:
            out[p] = None
    return out


def _restore(snap):
    for p, raw in snap.items():
        try:
            if raw is None:
                p.unlink(missing_ok=True)
            elif not p.exists() or p.read_bytes() != raw:
                p.parent.mkdir(parents=True, exist_ok=True)
                fd, tmp = tempfile.mkstemp(dir=p.parent, suffix=".tmp")
                with os.fdopen(fd, "wb") as f:
                    f.write(raw)
                os.replace(tmp, p)
        except OSError:
            pass


def _entry(root, kind, target, path, key, before, after):
    return {"op": kind, "target": target, "file": _rel(path, root), "key": key,
            "before": before, "after": after}


def _do_setting(root, kind, bot, ws, fields, name, scope_key):
    scope = f"{config.EVERY}/{bot}" if fields.get("scope") == "every" else f"{ws}/{bot}"
    before = _setting(name, scope, root)
    config.set_choice(name, fields[scope_key], scope, root)
    return _entry(root, kind, bot, config._file(root), f"{name}:{scope}", before, _setting(name, scope, root))


def _do_op(op, ws, root):
    out = []
    if op.kind == "skill":
        path = bots.ws_dir(ws, root) / "skills.json"
        catalog = bots.private_skills(ws, root)
        before = catalog.get(op.target)
        after = {"body": op.fields.get("body", (before or {}).get("body", "")),
                 "members": op.fields["members"]}
        catalog[op.target] = after
        bots._write_private(path, catalog)
        entry = _entry(root, "skill", op.target, path, "skill", before, after)
        removed = _skill_members_removed(entry)
        if removed:
            entry["removed_instances"] = _bot_instances(bots.load_defs(data=root).get, removed)
        return [entry]
    if op.kind in ("create", "update"):
        defs = bots.load_defs(data=root)
        fields = _store_fields(op.fields, defs.get(op.target))
        path = bot_store._file(root, op.target)
        if op.kind == "create":
            instance = bot_store.create(op.target, fields, root)
            out.append(dict(_entry(root, "create", op.target, path, "create", None, "created"),
                            instance=instance))
            state_path = bots.ws_dir(ws, root) / "state.json"
            before_active = _state_value(state_path, op.target)
            _set_state(state_path, op.target, True)
            out.append(_entry(root, "create", op.target, state_path, f"active:{op.target}",
                              before_active, True))
        elif fields:
            before = bot_store.update(op.target, fields, root)
            out += [_entry(root, "update", op.target, path, k, before.get(k), _after_value(k, v))
                    for k, v in fields.items()]
        for field, name in (("engine", "bots"), ("model", "models")):
            if field in op.fields:
                out.append(_do_setting(root, op.kind, op.target, ws, op.fields, name, field))
    elif op.kind == "access":
        out.append(_do_setting(root, "access", op.target, ws, op.fields, "access", "level"))
    elif op.kind == "switch":
        path = bots.ws_dir(ws, root) / "state.json"
        before = _state_value(path, op.target)
        _set_state(path, op.target, op.fields["on"])
        out.append(_entry(root, "switch", op.target, path, f"active:{op.target}", before, bool(op.fields["on"])))
    elif op.kind == "channel":
        out += _do_channel(op, ws, root)
    return out


def _do_channel(op, ws, root):
    name = op.target[2:]
    if not rooms._NAME_RE.match(name) or name in rooms._RESERVED:
        raise ValueError(f"channel name {name}: lowercase letters, digits, dashes, not general")
    path = bots.ws_dir(ws, root) / "rooms.json"
    rows = rooms._load_topics(ws, root)
    row = next((r for r in rows if r["name"] == name), None)
    lead = op.fields.get("lead") or (row or {}).get("lead") or bots.ROOT_BOT
    members = list(op.fields["members"]) if op.fields.get("members") is not None \
        else list((row or {}).get("members") or [])
    members = list(dict.fromkeys(members))
    if lead not in members:
        members.insert(0, lead)
    if row is None:
        new = {"name": name, "members": members, "lead": lead}
        rooms._save_topics(ws, root, rows + [new])
        return [_entry(root, "channel", op.target, path, "create", None, {"lead": lead, "members": members})]
    out = []
    for key, value in (("lead", lead), ("members", members)):
        if row.get(key) != value:
            out.append(_entry(root, "channel", op.target, path, key, row.get(key), value))
            row[key] = value
    if out:
        rooms._save_topics(ws, root, rows)
    return out


def _skill_members_removed(entry):
    return set((entry.get("before") or {}).get("members", [])) - set(entry["after"]["members"])


def _bot_instances(lookup, ids):
    # Legacy custom profiles need no migration: any replacement created by the store has a UUID.
    return {bid: bot.instance or ("legacy-custom" if bot.custom else "shipped")
            for bid in sorted(ids) if (bot := lookup(bid)) is not None}


def skill_bot_instances(change, proposer, team):
    """Bind a skill offer to its proposer and old/new members from the turn's team snapshot."""
    skill_ops = [op for op in change.ops if op.kind == "skill"]
    if not skill_ops:
        return {}
    ids = {proposer}
    for op in skill_ops:
        ids.update(op.fields["members"])
        ids.update(team.private_skills.get(op.target, {}).get("members", []))
    return _bot_instances(team.get, ids)


def apply(change, proposer, ws, root, outside, access_of, card="", project=None, skill_before=None,
          skill_instances=None):
    """Write the change. Returns the history ops, or a refusal line (nothing written). It re-checks
    first, writes under one lock, and restores every file it touched when a write fails. `card`: the
    history key ("<chat>:<msg>"); `project`: the workspace's project record (decides which bots are
    on by default where the state file has no entry), a plain venture when None outside HQ."""
    if not card:
        return "Not applied: no card id to keep the history under."
    # Probed before any lock: the live status check shells out, up to 15s.
    engines = {o.fields["engine"] for o in change.ops if "engine" in o.fields}
    engine_status = {e: engine_ready(e, root) for e in engines}
    with bot_store._LOCK, config._LOCK:
        team = bots.team(root, ws, project if project is not None else ({} if _project(ws) else None))
        if skill_before is not None and skill_before != {op.target: team.private_skills.get(op.target)
                                                         for op in change.ops if op.kind == "skill"}:
            return "Not applied: workspace skills changed. Request a new proposal."
        if skill_instances is not None and skill_instances != skill_bot_instances(change, proposer, team):
            return "Not applied: cannot verify the original workspace skill bots. Request a new proposal."
        found = problems(change, proposer, team, ws, outside, access_of, root=root,
                         engine_status=engine_status)
        if found:
            return "Not applied: " + "; ".join(found)
        try:
            snap = _snapshot(root, ws, change)
        except ValueError as e:
            return f"Not applied: {e}"
        done = []
        try:
            for op in change.ops:
                done += _do_op(op, ws, root)
            bot_store.record(card, done, root)
        except Exception as e:  # any write error: put every file back
            _restore(snap)
            return f"Not applied, nothing changed: {e}"
        return done


def _workspaces(root):
    folder = Path(root) / "projects"
    return [bots.HQ] + sorted(p.name for p in folder.iterdir() if p.is_dir()) if folder.is_dir() else [bots.HQ]


def _chats(root):
    for f in sorted((Path(root) / "chats").glob("*.json")) if (Path(root) / "chats").is_dir() else []:
        rec = _read_json(f)
        if rec:
            yield rec


def _bot_in_use(bot, root):
    for ws in _workspaces(root):
        try:
            paths_ = [memory.memory_path(bot, _project(ws), root)]
            if _project(ws):
                paths_.append(memory.memory_path(bot, _project(ws), root, shared=True))
        except ValueError:
            continue
        for p in paths_:
            try:
                if p.read_text(encoding="utf-8").strip():
                    return True
            except OSError:
                pass
    return any(isinstance(m, dict) and m.get("bot") == bot
               for rec in _chats(root) for m in rec.get("messages") or [])


def _ws_of_file(rel):
    parts = rel.split("/")
    return parts[1] if parts[0] == "projects" and len(parts) > 1 else bots.HQ


def _channel_used(ws, name, root):
    return any(rec.get("room") == f"{ws}/t-{name}" and rec.get("messages") for rec in _chats(root))


def _channel_row(ws, name, root):
    return next((r for r in rooms._load_topics(ws, root) if r["name"] == name), None)


def _still_holds(e, root, created, later=None):
    """Whether this history op's `after` is still what is stored; a line naming the change if not."""
    kind, target, key, after = e["op"], e["target"], e["key"], e["after"]
    if kind == "skill":
        now = bots.private_skills(_ws_of_file(e["file"]), root).get(target)
        return None if now == after else f"/{target} was changed"
    if kind == "create" and key == "create":
        path = bot_store._file(root, target)
        if not path.is_file():
            return f"@{target} was deleted"
        if not e.get("instance"):
            return f"original @{target} cannot be verified"
        fm, _ = bot_store._read(path) or ({}, "")
        if fm.get("custom") != "yes" or fm.get("instance") != e["instance"]:
            return f"@{target} was replaced or cannot be verified"
        return None
    if target in created and kind != "channel":
        return None  # deleting the new bot takes all of it
    if _is_setting(key):
        table, _, scope = key.partition(":")
        return None if _setting(table, scope, root) == after else f"@{target} {table} setting was changed"
    if kind == "update":
        now = _bot_value(root, target, key)
        now = now.strip() if isinstance(now, str) else now
        return None if now == after else f"@{target} {key} was changed"
    if kind == "switch":
        now = _state_value(_history_path(root, e["file"]), target)
        return None if now == after else f"@{target} on/off was changed"
    if kind == "channel":
        ws, name = _ws_of_file(e["file"]), target[2:]
        row = _channel_row(ws, name, root)
        if row is None:
            return f"#{name} was deleted"
        if key == "create":
            want = dict(after, **(later or {}))
            return None if (row.get("lead"), list(row.get("members") or [])) == (want["lead"], want["members"]) \
                else f"#{name} was changed"
        return None if row.get(key) == after else f"#{name} {key} was changed"
    return None


def undo(card, root):
    """Put back what card `card` changed. None when restored; else the line saying why not (what
    changed since, a new bot already in use) or what was left (a channel that has messages). A card
    trimmed out of the history (newest 500 lines) answers "No applied team change found"."""
    from dashboard import chat_store
    # chat_store.locked() too: no chat save can slip in between the in-use check and the delete.
    with bot_store._LOCK, config._LOCK, chat_store.locked():
        rows = [r for r in bot_store.history(root) if r.get("card") == card]
        if not rows:
            return "No applied team change found for this card."
        row = rows[-1]
        if row.get("undone"):
            return "This team change was already undone."
        if row.get("skill_undo_invalid"):
            return "Cannot undo: a workspace skill member was deleted."
        ops = [e for e in row.get("ops") or [] if isinstance(e, dict)]
        created = {e["target"] for e in ops if e["op"] == "create"}
        try:
            defs = bots.load_defs(data=root)
            for entry in (e for e in ops if e["op"] == "skill"):
                removed = _skill_members_removed(entry)
                if removed:
                    current = _bot_instances(defs.get, removed)
                    if current.keys() != removed or current != entry.get("removed_instances"):
                        return "Cannot undo: an original workspace skill member cannot be verified."
            changed = [w for w in _all_hold(ops, root, created) if w]
        except (KeyError, ValueError):
            return "Cannot undo: the history for this change is malformed."
        if changed:
            return "Cannot undo, changed since: " + "; ".join(dict.fromkeys(changed)) + "."
        for bot in sorted(created):
            if _bot_in_use(bot, root):
                return (f"Cannot undo: @{bot} has memory or chat messages already. "
                        "Delete it in Settings, All bots instead.")
        skipped = []
        try:
            snap = _undo_snapshot(root, ops)
        except (KeyError, ValueError):
            return "Cannot undo: the history for this change is malformed."
        try:
            _undo_ops(ops, created, root, skipped)
            bot_store.mark_undone(card, root)
        except Exception as e:
            _restore(snap)
            return f"Not undone, nothing changed: {e}"
        if skipped:
            return "Undone, except " + ", ".join(f"#{n} (it has messages: delete it from the sidebar)"
                                                 for n in skipped) + "."
        return None


def _all_hold(ops, root, created):
    """`_still_holds` for the last op that set each (file, target, key): an earlier one of the same
    card was overwritten by it. Later lead/members ops on a channel this card made are folded into
    its create entry."""
    new_ch = {(e["file"], e["target"]) for e in ops if e["op"] == "channel" and e["key"] == "create"}
    last, later = {}, {}
    for i, e in enumerate(ops):
        last[(e["file"], e["target"], e["key"])] = i
        if e["op"] == "channel" and (e["file"], e["target"]) in new_ch and e["key"] != "create":
            later.setdefault((e["file"], e["target"]), {})[e["key"]] = e["after"]
    out = []
    for i, e in enumerate(ops):
        if last[(e["file"], e["target"], e["key"])] != i:
            continue
        if e["op"] == "channel" and e["key"] != "create" and (e["file"], e["target"]) in new_ch:
            continue
        out.append(_still_holds(e, root, created, later.get((e["file"], e["target"]))))
    return out


def _is_setting(key):
    return key.partition(":")[0] in ("bots", "models", "access")


def _undo_snapshot(root, ops):
    paths = {config._file(root), bots._instructions_file(root), bot_store._history_file(root)}
    paths |= {_history_path(root, e["file"]) for e in ops}
    created = [e["target"] for e in ops if e["op"] == "create" and e["key"] == "create"]
    paths |= {bot_store._file(root, b) for b in created}
    if created:  # bot_store.delete rewrites these
        for ws in _workspaces(root):
            try:
                folder = bots.ws_dir(ws, root)
            except ValueError:
                continue
            paths |= {folder / "state.json", folder / "rooms.json", folder / "skills.json"}
            for b in created:
                for shared in (False, True):
                    try:
                        paths.add(memory.memory_path(b, _project(ws), root, shared=shared))
                    except ValueError:
                        pass
        defs = bots.load_defs(data=root)
        paths |= {bot_store._file(root, d.id) for d in defs.values() if d.reports_to in created}
    out = {}
    for p in paths:
        try:
            out[p] = p.read_bytes()
        except OSError:
            out[p] = None
    return out


def _undo_ops(ops, created, root, skipped):
    bot_fields = {}
    new_ch = {(e["file"], e["target"]) for e in ops if e["op"] == "channel" and e["key"] == "create"}
    for e in reversed(ops):
        kind, target, key = e["op"], e["target"], e["key"]
        if kind == "skill":
            ws = _ws_of_file(e["file"])
            catalog = bots.private_skills(ws, root)
            if e["before"] is None:
                catalog.pop(target, None)
            else:
                catalog[target] = e["before"]
            bots._write_private(bots.ws_dir(ws, root) / "skills.json", catalog)
            continue
        if kind == "channel" and key != "create" and (e["file"], target) in new_ch:
            continue
        if (kind == "create" and key == "create") or (target in created and kind != "channel"):
            continue
        if _is_setting(key):
            table, _, scope = key.partition(":")
            config.set_choice(table, e["before"] or "", scope, root)
        elif kind == "update":
            bot_fields.setdefault(target, {})[key] = e["before"]
        elif kind == "switch":
            _set_state(_history_path(root, e["file"]), target, e["before"])
        elif kind == "channel":
            _undo_channel(e, root, skipped)
    for bot, fields in bot_fields.items():
        bot_store.update(bot, fields, root)
    for bot in sorted(created):
        bot_store.delete(bot, root, unused_only=True)


def _undo_channel(e, root, skipped):
    ws, name = _ws_of_file(e["file"]), e["target"][2:]
    rows = rooms._load_topics(ws, root)
    if e["key"] == "create":
        if _channel_used(ws, name, root):
            skipped.append(name)
            return
        rooms._save_topics(ws, root, [r for r in rows if r["name"] != name])
        return
    for r in rows:
        if r["name"] == name:
            r[e["key"]] = e["before"]
    rooms._save_topics(ws, root, rows)
