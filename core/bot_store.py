"""bot_store.py: the owner-side writer for custom bots, overlays of shipped bots, and the change
history. Reads go through bots.load_defs(); nothing here is reachable by a bot.

  team/bots/<id>.md        custom bot (`custom: yes`) or, for a shipped id, an overlay
  team/bots/history.jsonl  one line per applied card: {"card", "at", "ops"}; an op names its bot
                           in "target". Newest last, trimmed to HISTORY_MAX.

`update` returns the stored value of every key it wrote (None when absent), and a None value in
`fields` removes the key, so Undo is one call with the returned dict.
"""
import base64
import errno
import hashlib
import json
import os
import re
import stat
from contextlib import ExitStack, contextmanager
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from core import approvals, bots, browser, datadir, integrations, jobs, memory, paths, skill_loads, workflows
from core.memory import memory_path
from dashboard.engines import config

BODY_MAX = 8000
HISTORY_MAX = 500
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
    """Why `new_id` cannot name a new bot, or None."""
    if not isinstance(new_id, str) or not _ID_RE.fullmatch(new_id):
        return "id: lowercase letters, digits and dashes, at most 32"
    if new_id in defs:
        return f"@{new_id} already exists"
    reserved = bots.RESERVED_NEW_NAMES | set(skill_loads.names()) | (_workflow_names(root) if root else set())
    if new_id in reserved:
        return f"@{new_id} is reserved (a system, skill or workflow name)"
    if root is not None:
        try:
            if bots.has_private_skill(new_id, root):
                return f"@{new_id} is reserved (a private skill name)"
        except (OSError, ValueError):
            return "Cannot verify workspace skill names"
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
                out += _skills_problems(_skill_list(value))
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


def _skills_problems(skills):
    known = set(skill_loads.names())
    return [f"skill {s} does not exist" for s in skills if s not in known]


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
    """Write a new custom bot and return its instance ID. Raise ValueError on invalid input."""
    with _LOCK:
        defs = bots.load_defs(data=root)
        why = id_problem(bot_id, defs, root)
        fields = dict(fields)
        fields.setdefault("reports_to", bots.ROOT_BOT)
        problems = [why] if why else field_problems(bot_id, fields, defs)
        if problems:
            raise ValueError(problems[0])
        instance = uuid4().hex
        fm = {"name": fields.get("name") or bot_id, "custom": "yes", "instance": instance}
        for key in ("icon", "title", "avatar", "reports_to", "default_skill"):
            if fields.get(key):
                fm[key] = fields[key]
        skills = _skill_list(fields.get("skills"))
        if skills:
            fm["skills"] = ",".join(skills)
        bots._atomic_write(_file(root, bot_id), _render(fm, fields.get("body") or ""))
        return instance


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


