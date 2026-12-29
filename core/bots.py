"""bots.py — the team: named bots (Slack-style teammates) that own skills.

Definitions are generic roles, tracked in `bots/<id>.md` (frontmatter + job
description). Each workspace (HQ, or one project = one company of the holding)
switches its own bots on/off and keeps its own memory. User data, gitignored:

  team/state.json                   HQ on/off per bot
  team/memory/<bot>.md              HQ memory
  projects/<slug>/team/state.json   that workspace's on/off (smart defaults until set)
  projects/<slug>/team/<bot>.md     that workspace's private memory: the owner's private threads only
  projects/<slug>/team/shared/<bot>.md  its team memory: threads invited people can see
                                    (bots never mix workspaces, and the two never mix)
  team/bot_instructions.json        the owner's standing instructions per bot: "*/bot" for every
                                    workspace, "slug/bot" for one (owner-only: bots never write it)

Several bots may list a skill; each one has exactly one default bot, which answers a bare
/skill. A switched-off bot's skills roll up to its nearest active manager. `cos` is the root
and leads every workspace until the owner picks another lead (`state.json` `lead`); the lead
is always on. An add-on bot
(`addon: yes`: a domain like sales or finance) starts off everywhere and, while off,
its skills stay off every card: only an explicit /skill reaches them, run by `cos`.
"""
import json
import os
import re
import tempfile
import threading
from dataclasses import dataclass, field
from pathlib import Path

from core import paths

ROOT = paths.DATA  # user data; bot definitions ship in paths.CODE
TEAM_LOCK = threading.RLock()  # one team write at a time: bot files, on/off state, channel rows, history
ROOT_BOT = "cos"
CEO = "ceo"  # the user; top of the org chart, not a bot
HQ = "hq"    # the holding's own workspace (CEO office); every other workspace is a project
# Skills on no bot's card that any tagged bot runs for itself (loop templates name their own bot).
SHARED_SKILLS = frozenset({"loop-design"})

_SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9-]*$")
AVATAR_DIR = Path(paths.CODE) / "dashboard" / "vendor" / "avatars"


def avatar_names():
    """The pictures a bot can wear: file stems under dashboard/vendor/avatars."""
    return frozenset(p.stem for p in AVATAR_DIR.glob("*.webp"))
# A trailing hyphen is part of the handle, not a word boundary.
_MENTION_RE = re.compile(r"(?<![\w@/])@([a-z0-9][a-z0-9-]*)(?![\w-])")


@dataclass
class Bot:
    id: str
    name: str
    handle: str
    icon: str
    reports_to: str
    skills: tuple
    default_skill: str
    body: str = ""
    active: bool = True
    covering: list = field(default_factory=list)
    addon: bool = False
    title: str = ""
    avatar: str = ""  # a picture from dashboard/vendor/avatars (its file stem); "" shows the icon
    custom: bool = False  # a full record in the data folder (team/bots/<id>.md with `custom: yes`)
    edited: bool = False  # a shipped bot with an overlay in the data folder
    data_skills: bool = False  # its skills come from the data folder, so they beat a shipped card's
    instance: str = ""  # immutable ID for a custom bot created by bot_store


BOTS_DIR = "team/bots"  # under the data root: custom bots and overlays of shipped bots
# Ids a custom bot never takes (skill and workflow names are checked on top of these).
RESERVED_IDS = frozenset({CEO, HQ, ROOT_BOT, "all", "everyone", "here", "plan", "setup"})
RESERVED_NEW_NAMES = RESERVED_IDS | {"self", "web"}


def _parse(text):
    fm, body = {}, ""
    if text.startswith("---"):
        parts = text.split("---", 2)
        if len(parts) >= 3:
            for line in parts[1].strip().splitlines():
                k, sep, v = line.partition(":")
                if sep:
                    fm[k.strip()] = v.strip()
            body = parts[2].strip()
    return fm, body


