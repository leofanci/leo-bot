"""bot_store.py: the owner-side writer for custom bots, overlays of shipped bots, and the change
history. Reads go through bots.load_defs(); nothing here is reachable by a bot.

  team/bots/<id>.md        custom bot (`custom: yes`) or, for a shipped id, an overlay
  team/bots/history.jsonl  one line per applied card: {"card", "at", "ops"}; an op names its bot
                           in "target". Newest last, trimmed to HISTORY_MAX.

`update` returns the stored value of every key it wrote (None when absent), and a None value in
`fields` removes the key, so Undo is one call with the returned dict.
"""
import json
import os
import re
from datetime import datetime, timezone
from pathlib import Path

from core import bots, paths, skill_loads, workflows
from core.memory import memory_path
from dashboard.engines import config

BODY_MAX = 8000
HISTORY_MAX = 500
RESERVED_IDS = bots.RESERVED_IDS
FIELDS = ("name", "icon", "title", "avatar", "body", "reports_to", "skills", "default_skill")
_LINE_MAX = {"name": 60, "icon": 8, "title": 160}
_ID_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,31}$")
_LOCK = bots.TEAM_LOCK


def _dir(root):
    return Path(root) / bots.BOTS_DIR


def _file(root, bot_id):
    """`root`'s file for `bot_id`. Refused (ValueError) when `bot_id` isn't a bare id or the
    result would land outside the bots dir: defense in depth against a path-traversal id reaching
    here before (or instead of) an id/membership check."""
    if not isinstance(bot_id, str) or not _ID_RE.fullmatch(bot_id):
        raise ValueError(f"invalid bot id: {bot_id}")
    base = os.path.abspath(str(_dir(root)))
    full = os.path.abspath(os.path.join(base, f"{bot_id}.md"))
    if not full.startswith(base + os.sep):
        raise ValueError(f"invalid bot id: {bot_id}")
    return Path(full)


def _history_file(root):
    return _dir(root) / "history.jsonl"


def _shipped_ids():
    return {f.stem for f in (Path(paths.CODE) / "bots").glob("*.md")}


def _csv(value):
    return ",".join(value) if isinstance(value, (list, tuple)) else str(value or "")


def _skill_list(value):
    if isinstance(value, str):
        value = value.split(",")
    elif not isinstance(value, (list, tuple)):
        value = []
    return [str(s).strip() for s in value if str(s).strip()]


def _workflow_names(root):
    """Names of the saved workflow templates under `root` (shipped workflows are skill folders,
    already covered by the skill names)."""
    folder = Path(root) / "team" / "workflows"
    return {f.stem for f in folder.glob("*.md")} if folder.is_dir() else set()


def id_problem(new_id, defs, root=None):
    """Why `new_id` cannot name a new bot, or None. `root`: the data folder whose saved workflow
    names are reserved too."""
    if not isinstance(new_id, str) or not _ID_RE.fullmatch(new_id):
        return "id: lowercase letters, digits and dashes, at most 32"
    if new_id in defs:
        return f"@{new_id} already exists"
    reserved = RESERVED_IDS | set(skill_loads.names()) | (_workflow_names(root) if root else set())
    if new_id in reserved:
        return f"@{new_id} is reserved (a system, skill or workflow name)"
    return None


def field_problems(bot_id, fields, defs, stored_default=None):
    """One line per problem with `fields` (a subset of FIELDS) written to `bot_id`; [] when fine.
    A None value (restore: remove the key) is never a problem. `stored_default`: see _default_problems."""
    out = []
    for key, value in fields.items():
        if key not in FIELDS:
            out.append(f"unknown field: {key}")
            continue
        if value is None:
            continue
        if key in _LINE_MAX:
            if not isinstance(value, str) or "\n" in value or "\r" in value:
                out.append(f"{key}: one line of text")
            elif len(value) > _LINE_MAX[key]:
                out.append(f"{key}: at most {_LINE_MAX[key]} characters")
            elif key == "name" and not value.strip():
                out.append("name: required")
        elif key == "body":
            if not isinstance(value, str):
                out.append("body: text")
            elif len(value) > BODY_MAX:
                out.append(f"role text: at most {BODY_MAX} characters")
        elif key == "reports_to":
            out += _reports_problems(bot_id, value, defs) if isinstance(value, str) \
                else ["reports to: a bot id"]
        elif key == "skills":
            if isinstance(value, str) or (isinstance(value, (list, tuple))
                                          and all(isinstance(x, str) for x in value)):
                out += _skills_problems(bot_id, _skill_list(value), defs)
            else:
                out.append("skills: a list of skill names")
        elif key == "avatar":
            if not isinstance(value, str) or (value and value not in bots.avatar_names()):
                out.append("avatar: not one of the pictures")
        elif key == "default_skill" and not isinstance(value, str):
            out.append("default skill: a skill name")
    out += _default_problems(bot_id, fields, defs, stored_default)
    return out