def delete(bot_id, root, workspaces=(), *, record_owner=False, unused_only=False):
    """Delete a custom bot and its assignments, restoring prior state if cleanup fails.

    The legacy workspaces argument cannot bound deletion; use the actual project directories.
    Undo uses unused_only because its outer rollback does not own the external stores.
    """
    profile = _file(root, bot_id)
    _check_deletion_parents(root, [profile, jobs._path(root)])
    with (_LOCK, config._LOCK, browser.LOCK, integrations.LOCK, approvals.LOCK, memory.locked(jobs._path(root)),
          memory.locked(profile), ExitStack() as locks):
        if not _is_custom(bot_id, root):
            raise ValueError(f"@{bot_id} is not a custom bot")
        defs = bots.load_defs(data=root)
        up = defs[bot_id].reports_to
        children = sorted(b.id for b in defs.values() if b.reports_to == bot_id and b.id != bot_id)
        files = [profile, _history_file(root), config._file(root), bots._instructions_file(root)]
        files.extend(_file(root, child) for child in children)
        folders, memories = {}, []
        projects = Path(root) / "projects"
        _check_deletion_parents(root, [projects / "entry"])
        try:
            on_disk = sorted(p.name for p in projects.iterdir() if p.is_dir())
        except FileNotFoundError:
            on_disk = []
        for ws in dict.fromkeys([bots.HQ, *on_disk]):
            project = None if ws == bots.HQ else ws
            try:
                folder = bots.ws_dir(ws, root)
                scoped = [memory_path(bot_id, project, root)]
                if project:
                    scoped.append(memory_path(bot_id, project, root, shared=True))
            except ValueError:  # a workspace that no longer exists has nothing to clean
                continue
            folders[ws] = folder
            memories.extend(scoped)
            files.extend(folder / name for name in ("state.json", "skills.json", "rooms.json"))
        # "grants" is the shape from before access was per account: a file nobody saved since still has it.
        settings = ((integrations, ("access", "grants")), (browser, ("bots",)))
        files.extend(store._path(root) for store, _ in settings)
        files.extend((jobs._path(root), approvals._path(root)))
        backups = [path.with_suffix(".md.bak") for path in memories]
        _check_deletion_parents(root, [*files, *memories])
        # Consolidation and forget use individual file locks. The profile lock also
        # blocks remember in scopes where the memory directory does not exist yet.
        for path in memories:
            if path.parent.is_dir():
                locks.enter_context(memory.locked(path))
        with _delete_transaction(root, [*files, *memories, *backups]):
            if unused_only and (any(path.exists() and path.stat().st_size for path in memories)
                                or any(path.exists() for path in backups)):
                raise ValueError(f"@{bot_id} has memory. Delete it in Settings, All bots instead.")
            _delete_external_assignments(bot_id, root, settings, unused_only)
            for child in children:
                update(child, {"reports_to": up}, root)
            for ws, folder in folders.items():
                _delete_workspace_assignments(bot_id, root, ws, folder)
            data = _read_delete_object(bots._instructions_file(root))
            kept = {k: v for k, v in data.items() if k.rpartition("/")[2] != bot_id}
            if kept != data:
                bots._write_private(bots._instructions_file(root), kept)
            cfg = _read_delete_object(config._file(root))
            config_changed = False
            for key in ("bots", "access", "models"):
                entries = cfg.get(key, {})
                if not isinstance(entries, dict):
                    raise ValueError(f"invalid engine settings: {key}")
                retained = {k: v for k, v in entries.items() if k.rpartition("/")[2] != bot_id}
                if retained != entries:
                    cfg[key] = retained
                    config_changed = True
            if config_changed:
                config.save(cfg, root)
            _invalidate_skill_undo(bot_id, root)
            for path in (*memories, *backups):
                path.unlink(missing_ok=True)
            profile.unlink(missing_ok=True)
            if record_owner:
                record("owner", [{"op": "delete", "target": bot_id}], root)


def _check_deletion_parents(root, files):
    base = Path(root).absolute()
    real = base.resolve()
    for path in files:
        parent = path.parent.absolute()
        if parent.resolve() != real / parent.relative_to(base):
            raise ValueError(f"linked folder in bot deletion scope: {parent.name}")


def _delete_external_assignments(bot_id, root, settings, unused_only):
    updates = []
    for store, keys in settings:
        path = store._path(root)
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            continue
        changed = False
        for key in keys:
            rows = data.get(key, {}) if isinstance(data, dict) else None
            if not isinstance(rows, dict) or any(not isinstance(row, dict) for row in rows.values()):
                raise ValueError(f"invalid bot assignments in {path.name}")
            for row in rows.values():
                if bot_id in row:
                    del row[bot_id]
                    changed = True
        if changed:
            updates.append((store._save, data))
    data = jobs._read(root, strict=True)
    kept = [row for row in data["jobs"] if row.get("bot") != bot_id]
    removed = {row["id"] for row in data["jobs"] if row.get("bot") == bot_id}
    proposals = [row for row in data["proposals"] if row.get("job_id") not in removed
                 and (not isinstance(row.get("fields"), dict) or row["fields"].get("bot") != bot_id)]
    if kept != data["jobs"] or proposals != data["proposals"]:
        updates.append((jobs._write, {**data, "jobs": kept, "proposals": proposals}))
    cards = approvals._after_bot_delete(root, bot_id, removed)
    if unused_only and (updates or cards is not None):
        raise ValueError(f"@{bot_id} has access settings, jobs or approvals. Delete it in Settings, All bots instead.")
    for save, data in updates:
        save(root, data)
    if cards is not None:
        bots._write_private(approvals._path(root), cards)