def _shipped(f):
    fm, body = _parse(f.read_text(encoding="utf-8"))
    skills = tuple(s.strip() for s in fm.get("skills", "").split(",") if s.strip())
    return Bot(
        id=f.stem,
        name=fm.get("name", f.stem),
        handle=fm.get("handle", f.stem),
        icon=fm.get("icon", "●"),
        reports_to=fm.get("reports_to", CEO),
        skills=skills,
        default_skill=fm.get("default_skill") or (skills[0] if skills else ""),
        body=body,
        addon=fm.get("addon", "").lower() in ("yes", "true"),
        title=fm.get("title", ""),
        avatar=fm.get("avatar", ""),
    )


def _read_data_bot(f):
    """(frontmatter, body) of a data-folder bot file, or None when unreadable or without frontmatter."""
    try:
        text = f.read_text(encoding="utf-8")
    except (OSError, ValueError):
        return None
    if not text.startswith("---") or "\x00" in text or len(text.split("---", 2)) < 3:
        return None
    return _parse(text)


def _known_skills(fm, known):
    return tuple(s for s in (x.strip() for x in fm.get("skills", "").split(",")) if s in known)


def _reserved_ids():
    from core import skill_loads, workflows
    try:
        wf = set(workflows.names())
    except Exception:  # a broken saved workflow never blocks the team
        wf = set()
    return RESERVED_IDS | set(skill_loads.names()) | wf


def load_defs(root=paths.CODE, data=None):
    """{id: Bot}: shipped bots from `root`/bots/*.md (ship with the code), then the owner's data
    folder `data` (default ROOT): team/bots/<id>.md overlays a shipped bot (only the keys present
    replace; a non-empty body replaces the body) or, with `custom: yes`, is a custom bot.
    A bot's handle is always its id."""
    out = {f.stem: _shipped(f) for f in sorted((Path(root) / "bots").glob("*.md"))}
    folder = Path(ROOT if data is None else data) / BOTS_DIR
    files = sorted(folder.glob("*.md")) if folder.is_dir() else []
    reserved = None
    known_skills = None
    for f in files:
        got = _read_data_bot(f)
        if got is None:
            continue
        fm, body = got
        if f.stem in out:
            b = out[f.stem]
            b.edited = True
            if "name" in fm:
                b.name = fm["name"] or b.name
            for key in ("icon", "reports_to", "title", "avatar"):
                if fm.get(key):
                    setattr(b, key, fm[key])
            if "addon" in fm:
                b.addon = fm["addon"].lower() in ("yes", "true")
            if "skills" in fm:
                if known_skills is None:
                    from core import skill_loads
                    known_skills = set(skill_loads.names())
                b.skills = _known_skills(fm, known_skills)
                b.data_skills = bool(b.skills)
                if b.default_skill not in b.skills:
                    b.default_skill = b.skills[0] if b.skills else ""
            if fm.get("default_skill") in b.skills:
                b.default_skill = fm["default_skill"]
            if body:
                b.body = body
            continue
        if fm.get("custom", "").lower() not in ("yes", "true") or not _SLUG_RE.fullmatch(f.stem):
            continue
        reserved = _reserved_ids() if reserved is None else reserved
        if f.stem in reserved:
            continue
        if known_skills is None:
            from core import skill_loads
            known_skills = set(skill_loads.names())
        skills = _known_skills(fm, known_skills)
        out[f.stem] = Bot(
            id=f.stem, name=fm.get("name") or f.stem, handle=f.stem, icon=fm.get("icon") or "●",
            reports_to=fm.get("reports_to") or CEO, skills=skills,
            default_skill=fm.get("default_skill") if fm.get("default_skill") in skills
            else (skills[0] if skills else ""),
            body=body, addon=fm.get("addon", "").lower() in ("yes", "true"),
            title=fm.get("title", ""), avatar=fm.get("avatar", ""), custom=True, data_skills=bool(skills),
            instance=fm.get("instance", ""),
        )
    return out


def shipped_defs(root=paths.CODE):
    """{id: Bot} of the shipped bots only: no overlays, no custom bots."""
    return {f.stem: _shipped(f) for f in sorted((Path(root) / "bots").glob("*.md"))}