def _default_problems(bot_id, fields, defs, stored_default):
    """The default skill that holds after the write must be one of the skills that hold after it.
    `stored_default`: the default_skill line already in the bot's file, which stays when `fields`
    does not touch it (an implicit default follows the skills by itself)."""
    skills_in = fields.get("skills", ...)
    if skills_in is None or (skills_in is ... and "default_skill" not in fields):
        return []
    if skills_in is ...:
        skills = list(defs[bot_id].skills) if bot_id in defs else []
    elif isinstance(skills_in, str) or (isinstance(skills_in, (list, tuple))
                                        and all(isinstance(x, str) for x in skills_in)):
        skills = _skill_list(skills_in)
    else:
        return []
    default = fields["default_skill"] if "default_skill" in fields else stored_default
    if default and isinstance(default, str) and default not in skills:
        return [f"default skill {default} is not one of the bot's skills: change it too"]
    return []


def _reports_problems(bot_id, value, defs):
    if bot_id == bots.ROOT_BOT:
        return [] if value == bots.CEO else ["@cos always reports to the CEO"]
    if value != bots.CEO and value not in defs:
        return [f"reports to: @{value} is not on the team"]
    if value == bot_id:
        return ["a bot cannot report to itself"]
    seen, cur = set(), value
    while cur in defs and cur not in seen:
        if cur == bot_id:
            return [f"reports to: @{value} already reports up to @{bot_id} (a loop)"]
        seen.add(cur)
        cur = defs[cur].reports_to
    return []


def _skills_problems(bot_id, skills, defs):
    known, out = set(skill_loads.names()), []
    for s in skills:
        if s not in known:
            out.append(f"skill {s} does not exist")
            continue
        for b in defs.values():
            if b.id != bot_id and b.data_skills and s in b.skills:
                out.append(f"skill {s} already belongs to @{b.id} (one owner per skill)")
    return out


def _read(path):
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, ValueError):
        return None
    return bots._parse(text) if text.startswith("---") else None


def stored_default(root, bot_id):
    """The `default_skill` line in the bot's own file under `root`, or None."""
    got = _read(_file(root, bot_id))
    return got[0].get("default_skill") if got else None


def _render(fm, body):
    lines = [f"{k}: {v}" for k, v in fm.items()]
    return "---\n" + "\n".join(lines) + ("\n" if lines else "") + "---\n" + (body.strip() + "\n" if body.strip() else "")


def _store(value):
    return _csv(value) if isinstance(value, (list, tuple)) else value


def create(bot_id, fields, root):
    """Write a new custom bot. ValueError with the first problem when it does not hold up."""
    with _LOCK:
        defs = bots.load_defs(data=root)
        why = id_problem(bot_id, defs, root)
        fields = dict(fields)
        fields.setdefault("reports_to", bots.ROOT_BOT)
        problems = [why] if why else field_problems(bot_id, fields, defs)
        if problems:
            raise ValueError(problems[0])
        fm = {"name": fields.get("name") or bot_id, "custom": "yes"}
        for key in ("icon", "title", "avatar", "reports_to", "default_skill"):
            if fields.get(key):
                fm[key] = fields[key]
        skills = _skill_list(fields.get("skills"))
        if skills:
            fm["skills"] = ",".join(skills)
        bots._atomic_write(_file(root, bot_id), _render(fm, fields.get("body") or ""))


def update(bot_id, fields, root):
    """Change a bot: a shipped bot gets an overlay holding only the changed keys, a custom bot is
    rewritten in full. Returns {key: stored value before, or None}; a None value removes the key."""
    with _LOCK:
        defs = bots.load_defs(data=root)
        if bot_id not in defs:
            raise ValueError(f"unknown bot: @{bot_id}")
        path = _file(root, bot_id)
        fm, body = _read(path) or ({}, "")
        problems = field_problems(bot_id, fields, defs, fm.get("default_skill"))
        if problems:
            raise ValueError(problems[0])
        before, had_body = {}, bool(body)
        for key, value in fields.items():
            if key == "body":
                before[key] = body if had_body else None
                body = value or ""
                continue
            before[key] = fm.get(key)
            if value is None:
                fm.pop(key, None)
            else:
                fm[key] = _store(value)
        if defs[bot_id].custom:
            fm["custom"] = "yes"
        else:
            fm.pop("custom", None)
        if not defs[bot_id].custom and not [k for k in fm] and not body.strip():
            path.unlink(missing_ok=True)
        else:
            bots._atomic_write(path, _render(fm, body))
        return before


def reset(bot_id, root):
    """Shipped bot: drop its overlay so the shipped values show again."""
    if bot_id not in _shipped_ids():
        raise ValueError(f"@{bot_id} is not a shipped bot")
    with _LOCK:
        _file(root, bot_id).unlink(missing_ok=True)


def _is_custom(bot_id, root):
    got = _read(_file(root, bot_id))
    return bot_id not in _shipped_ids() and got is not None and got[0].get("custom", "").lower() in ("yes", "true")