def _delete_workspace_assignments(bot_id, root, ws, folder):
    skills = bots.private_skills(ws, root)
    assigned = [s for s in skills.values() if bot_id in s["members"]]
    if assigned:
        for skill in assigned:
            skill["members"] = [m for m in skill["members"] if m != bot_id]
        bots._write_private(folder / "skills.json", skills)
    _drop_state(folder / "state.json", bot_id)
    path = folder / "rooms.json"
    data = _read_delete_object(path)
    rows = data.get("topics", [])
    if not isinstance(rows, list) or any(not isinstance(row, dict) or
            not isinstance(row.get("members") or [], list) for row in rows):
        raise ValueError("invalid room assignments")
    changed = False
    for row in rows:
        members = [m for m in row.get("members") or [] if m != bot_id]
        lead = bots.ROOT_BOT if row.get("lead") == bot_id else row.get("lead")
        if members != (row.get("members") or []) or lead != row.get("lead"):
            row["members"], row["lead"], changed = members, lead, True
    if changed:
        bots._atomic_write(path, json.dumps(data, indent=2) + "\n")


def _delete_journal(root):
    # Snapshots include engine settings and private memory. RUN is outside the data and bot sandboxes.
    key = hashlib.sha256(os.fsencode(root)).hexdigest()
    return paths.RUN / f"bot-delete-{key}.json"


def _check_delete_run(folder):
    mode = folder.lstat().st_mode
    if not stat.S_ISDIR(mode) or stat.S_IMODE(mode) & 0o077:
        raise OSError("Bot deletion needs a private run directory")


def _delete_snapshot(path):
    try:
        mode = path.lstat().st_mode
    except FileNotFoundError:
        return None
    if not stat.S_ISREG(mode):
        raise ValueError(f"invalid bot deletion file: {path.name}")
    return path.read_bytes(), stat.S_IMODE(mode)


def _write_delete_file(path, raw, mode):
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "wb") as f:
        f.write(raw)
        f.flush()
        os.fchmod(f.fileno(), mode)
        os.fsync(f.fileno())


def _replace_delete_file(stage, path, raw, mode):
    try:
        _write_delete_file(stage, raw, mode)
        try:
            os.replace(stage, path)
        except OSError as error:
            if error.errno != errno.EXDEV:
                raise
            # On a separately mounted data volume, do not stage secrets in a readable data folder.
            # The journal stays in place until the replacement survives fsync; replay can retry it.
            path.unlink(missing_ok=True)
            _write_delete_file(path, raw, mode)
    finally:
        stage.unlink(missing_ok=True)


def _sync_delete_files(root, files):
    dirs = {root}
    for path in files:
        if path.exists():
            datadir._fsync_path(path, strict=True)
        for parent in path.parents:
            if parent == root:
                break
            if parent.is_dir():
                dirs.add(parent)
    for folder in sorted(dirs, key=lambda p: len(p.parts), reverse=True):
        datadir._fsync_path(folder, strict=True)


def _restore_delete_files(root, saved, stage):
    # Validate every destination before changing any, including after a restart.
    _check_deletion_parents(root, saved)
    current = {path: _delete_snapshot(path) for path in saved}
    for path, before in reversed(saved.items()):
        if before == current[path]:
            continue
        if before is None:
            path.unlink()
        else:
            _replace_delete_file(stage, path, *before)
    _sync_delete_files(root, saved)


def _clear_delete_journal(journal):
    journal.unlink()
    datadir._fsync_path(journal.parent, strict=True)