def _holders(defs):
    """{skill: bot id} the bot that holds each skill before roll-up: data bots first (lowest id
    wins a clash), then shipped cards for skills still free."""
    held = {}
    for pool in (sorted(b.id for b in defs.values() if b.data_skills),
                 sorted(b.id for b in defs.values() if not b.data_skills)):
        for bid in pool:
            for s in defs[bid].skills:
                held.setdefault(s, bid)
    return held


def skill_clashes(defs):
    """One line per skill two data bots both list; the lowest id wins."""
    by = {}
    for b in defs.values():
        if b.data_skills:
            for s in b.skills:
                by.setdefault(s, []).append(b.id)
    return [f"/{s} shared by {', '.join('@' + i for i in sorted(ids))}: @{min(ids)} is the default"
            for s, ids in sorted(by.items()) if len(ids) > 1]


def ws_dir(ws=HQ, root=ROOT):
    """Folder holding a workspace's team state (HQ, or an existing project)."""
    root = Path(root)
    if not ws or ws == HQ:
        return root / "team"
    if not _SLUG_RE.fullmatch(ws):  # one path segment: no "/", "..", or newline
        raise ValueError(f"unknown workspace: {ws}")
    project = paths.inside(root / "projects", ws)
    if not project.is_dir():
        raise ValueError(f"unknown workspace: {ws}")
    return project / "team"


def default_active(project=None):
    """Smart starting team for a workspace; the user can switch any bot later.
    HQ: Chief of Staff only. Venture: product + go-to-market team (Social if it
    has profiles). Brand: content team. CTO only when an app folder is linked."""
    if project is None:
        return {ROOT_BOT}
    if (project.get("kind") or "venture") == "brand":
        on = {ROOT_BOT, "social", "cmo"}
    else:
        on = {ROOT_BOT, "product", "cmo", "gtm", "research"}
        if project.get("profiles"):
            on.add("social")
    if project.get("folders"):
        on.add("cto")
    return on


def _settings(root, ws):
    try:
        data = json.loads((ws_dir(ws, root) / "state.json").read_text())
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def load_state(root=ROOT, ws=HQ, project=None, *, settings=None, defs=None):
    """{bot_id: on} for a workspace: saved choices over the smart defaults."""
    data = _settings(root, ws) if settings is None else settings
    defaults = {ROOT_BOT} if data.get("templates") else default_active(project)
    state = {b: b in defaults for b in (defs if defs is not None else load_defs(data=root))}
    saved = data.get("active")
    if isinstance(saved, dict):
        state.update({k: bool(v) for k, v in saved.items() if k in state})
    return state


def _atomic_write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, suffix=".tmp")
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(text)
    os.replace(tmp, path)


def set_lead(bot_id, root, ws, project):
    if not ws or ws == HQ:
        raise ValueError("Leo leads HQ")
    with TEAM_LOCK:
        current = team(root, ws, project)
        if not current.get(bot_id) or not current.bots[bot_id].active:
            raise ValueError("Choose an active project bot")
        data = _settings(root, ws)
        data["lead"] = bot_id
        _write_private(ws_dir(ws, root) / "state.json", data)


def set_active(bot_id, active, root=ROOT, ws=HQ, project=None):
    with TEAM_LOCK:
        current = team(root, ws, project)
        if bot_id not in current.bots:
            raise ValueError(f"unknown bot: {bot_id}")
        if bot_id == current.lead and not active:
            raise ValueError("Leo leads HQ" if ws == HQ else "Choose a different lead first")
        data = _settings(root, ws)
        data["active"] = {b.id: b.active for b in current.bots.values()}
        data["active"][bot_id] = bool(active)
        _write_private(ws_dir(ws, root) / "state.json", data)
    return team(root, ws, project)


