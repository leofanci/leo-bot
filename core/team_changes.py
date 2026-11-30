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
import re
from dataclasses import dataclass
from typing import Callable

from core import bot_store, bots, rooms
from dashboard.engines import config

MAX_OPS = 12
MAX_CREATE = 4
TITLE_MAX = 80
WHY_MAX = 300
NOTICE = "The team change did not hold up: {why}"
FRESH_THREAD = "Start a fresh thread for this change: this one has read outside content."

KINDS = ("create", "update", "access", "switch", "channel")
_BOT_KEYS = ("name", "icon", "title", "reports_to", "skills", "default_skill", "model", "engine", "scope")
_KEYS = {
    "create": _BOT_KEYS + ("instructions",),
    "update": _BOT_KEYS + ("instructions", "instructions+"),
    "access": ("level", "scope"),
    "switch": ("on",),
    "channel": ("lead", "members"),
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

def _engine_problem(engine_id, root):
    from dashboard.engines import registry
    try:
        ok = registry.get(engine_id, root).status().get("ok")
    except Exception:  # EngineRefused, or a provider row that no longer builds
        ok = False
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


def problems(change, proposer, team, ws, outside, access_of: Callable[[str], str], root=None):
    """One line per reason `change` cannot be shown or applied; [] when it holds up. `team`: a
    bots.Team (never changed here); `access_of(bot)`: a bot's level in `ws`; `outside`: the thread
    has read outside content; `root`: the data folder (default bots.ROOT)."""
    root = bots.ROOT if root is None else root
    out = []
    ops = change.ops
    if len(ops) > MAX_OPS:
        out.append(f"at most {MAX_OPS} operations in one block")
    if sum(o.kind == "create" for o in ops) > MAX_CREATE:
        out.append(f"at most {MAX_CREATE} new bots in one block")
    if outside and any(o.kind in ("access", "create") or {"body", "body_append"} & o.fields.keys()
                       for o in ops):
        out.append(FRESH_THREAD)
    defs = {k: dataclasses.replace(b) for k, b in team.bots.items()}
    active = {k: b.active for k, b in defs.items()}
    active[bots.ROOT_BOT] = True
    stored_def = {}
    level = access_of(proposer)
    cap = config.ACCESS.index(level) if level in config.ACCESS else 0
    if any(_writes_ws(o) for o in ops):
        try:
            bots.ws_dir(ws, root)
        except ValueError:
            out.append(f"unknown workspace: {ws}")
    caps = (cap, _every_cap(proposer, cap, root))
    for n, op in enumerate(ops, 1):
        found = _op_problems(op, proposer, defs, active, stored_def, caps, ws, root)
        out += [f"op {n}: {p}" for p in found]
    return out


def _writes_ws(op):
    """Whether the op writes a per-workspace value (so the workspace must exist)."""
    if op.kind in ("switch", "channel", "create"):
        return True
    scoped = "scope" not in op.fields
    return scoped and (op.kind == "access" or bool({"model", "engine"} & op.fields.keys()))


def _every_cap(proposer, here, root):
    """Index of the lowest access level the proposer holds anywhere: this workspace (`here`), its
    machine-wide level and each workspace override. A `scope: every` raise may not pass it."""
    table = config.load(root)["access"]
    levels = [table.get(f"{config.EVERY}/{proposer}", "ask")]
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


def _op_problems(op, proposer, defs, active, stored_def, caps, ws, root):
    why = _rights(op, proposer)
    if why:
        return [why]
    if op.kind == "create":
        return _create(op, defs, active, stored_def, root)
    if op.kind == "channel":
        return _channel(op, defs, active, ws, root)
    if op.target not in defs:
        return [f"@{op.target} is not on the team"]
    if op.kind == "update":
        return _update(op, defs, stored_def, root)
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


def _setting_problems(fields, root):
    out = []
    if "model" in fields and _model_problem(fields["model"]):
        out.append(_model_problem(fields["model"]))
    if "engine" in fields and _engine_problem(fields["engine"], root):
        out.append(_engine_problem(fields["engine"], root))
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


def _create(op, defs, active, stored_def, root):
    why = bot_store.id_problem(op.target, defs, root)
    if why:
        return [why]
    fields = _store_fields(op.fields, None)
    fields.setdefault("reports_to", bots.ROOT_BOT)
    out = bot_store.field_problems(op.target, fields, defs) + _setting_problems(op.fields, root)
    if not out:
        bot = bots.Bot(id=op.target, name=fields.get("name") or op.target, handle=op.target,
                       icon=fields.get("icon") or "●", reports_to=fields["reports_to"], skills=(),
                       default_skill="", custom=True)
        defs[op.target], active[op.target] = bot, True
        _apply_memory(bot, fields)
        stored_def[op.target] = fields.get("default_skill")
    return out


def _update(op, defs, stored_def, root):
    bot = defs[op.target]
    fields = _store_fields(op.fields, bot)
    stored = stored_def[op.target] if op.target in stored_def else bot_store.stored_default(root, op.target)
    out = bot_store.field_problems(op.target, fields, defs, stored) + _setting_problems(op.fields, root)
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