def recover_deletions(root):
    """Replay an interrupted deletion before the server starts any readers or writers."""
    root = Path(root).resolve()
    journal = _delete_journal(root)
    try:
        _check_delete_run(journal.parent)
    except FileNotFoundError:
        return
    stage = journal.with_suffix(".tmp")
    stage.unlink(missing_ok=True)
    snap = _delete_snapshot(journal)
    if snap is None:
        return
    raw, mode = snap
    saved = {}
    try:
        record = json.loads(raw)
        if (mode != 0o600 or record["root"] != str(root) or not record["files"]
                or type(record["inode"]) is not int):
            raise ValueError
        for name, before in record["files"].items():
            rel = Path(name)
            if not rel.parts or rel.is_absolute() or ".." in rel.parts or rel.as_posix() != name:
                raise ValueError
            if before is not None:
                file_mode, encoded = before
                if type(file_mode) is not int or not 0 <= file_mode <= 0o7777:
                    raise ValueError
                before = (base64.b64decode(encoded, validate=True), file_mode)
            saved[root / rel] = before
    except (ValueError, TypeError, KeyError, AttributeError):
        raise ValueError("Invalid bot deletion journal; recovery stopped") from None
    if record["inode"] != root.stat().st_ino:
        raise ValueError("Bot deletion recovery stopped: the data directory was replaced")
    _restore_delete_files(root, saved, stage)
    _clear_delete_journal(journal)


@contextmanager
def _delete_transaction(root, files):
    base = Path(os.path.abspath(root))
    root = base.resolve()
    files = [root / Path(os.path.abspath(path)).relative_to(base) for path in files]
    _check_deletion_parents(root, files)
    saved = {path: _delete_snapshot(path) for path in files}
    journal = _delete_journal(root)
    journal.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
    _check_delete_run(journal.parent)
    if journal.exists() or journal.is_symlink():
        raise OSError("An interrupted bot deletion needs recovery; restart the server")
    stage = journal.with_suffix(".tmp")
    record = {"root": str(root), "inode": root.stat().st_ino, "files": {
        path.relative_to(root).as_posix(): None if before is None else
        (before[1], base64.b64encode(before[0]).decode("ascii")) for path, before in saved.items()}}
    _replace_delete_file(stage, journal, json.dumps(record).encode("utf-8"), 0o600)
    datadir._fsync_path(journal.parent, strict=True)
    datadir._fsync_path(journal.parent.parent, strict=True)
    try:
        yield
        _sync_delete_files(root, saved)
    except Exception:
        _restore_delete_files(root, saved, stage)
        _clear_delete_journal(journal)
        raise
    else:
        # The durable journal's removal is the commit point, after the new state is durable.
        _clear_delete_journal(journal)


def _read_delete_object(path):
    """Only missing files are empty; never erase or skip state after a read error."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}
    if not isinstance(data, dict):
        raise ValueError(f"invalid bot deletion data: {path.name}")
    return data


def _drop_state(path, bot_id):
    data = _read_delete_object(path)
    active = data.get("active", {})
    if not isinstance(active, dict):
        raise ValueError("invalid active bot assignments")
    if bot_id in active or data.get("lead") == bot_id:
        active.pop(bot_id, None)
        if data.get("lead") == bot_id:
            data.pop("lead")
            data.setdefault("active", {})[bots.ROOT_BOT] = True
        bots._atomic_write(path, json.dumps(data, indent=2) + "\n")


def duplicate(src, new_id, root):
    """A new custom bot with the source's fields and no skills: the owner's bots win a shared skill, so a
    copy that kept them would take /skill from the original."""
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


def _invalidate_skill_undo(bot_id, root):
    # Skill history stores slugs, not identities. A reused slug cannot inherit old grants.
    path = _history_file(root)
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except FileNotFoundError:
        return
    changed = False
    for i, line in enumerate(lines):
        try:
            row = json.loads(line)
        except ValueError:
            continue
        if not isinstance(row, dict) or row.get("undone") or row.get("skill_undo_invalid"):
            continue
        if any(isinstance(op, dict) and op.get("op") == "skill"
               and any(isinstance(value, dict) and bot_id in (value.get("members") or [])
                       for value in (op.get("before"), op.get("after")))
               for op in row.get("ops") or []):
            row["skill_undo_invalid"] = True
            lines[i] = json.dumps(row)
            changed = True
    if changed:
        bots._atomic_write(path, "\n".join(lines) + "\n")


def mark_undone(card, root):
    """Flag the newest history line of `card` as undone (so an undo runs once)."""
    with _LOCK:
        path = _history_file(root)
        lines = [x for x in path.read_text(encoding="utf-8").splitlines() if x.strip()]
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