class Team:
    def __init__(self, defs, state, *, lead=ROOT_BOT, templates=False):
        self.ws = HQ
        self.recommended = set()
        self.private_skills = {}
        self.lead = lead if isinstance(lead, str) and lead in defs and state.get(lead) else ROOT_BOT
        self.bots = defs
        for b in defs.values():
            b.active = b.id == self.lead or state.get(b.id, True)
            if not b.active and (templates or b.custom or b.id == ROOT_BOT):
                b.addon = True
        self._owner = {}
        self._held = _holders(defs)
        for b in defs.values():
            if b.active:
                for skill in b.skills:
                    if not defs[self._held[skill]].active:
                        self._held[skill] = b.id
        for s, bid in self._held.items():
            b = defs[bid]
            if b.addon and not b.active:  # off add-on: no menu carries its skills (owner() → cos)
                continue
            self._owner[s] = self._roll_up(bid)
        for b in defs.values():
            b.covering = []
        for b in defs.values():
            if not b.active and not b.addon and self._own(b):
                manager = self.get(self._roll_up(b.id))
                if manager:
                    manager.covering.append(b.id)

    def _own(self, b):
        """The skills on b's card that b actually holds (a data bot may have taken some)."""
        return [s for s in b.skills if self._held.get(s) == b.id]

    def manager(self, bot_id):
        b = self.bots.get(bot_id)
        if not b or bot_id == ROOT_BOT:
            return None
        up = b.reports_to
        return up if up in self.bots else ROOT_BOT

    def _roll_up(self, bot_id):
        seen = set()
        while bot_id and bot_id not in seen:
            seen.add(bot_id)
            b = self.bots.get(bot_id)
            if b and b.active:
                return bot_id
            bot_id = self.manager(bot_id)
        return self.lead

    def get(self, bot_id):
        return self.bots.get(bot_id)

    def resolve(self, bot_id):
        """Active bot standing in for `bot_id` (itself, or its nearest active manager)."""
        return self._roll_up(bot_id)

    def owner(self, skill):
        """Active bot that answers for this skill (unknown skills → cos)."""
        return self._owner.get(skill, self.lead)

    def hidden_skills(self):
        """Skills of switched-off add-on bots: on no card, matched by no wording."""
        return frozenset(s for b in self.bots.values() if b.addon and not b.active for s in self._own(b))

    def skills_of(self, bot_id):
        """Effective skills: own first, then those covered for switched-off reports."""
        b = self.bots.get(bot_id)
        if not b or not b.active:
            return []
        own = list(b.skills)
        extra = [s for s, o in self._owner.items() if o == bot_id and s not in own]
        return own + extra

    def mentioned(self, text):
        """First active bot @handle in the message, else None."""
        handles = {b.handle: b.id for b in self.bots.values() if b.active}
        for h in _MENTION_RE.findall((text or "").lower()):
            if h in handles:
                return handles[h]
        return None

    def mentioned_all(self, text):
        """Every active bot @handle in the message, in order, once each."""
        handles = {b.handle: b.id for b in self.bots.values() if b.active}
        return list(dict.fromkeys(handles[h] for h in _MENTION_RE.findall((text or "").lower())
                                  if h in handles))

    def roster_line(self, bot_id):
        b = self.bots[bot_id]
        return f"@{b.handle} {b.name}: {', '.join(self.skills_of(bot_id))}"

    def to_api(self):
        pics = avatar_names()
        return [{
            "id": b.id, "name": b.name, "handle": b.handle, "icon": b.icon,
            "reports_to": b.reports_to, "manager": b.reports_to,
            "active": b.active, "locked": b.id == ROOT_BOT,
            "skills": list(b.skills), "effective_skills": self.skills_of(b.id),
            "covering": b.covering, "default_skill": b.default_skill,
            "about": b.title or b.body.split("\n", 1)[0],
            "title": b.title, "avatar": b.avatar if b.avatar in pics else "", "custom": b.custom, "edited": b.edited,
            "recommended": b.id in getattr(self, "recommended", ()),
        } for b in self.ordered()]

    def ordered(self):
        """Org-chart order: depth first from the CEO, siblings by name."""
        out, seen = [], set()

        def walk(parent):
            kids = sorted((b for b in self.bots.values()
                           if b.id not in seen
                           and (b.reports_to == parent
                                or (parent == CEO and b.reports_to not in self.bots))),
                          key=lambda b: (b.id != ROOT_BOT, b.name))
            for b in kids:
                seen.add(b.id)
                out.append(b)
                walk(b.id)

        walk(CEO)
        out += [b for b in self.bots.values() if b.id not in seen]
        return out