def delete(bot_id, root, workspaces):
    """Delete a custom bot and its per-workspace state: memory, standing instructions, engine,
    access and model picks, on/off state, and topic-channel membership (a channel it led goes to cos)."""
    from core import rooms
    with _LOCK:
        if not _is_custom(bot_id, root):
            raise ValueError(f"@{bot_id} is not a custom bot")
        defs = bots.load_defs(data=root)
        up = defs[bot_id].reports_to
        for child in sorted(b.id for b in defs.values() if b.reports_to == bot_id and b.id != bot_id):
            update(child, {"reports_to": up}, root)  # so a new bot reusing the id never re-adopts them
        for ws in dict.fromkeys([bots.HQ, *(workspaces or [])]):
            project = None if not ws or ws == bots.HQ else ws
            try:
                memory_path(bot_id, project, root).unlink(missing_ok=True)
                if project:
                    memory_path(bot_id, project, root, shared=True).unlink(missing_ok=True)
                folder = bots.ws_dir(ws or bots.HQ, root)
            except ValueError:  # a workspace that no longer exists has nothing to clean
                continue
            _drop_state(folder / "state.json", bot_id)
            rows = rooms._load_topics(ws or bots.HQ, root)
            changed = False
            for r in rows:
                members = [m for m in r.get("members") or [] if m != bot_id]
                lead = bots.ROOT_BOT if r.get("lead") == bot_id else r.get("lead")
                if members != (r.get("members") or []) or lead != r.get("lead"):
                    r["members"], r["lead"], changed = members, lead, True
            if changed:
                rooms._save_topics(ws or bots.HQ, root, rows)
        data = bots.load_instructions(root)
        kept = {k: v for k, v in data.items() if k.rpartition("/")[2] != bot_id}
        if kept != data:
            bots._write_private(bots._instructions_file(root), kept)
        with config._LOCK:
            cfg = config.load(root)
            for key in ("bots", "access", "models"):
                cfg[key] = {k: v for k, v in cfg[key].items() if k.rpartition("/")[2] != bot_id}
            config.save(cfg, root)
        _file(root, bot_id).unlink(missing_ok=True)  # last: a failure above leaves the bot in place


def _drop_state(path, bot_id):
    try:
        data = json.loads(path.read_text())
    except (OSError, ValueError):
        return
    active = data.get("active") if isinstance(data, dict) else None
    if isinstance(active, dict) and bot_id in active:
        active.pop(bot_id)
        bots._atomic_write(path, json.dumps(data, indent=2) + "\n")


def duplicate(src, new_id, root):
    """A new custom bot with the source's fields and no skills (one owner per skill)."""
    defs = bots.load_defs(data=root)
    if src not in defs:
        raise ValueError(f"unknown bot: @{src}")
    b = defs[src]
    fields = {"name": b.name, "icon": b.icon, "title": b.title, "avatar": b.avatar, "reports_to": b.reports_to,
              "body": b.body, "skills": []}
    if src == bots.ROOT_BOT:
        fields["reports_to"] = bots.ROOT_BOT
    create(new_id, fields, root)


def record(card, ops, root):
    """Append one applied card to the history, keeping the newest HISTORY_MAX lines."""
    row = json.dumps({"card": card, "at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                      "ops": ops})
    with _LOCK:
        path = _history_file(root)
        try:
            lines = path.read_text(encoding="utf-8").splitlines()
        except OSError:
            lines = []
        lines = [x for x in lines if x.strip()] + [row]
        bots._atomic_write(path, "\n".join(lines[-HISTORY_MAX:]) + "\n")


def mark_undone(card, root):
    """Flag the newest history line of `card` as undone (so an undo runs once)."""
    with _LOCK:
        path = _history_file(root)
        try:
            lines = [x for x in path.read_text(encoding="utf-8").splitlines() if x.strip()]
        except OSError:
            return
        for i in range(len(lines) - 1, -1, -1):
            try:
                row = json.loads(lines[i])
            except ValueError:
                continue
            if isinstance(row, dict) and row.get("card") == card:
                row["undone"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
                lines[i] = json.dumps(row)
                break
        bots._atomic_write(path, "\n".join(lines) + "\n")


def history(root, bot_id=None):
    """Applied cards, oldest first; with `bot_id`, only those with an op whose target is that bot."""
    try:
        lines = _history_file(root).read_text(encoding="utf-8").splitlines()
    except OSError:
        return []
    out = []
    for line in lines:
        try:
            row = json.loads(line)
        except ValueError:
            continue
        if not isinstance(row, dict):
            continue
        if bot_id is None or any(isinstance(o, dict) and o.get("target") == bot_id
                                 for o in row.get("ops") or []):
            out.append(row)
    return out


def templates_broken_by_move(skill, old_owner, root):
    """Saved workflow templates (under `root`) with a step that gives `skill` to `old_owner`:
    those steps fail their check once the skill moves to another bot."""
    folder = Path(root) / "team" / "workflows"
    out = []
    for f in sorted(folder.glob("*.md")) if folder.is_dir() else []:
        try:
            wf = workflows.parse(f.read_text(encoding="utf-8"), f.stem, need_skill=False)
        except (OSError, ValueError):
            continue
        if any(s.skill == skill and s.bot == old_owner for s in wf.steps):
            out.append(f.stem)
    return out