def private_skills(ws, root):
    path = ws_dir(ws, root) / "skills.json"
    if path.is_symlink() or path.parent.is_symlink():
        raise ValueError("invalid workspace skill path")
    try:
        skills = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}
    if not isinstance(skills, dict) or not all(
            isinstance(s, dict) and isinstance(s.get("body"), str)
            and isinstance(s.get("members"), list) and all(isinstance(m, str) for m in s["members"])
            for s in skills.values()):
        raise ValueError("invalid workspace skills")
    return skills


def has_private_skill(name, root):
    if name in private_skills(HQ, root):
        return True
    projects = Path(root) / "projects"
    if not projects.is_dir():
        return False
    return any(name in private_skills(p.name, root) for p in projects.iterdir()
               if _SLUG_RE.fullmatch(p.name) and not p.is_symlink() and p.is_dir())


def team(root=ROOT, ws=HQ, project=None):
    """One workspace's team: on/off read from data `root` (smart defaults
    from the `project` record until the user changes them)."""
    settings = _settings(root, ws)
    defs = load_defs(data=root)
    state = load_state(root, ws, project, settings=settings, defs=defs)
    t = Team(defs, state, lead=settings.get("lead") if ws != HQ else ROOT_BOT,
             templates=bool(settings.get("templates")))
    t.ws = ws or HQ
    try:
        t.private_skills = private_skills(t.ws, root)
    except (OSError, ValueError):
        pass  # Never fall back to another workspace's skills.
    t.recommended = {t.lead} if settings.get("templates") else default_active(project)
    return t


# ---- the owner's standing instructions per bot ---------------------------- #
INSTRUCTIONS_MAX = 2000
EVERY = "*"  # "*/cmo": the CMO's instructions in every workspace


def _instructions_file(root):
    return Path(root) / "team" / "bot_instructions.json"


def load_instructions(root=ROOT):
    """{"*/bot" | "slug/bot": text}, rows of the wrong shape dropped."""
    try:
        data = json.loads(_instructions_file(root).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    if not isinstance(data, dict):
        return {}
    return {k: v for k, v in data.items() if isinstance(k, str) and isinstance(v, str) and v.strip()}


def instructions(ws, bot_id, root=ROOT):
    """(every workspace, this workspace): the owner's two texts for a bot, "" when unset."""
    data = load_instructions(root)
    here = data.get(f"{ws or HQ}/{bot_id}", "") if ws != EVERY else ""
    return data.get(f"{EVERY}/{bot_id}", ""), here


def set_instructions(scope, text, root=ROOT):
    """Save one scope's text ("" clears it). `scope` = "*/bot" or "slug/bot"; the caller checks
    the workspace exists."""
    ws, sep, bot_id = str(scope or "").partition("/")
    if not sep or bot_id not in load_defs(data=root) or not (ws == EVERY or _SLUG_RE.fullmatch(ws)):
        raise ValueError("unknown workspace or bot")
    text = str(text or "").replace("\r\n", "\n").strip()
    if len(text) > INSTRUCTIONS_MAX:
        raise ValueError(f"instructions: at most {INSTRUCTIONS_MAX} characters")
    data = load_instructions(root)
    if text:
        data[scope] = text
    else:
        data.pop(scope, None)
    _write_private(_instructions_file(root), data)
    return text


def forget_instructions(ws, root=ROOT):
    """A deleted workspace: its bots' instructions go too."""
    data = load_instructions(root)
    kept = {k: v for k, v in data.items() if not k.startswith(f"{ws}/")}
    if kept != data:
        _write_private(_instructions_file(root), kept)


def _write_private(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, suffix=".tmp")  # mkstemp is 0600
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=1)
    os.replace(tmp, path)


# Memory lives in core/memory.py; these names stay importable from here.
from core.memory import forget, memory_path, read_memory, remember  # noqa: E402,F401
from core.memory import LINE_MAX as MEMORY_LINE_MAX  # noqa: E402,F401
from core.memory import MAX_ENTRIES as MEMORY_MAX_LINES  # noqa: E402,F401
from core.memory import TAIL_LINES as MEMORY_TAIL_LINES  # noqa: E402,F401
