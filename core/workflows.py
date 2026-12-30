"""Workflows: a skill file with `kind: workflow` whose `## Steps` list names, per step, the skill,
the bot, the output, the gate, an optional checker bot and up to 3 bots consulted in order. The server (dashboard/workflow_turns.py)
runs one step per chat turn in the owner's private thread; this module holds the template parser,
the per-thread run record and the pure state machine that decides what comes after each turn.

Step line (one numbered line per step, fields split by `|`, keys case-insensitive):
    1. skill: problem-validation | bot: product | output: problem verdict | gate: no | checker: research
    2. skill: launch-plan | bot: gtm | output: the plan | gate: approval | checker: product | consult: research, cmo
    3. skill: launch-plan | bot: gtm | output: the plan | gate: approval | checker: product | team: yes | debate: 2

`team: yes`: the step's bot picks its own consultants (a `consult:` list is then only a hint).
`debate: N` (0 to 2): rounds in which the consultants agree with the revised output or object.
"""
import json
import os
import re
import time
from dataclasses import dataclass
from pathlib import Path

from core import bots, general, paths, skill_loads

MAX_STEPS = 12
MAX_CONSULTS = 3
MAX_DEBATE = 2
IDLE_SECONDS = 1800  # a running run with no step for this long reads as paused
MODES = ("approval", "auto", "report")  # a run a scheduled job started takes the job's mode (core/jobs.py)
_STEPS_RE = re.compile(r"^##\s+Steps\s*$", re.M)
_STEP_LINE_RE = re.compile(r"^\s*\d+\.\s+(.*)$")
_NAME_RE = re.compile(r"^[a-z0-9][a-z0-9-]*$")
SAVED_DIR = paths.DATA / "team" / "workflows"  # templates saved from a plan; never skills/ (updates replace it)
RESERVED = frozenset({"plan", "setup"})  # /plan asks a bot for a plan, /setup for its setup questions


@dataclass(frozen=True)
class Step:
    skill: str
    bot: str
    output: str
    gate: bool          # True: the step ends in one APPROVAL: line (a card)
    checker: str | None
    consult: tuple = ()  # bots that advise on the draft, in order, before the maker revises
    team: bool = False   # the step's bot picks its consultants itself; `consult` is then a hint
    debate: int = 0      # rounds in which consultants AGREE or OBJECT to the revised output
    fixed_checker: bool = False  # a drafted plan named the maker as its own checker: corrected
    lean: str = ""      # a drafted plan's step trimmed to save turns (core/plans.py): how, for the card
    fixed_consult: str = ""  # a drafted plan's consult named the maker or checker: dropped, for the card


@dataclass(frozen=True)
class Workflow:
    name: str
    description: str
    steps: tuple
    body: str           # the file body without the steps list
    plan: bool = False  # drafted by a bot in a reply: its steps live in the run record, never in a file
    lines: tuple = ()   # the raw step lines, without the `N. ` prefix


def _inside(base, *parts):
    """base/parts as a Path, or None when the result would leave `base`."""
    base = os.path.normpath(str(base))
    full = os.path.normpath(os.path.join(base, *parts))
    return Path(full) if full.startswith(base + os.sep) else None


def _is_workflow_file(name):
    """(text, need_skill) of the workflow file called `name`, or None. A shipped skills/ folder of
    that name always wins (workflow or not); otherwise a template saved in the data folder, whose
    steps may leave out `skill:`."""
    from dashboard import fileops  # same frontmatter parser as skills
    if not isinstance(name, str) or not _NAME_RE.match(name) or name in RESERVED:
        return None
    shipped = _inside(skill_loads.SKILLS_DIR, name, "SKILL.md")
    if shipped is not None and shipped.exists():
        f, need_skill = shipped, True
    else:
        f, need_skill = _inside(SAVED_DIR, f"{name}.md"), False
    if f is None or not f.is_file():
        return None
    try:
        text = f.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return None
    fm, _ = fileops._parse_frontmatter(text)
    return (text, need_skill) if str(fm.get("kind", "")).strip().lower() == "workflow" else None


NO_CHECKER = ("none", "no", "-", "n/a")


def _parse_step(n, line, need_skill=True, fix_self_checker=None):
    fields = {}
    for part in line.split("|"):
        k, sep, v = part.partition(":")
        if sep:
            fields[k.strip().lower()] = v.strip()
    for key in ("skill", "bot", "output") if need_skill else ("bot", "output"):
        if not fields.get(key):
            raise ValueError(f"step {n} has no {key}")
    gate = fields.get("gate", "no").lower()
    if gate not in ("no", "approval"):
        raise ValueError(f"step {n}: gate must be no or approval")
    skill, bot = (fields.get("skill") or "").lower().lstrip("/"), fields["bot"].lower().lstrip("@")
    if not skill:
        pass  # a drafted plan's step may run from the bot's own instructions
    elif skill not in skill_loads.names():
        raise ValueError(f"step {n}: unknown skill {skill}")
    if _is_workflow_file(skill) is not None:
        raise ValueError(f"step {n}: {skill} is a workflow, not a skill")
    from core import loop_templates
    if skill and loop_templates.load(skill):
        raise ValueError(f"step {n}: {skill} is a loop, not a skill")
    checker = (fields.get("checker") or "").lower().lstrip("@") or None
    if checker in NO_CHECKER:  # a drafted plan's way of saying nobody checks this step
        checker = None
    fixed = False
    if checker == bot:
        if fix_self_checker is None:
            raise ValueError(f"step {n}: the checker must be a different bot from the maker")
        checker, fixed = fix_self_checker(bot), True
        checker = None if checker in (None, "", bot) else checker
    consult = tuple(c.strip().lower().lstrip("@") for c in fields.get("consult", "").split(","))
    consult = () if consult == ("",) or (len(consult) == 1 and consult[0] in NO_CHECKER) else consult
    if any(not c for c in consult):
        raise ValueError(f"step {n}: consult names an empty bot")
    if len(consult) > MAX_CONSULTS:
        raise ValueError(f"step {n}: consult names more than {MAX_CONSULTS} bots")
    if len(set(consult)) != len(consult):
        raise ValueError(f"step {n}: consult names a bot twice")
    if fixed and checker in consult:  # a consultant never also checks the step it advised on
        checker = None
    team = fields.get("team", "no").lower()
    if team not in ("yes", "no"):
        raise ValueError(f"step {n}: team must be yes or no")
    debate = fields.get("debate", "0")
    if debate not in tuple(str(i) for i in range(MAX_DEBATE + 1)):
        raise ValueError(f"step {n}: debate must be 0 to {MAX_DEBATE}")
    fixed_consult = ""
    if bot in consult or (checker and checker in consult):
        if fix_self_checker is None:
            raise ValueError(f"step {n}: consult must name bots other than the maker and the checker")
        # A drafted plan: the maker or checker never advises itself; the rest of the plan still runs.
        dropped = [c for c in consult if c in (bot, checker)]
        consult = tuple(c for c in consult if c not in (bot, checker))
        fixed_consult = "consult without " + ", ".join(f"@{c}" for c in dropped)
        if int(debate) and team == "no" and not consult:
            debate, fixed_consult = "0", fixed_consult + ", no debate"
    if int(debate) and team == "no" and not consult:
        raise ValueError(f"step {n}: debate needs team: yes or a consult list")
    return Step(skill, bot, fields["output"], gate == "approval", checker, consult, team == "yes", int(debate),
                fixed, fixed_consult=fixed_consult)


def parse(text, name, need_skill=True):
    """Workflow from a SKILL.md text; ValueError with a one-line reason when it does not hold up."""
    from dashboard import fileops
    fm, body = fileops._parse_frontmatter(text)
    m = _STEPS_RE.search(body)
    if not m:
        raise ValueError("no ## Steps section")
    rest = body[m.end():]
    nxt = re.search(r"^##\s", rest, re.M)
    block, after = (rest[:nxt.start()], rest[nxt.start():]) if nxt else (rest, "")
    lines = [s.group(1).strip() for s in map(_STEP_LINE_RE.match, block.splitlines()) if s]
    steps = parse_lines(lines, need_skill)
    clean = (body[:m.start()].rstrip() + "\n\n" + after.strip()).strip()
    return Workflow(fm.get("name", name) or name, fm.get("description", ""), steps, clean, lines=tuple(lines))


def parse_lines(lines, need_skill=True, fix_self_checker=None):
    """Steps from raw step lines (no `N. ` prefix); ValueError with a one-line reason.
    `fix_self_checker` (drafted plans only, never a workflow file): maker -> the checker that replaces
    a step's own bot as its checker, or None for no checker. Without it that step is refused."""
    if not lines:
        raise ValueError("the Steps list is empty")
    if len(lines) > MAX_STEPS:
        raise ValueError(f"more than {MAX_STEPS} steps")
    return tuple(_parse_step(i, line, need_skill, fix_self_checker) for i, line in enumerate(lines, 1))


def with_field(line, key, value):
    """The step line with its `key:` field set to `value`, added at the end when missing."""
    parts = line.split("|")
    for i, part in enumerate(parts):
        k, sep, _ = part.partition(":")
        if sep and k.strip().lower() == key:
            parts[i] = (" " if i else "") + f"{key}: {value}" + (" " if i < len(parts) - 1 else "")
            return "|".join(parts)
    return f"{line.rstrip()} | {key}: {value}"


def with_checker(line, checker):
    """The step line with its `checker:` field set to `checker` (`none` for None)."""
    return with_field(line, "checker", checker or "none")


def load(name):
    """The workflow called `name`, or None (missing, not kind: workflow, or broken)."""
    got = _is_workflow_file(name)
    if got is None:
        return None
    try:
        return parse(got[0], name, need_skill=got[1])
    except ValueError:
        return None


def names():
    """Every workflow that loads, shipped and saved, sorted."""
    found = set()
    if skill_loads.SKILLS_DIR.is_dir():
        found |= {p.name for p in skill_loads.SKILLS_DIR.iterdir()}
    if SAVED_DIR.is_dir():
        found |= {p.stem for p in SAVED_DIR.glob("*.md")}
    return sorted(n for n in found if load(n) is not None)


def of_run(run):
    """The workflow a run follows: a drafted plan rebuilt from the steps in its record (its title is
    never looked up as a file), or the file it was started from. None when it no longer holds up."""
    if run.get("plan"):
        lines = run.get("steps")
        if not isinstance(lines, list) or not all(isinstance(x, str) for x in lines):
            return None
        try:
            steps = parse_lines(lines, need_skill=False)
        except ValueError:
            return None
        title = str(run.get("title") or run.get("name") or "")
        return Workflow(title, str(run.get("brief") or ""), steps, "", plan=True, lines=tuple(lines))
    return load(run.get("name"))


def save_template(wf, name, *, root=paths.DATA):
    """Write a plan as a reusable workflow file in the data folder; a refusal line, or None when saved."""
    if not isinstance(name, str) or not _NAME_RE.match(name):
        return "Use lowercase letters, digits and dashes."
    if name in RESERVED or name == "web":
        return f"/{name} is reserved."
    with bots.TEAM_LOCK:
        f, shipped = _inside(SAVED_DIR, f"{name}.md"), _inside(skill_loads.SKILLS_DIR, name)
        try:
            private = bots.has_private_skill(name, root)
        except (OSError, ValueError):
            return "Cannot verify workspace skill names"
        if (f is None or shipped is None or name in skill_loads.names() or name in names()
                or f.exists() or shipped.exists() or private or name in bots.load_defs(data=root)):
            return f"/{name} already exists."
        desc = re.sub(r"-{3,}", "-", " ".join(str(wf.description or wf.name).split()))  # never a frontmatter fence
        text = (f"---\nname: {name}\nkind: workflow\ndescription: {desc}\n---\n\n## Steps\n"
                + "".join(f"{i}. {line}\n" for i, line in enumerate(wf.lines, 1)))
        f.parent.mkdir(parents=True, exist_ok=True)
        bots._atomic_write(f, text)
    return None


def _bot_problem(team, bot_id):
    b = team.get(bot_id)
    if b is None:
        return f"@{bot_id} is not on the team"
    if not b.active:
        return f"@{bot_id} is switched off"
    return None


def problems(wf, team):
    """One line per step that cannot run with this team; [] when every step can."""
    out = []
    for n, s in enumerate(wf.steps, 1):
        why = _bot_problem(team, s.bot)
        if why:
            out.append(f"Step {n}: {why}.")
        elif s.skill and s.skill not in team.skills_of(s.bot):
            out.append(f"Step {n}: @{s.bot} does not have /{s.skill}.")
        if s.checker:
            why = _bot_problem(team, s.checker)
            if why:
                out.append(f"Step {n} checker: {why}.")
        for c in () if s.team else s.consult:  # a team step's list is only a hint
            why = _bot_problem(team, c)
            if why:
                out.append(f"Step {n} consult: {why}.")
    return out


def run_problem(run, team):
    """Why the run's next turn cannot go now, or None: a debate turn whose bot left or was switched off
    (a team step's consultants are picked during the run, so `problems` cannot see them)."""
    if run.get("phase") != "debate":
        return None
    panel = run.get("panel") or []
    i = int(run.get("debated") or 0)
    return _bot_problem(team, panel[i]) if i < len(panel) else None


# --- run record ---------------------------------------------------------------------------
# One run per thread: root/team/workflow_runs/<chat>.json. Phases of the current step:
#   stage   the step's bot does the work (a draft when the step has consults)
#   consult one turn per consultant, in order (`consulted` counts them): advice, read-only
#   revise  the step's bot rewrites its draft with the advice
#   debate  one turn per bot in `panel`: AGREE or OBJECT: <problem> on the revised output
#   answer  the step's bot rewrites the output answering the objections (and a weak check's notes)
#   check   the checker bot answers PASS, WEAK: <notes>, or ASK: <question> (the run waits for the owner)
#   advise  a plan's last step still weak after its retry: one teammate gives terse advice once
#           (`_advise`), then the maker sends fixes and the checker checks again
#   save    approval gate with a checker: the step's bot proposes the save once the check passed
#   approve waiting on a card raised in `card_phase`

def _path(root, chat):
    chat = (chat or "").strip() if isinstance(chat, str) else ""
    if not skill_loads._CHAT_RE.match(chat):
        return None
    return _inside(Path(root) / "team" / "workflow_runs", f"{chat}.json")


def new_run(wf, brief, ws, room, mode=None, job=None, outside=False):
    """A run record. `mode` and `job`: a run a scheduled job started (one of MODES, the job's id); an
    owner's run has neither. `outside`: its brief or steps were written with outside content in: every
    turn of the run starts with that mark, even when its thread was never saved (a restart)."""
    now = time.time()
    plan = {"plan": True, "title": wf.name, "steps": list(wf.lines)} if wf.plan else {}
    return {**plan, "name": wf.name, "chat": None, "ws": ws, "room": room, "brief": brief, "step": 0,
            "phase": "stage", "card_phase": "", "consulted": 0, "retried": False, "notes": "", "status": "running",
            "why": "", "cost": 0.0, "started": now, "updated": now,
            "team": [], "round": 0, "panel": [], "debated": 0, "objections": [], "open": "", "asked": "",
            "ask_phase": "", "outside": bool(outside),
            "mode": mode if mode in MODES else "", "job": str(job or "") if mode in MODES else ""}


def mode_of(run):
    """The run's job mode (one of MODES), or None for an owner's run."""
    mode = (run or {}).get("mode")
    return mode if mode in MODES else None


def gated(step, run):
    """True when the step's output is saved: a gate, and the run is not Report only."""
    return step.gate and mode_of(run) != "report"


def saves_inline(step, run):
    """True when the step's bot saves by itself (an Auto run): no APPROVAL card, no save turn after a
    check. A team or debate step still saves in its own save turn: its work turns only draft."""
    return gated(step, run) and mode_of(run) == "auto"


def get(root, chat):
    f = _path(root, chat)
    if f is None or not f.is_file():
        return None
    try:
        run = json.loads(f.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return run if isinstance(run, dict) and run.get("chat") == chat else None


def save(root, run):
    f = _path(root, run.get("chat"))
    if f is None:
        return
    f.parent.mkdir(parents=True, exist_ok=True)
    bots._atomic_write(f, json.dumps(dict(run, updated=time.time()), indent=2) + "\n")


def drop(root, chat):
    f = _path(root, chat)
    if f is not None:
        f.unlink(missing_ok=True)


def drop_ws(root, ws):
    """Every run of a deleted workspace goes with it."""
    d = root / "team" / "workflow_runs"
    for f in d.glob("*.json") if d.is_dir() else ():
        run = get(root, f.stem)
        if run is None or run.get("ws") == ws:
            f.unlink(missing_ok=True)


def idle(run, now=None):
    """A running run untouched for IDLE_SECONDS, as a paused copy; any other run unchanged."""
    now = time.time() if now is None else now
    if run.get("status") == "running" and now - float(run.get("updated") or now) > IDLE_SECONDS:
        return dict(run, status="paused", why=f"No step ran for {IDLE_SECONDS // 60} minutes.")
    return run


RESTARTED = "Leo Bot restarted during this run. Continue picks it up."


def recover(root):
    """At server start: a run left running had its step cut off by the restart. It waits as paused
    for the owner's Continue; the thread ids it paused."""
    d = Path(root) / "team" / "workflow_runs"
    out = []
    for f in sorted(d.glob("*.json")) if d.is_dir() else ():
        run = get(root, f.stem)
        if run and run.get("status") == "running":
            save(root, dict(run, status="paused", why=RESTARTED))
            out.append(f.stem)
    return out


def cost_cap():
    """Settings, General, workflow_cost: dollars per run, 0.0 for no cap. Never raises."""
    try:
        return float(general.view()["workflow_cost"])
    except Exception:  # noqa: BLE001 - a hand-edited file never breaks a turn
        return 0.0


# --- state machine -------------------------------------------------------------------------

_PASS_RE = re.compile(r"^PASS\b")
_WEAK_RE = re.compile(r"^WEAK:\s*(.+)")
_ASK_RE = re.compile(r"^ASK\b[*_ ]*:[*_ ]*(.+)")
ASK_MAX = 500
ANSWER_MAX = 2000
BRIEF_MAX = 2000  # a run's brief as started (dashboard/workflow_turns.py, core/plans.py)
_ANSWER_HEAD = "Owner's answer to "
_BLOCKED_RE = re.compile(r"^BLOCKED:\s*(.+)", re.M)
_AGREE_RE = re.compile(r"^AGREE\b")
_OBJECT_RE = re.compile(r"^OBJECT\b[*_ ]*:[*_ ]*(.+)")


def objection(text):
    """The problem in a debate reply's first verdict line, or None: AGREE, or no verdict at all,
    counts as agreement (advice never blocks a step)."""
    for line in (text or "").splitlines():
        line = line.strip().lstrip("-> ").strip("*`_ ").strip()
        if _AGREE_RE.match(line):
            return None
        m = _OBJECT_RE.match(line)
        if m:
            return m.group(1).strip().strip("*`_ ").strip() or None
    return None


def _unquoted_lines(text):
    """`text`'s lines, dropping markdown blockquotes and fenced code blocks: a checker quoting
    another reply at the end must not hand that quoted text the final, deciding verdict line."""
    out, fenced = [], False
    for line in (text or "").splitlines():
        stripped = line.strip()
        if stripped.startswith("```"):
            fenced = not fenced
            continue
        if fenced or stripped.startswith(">"):
            continue
        out.append(line)
    return out


def verdict(text):
    """(state, notes) from a checker's last verdict line: "pass", "weak" with what is missing, or "ask"
    with the one question only the owner can answer. No verdict line counts as weak: the checker
    defaults to rejecting."""
    for line in reversed(_unquoted_lines(text)):  # the last verdict line wins: earlier ones may quote
        line = line.strip().strip("*`").strip()
        if _PASS_RE.match(line):
            return "pass", ""
        m = _WEAK_RE.match(line)
        if m:
            return "weak", m.group(1).strip()
        m = _ASK_RE.match(line)
        if m:
            q = m.group(1).strip().strip("*`_ ").strip()
            if q:
                return "ask", q[:ASK_MAX]
    return "weak", "The checker gave no PASS or WEAK line."


def maker_question(text):
    """The question in a maker reply's last line `ASK: <q>`, or None."""
    lines = [x for x in _unquoted_lines(text) if x.strip()]
    if not lines:
        return None
    m = _ASK_RE.match(lines[-1].strip().lstrip("-> ").strip("*`_ ").strip())
    q = m.group(1).strip().strip("*`_ ").strip() if m else ""
    return q[:ASK_MAX] or None


def _last_reply(out, bot_id):
    texts = [t for b, t in out.get("replies") or [] if b == bot_id]
    return texts[-1] if texts else ""


def _step_done(wf, run):
    run.update(step=run["step"] + 1, phase="stage", card_phase="", consulted=0, retried=False, notes="",
               status="running", why="", team=[], round=0, panel=[], debated=0, objections=[], open="", asked="",
               ask_phase="", held="", full=False, fix_answer=False, advisor="", advice="", advised=False)
    if run["step"] >= len(wf.steps):
        run["status"] = "done"


def _ask(run, n, question, back_to):
    """The run waits for the owner's answer: no retry is used and the phase stays as it is;
    `back_to` is the phase the answer reruns."""
    run.update(status="paused", asked=question, ask_phase=back_to, why=f"Step {n} asks you: {question}")


ASSUME = "Nobody can answer during this run: {q} State your assumption in the output and finish the step."


def _unattended(wf, run, step, n, phase, notes, retry):
    """An Auto run, which nobody watches: a weak check or a question gets its one retry with the notes;
    still weak or asking after that, the step goes on and its notes are kept (`weak`)."""
    if not run["retried"]:
        run.update(phase=retry, retried=True, notes=notes, status="running", why="")
        return
    run["weak"] = [*(run.get("weak") or []), [n, notes[:600]]]
    _go(wf, run, step, phase)


ADVICE_MAX = 800  # the advice a doubt round hands the maker


def advisor(wf, step):
    """The teammate a plan's still-weak last step asks once: the first other bot the plan names
    (another step's maker or checker), or None."""
    for s in wf.steps:
        for b in (s.bot, s.checker):
            if b and b not in (step.bot, step.checker):
                return b
    return None


def _advise(wf, run, step, notes):
    """True when a plan's last step, still weak after its retry, gets one advisor round instead of
    a pause: a hard task, shown by two failed checks, not by the model's own say-so."""
    if not wf.plan or not run.get("retried") or run.get("advised") or run["step"] != len(wf.steps) - 1:
        return False
    who = advisor(wf, step)
    if not who:
        return False
    run.update(phase="advise", advisor=who, notes=notes, status="running", why="")
    return True


def _weak(run, n, notes, phase="stage"):
    """One retry of `phase` with the notes, then a pause."""
    if not run["retried"]:
        run.update(phase=phase, retried=True, notes=notes, status="running", why="")
    else:
        run.update(phase=phase, notes=notes, status="paused", why=f"Step {n} is still weak: {notes}")


HELD_MAX = 600  # a held APPROVAL line, as a card shows it


def holds(step, run):
    """True when the step's final work turn ends in its APPROVAL line and the server holds it until
    the check passes: the PASS raises the card, so no save turn runs after the check."""
    return bool(step.checker) and gated(step, run) and not saves_inline(step, run) and not drafts_only(step)


def drafts_only(step):
    """True when the step's work turns never save: the save comes in its own phase."""
    return step.team or bool(step.debate)


def weak_phase(step):
    """The turn a WEAK check (or a BLOCKED rewrite) retries."""
    if drafts_only(step):
        return "answer"
    return "revise" if step.consult else "stage"


def _reviewed(step, run):
    """The phase after the work is final, or None: the step is done."""
    if step.checker:
        return "check"
    return "save" if gated(step, run) and drafts_only(step) else None


def _next_phase(step, phase, run):
    """The phase after `phase` went through (consults already counted), or None: the step is done."""
    if phase == "stage" and step.consult and not step.team:
        return "consult"
    if phase == "consult":
        return "consult" if int(run.get("consulted") or 0) < len(step.consult) else "revise"
    if phase in ("stage", "revise") and step.debate and run.get("team") and not run.get("round"):
        run.update(round=1, panel=list(run["team"]), debated=0, objections=[], open="")
        return "debate"
    if phase == "debate":
        if int(run.get("debated") or 0) < len(run.get("panel") or ()):
            return "debate"
        return "answer" if run.get("objections") else _reviewed(step, run)
    if phase == "answer" and run.get("objections"):
        if int(run.get("round") or 0) < step.debate:
            run.update(round=int(run["round"]) + 1, panel=[b for b, _ in run["objections"]], debated=0,
                       objections=[])
            return "debate"
        run.update(open="\n".join(f"@{b}: {t}" for b, t in run["objections"]), objections=[])
        return _reviewed(step, run)
    if phase in ("stage", "revise", "answer"):
        return _reviewed(step, run)
    if phase == "check":  # an Auto run's bot saved in its work turn, unless that turn only drafts
        return "save" if gated(step, run) and (drafts_only(step) or not saves_inline(step, run)) else None
    return None


def _team_of(step, asked):
    """The bots a team stage consulted, once each and at most MAX_CONSULTS."""
    out = []
    for b in asked or ():
        if isinstance(b, str) and b and b not in out and b not in (step.bot, step.checker):
            out.append(b)
    return out[:MAX_CONSULTS]


def _go(wf, run, step, phase):
    nxt = _next_phase(step, phase, run)
    if phase == "stage" and (nxt == "consult" or step.team):  # the draft is in: the rewrite gets its own retry
        run.update(retried=False, notes="")
    if nxt:
        run.update(phase=nxt, card_phase="", status="running", why="")
    else:
        _step_done(wf, run)


def advance(wf, run, out, cap):
    """The run after one turn's outcome (see the plan's rules). Pure: `run` is not changed."""
    run = dict(run)
    run["cost"] = round(float(run.get("cost") or 0) + float(out.get("cost") or 0), 6)
    if run["status"] in ("done", "stopped") or run["step"] >= len(wf.steps):
        return run
    step, n, phase = wf.steps[run["step"]], run["step"] + 1, run["phase"]
    if out.get("stopped") or out.get("failed"):
        run.update(status="paused", why="Stopped." if out.get("stopped") else "The last step failed.")
    elif phase == "approve":
        if out.get("answer") == "approved" and not out.get("card"):
            done = run.get("card_phase") or "stage"
            if done == "consult":
                run["consulted"] = int(run.get("consulted") or 0) + 1
            if done == "check" and holds(step, run):  # the held card the check raised was the save
                _step_done(wf, run)
            else:
                _go(wf, run, step, done)
    elif out.get("card"):
        run.update(phase="approve", card_phase=phase, status="paused", why="Waiting for your approval.")
    elif phase in ("stage", "revise", "answer") and out.get("patch_failed"):
        run.update(full=True)  # the second try's fixes did not fit the reply: it runs once more in full
    elif phase in ("stage", "revise", "answer"):
        reply = _last_reply(out, step.bot)
        m = _BLOCKED_RE.search(reply)
        q = maker_question(reply)
        if q and mode_of(run) == "auto":
            _unattended(wf, run, step, n, phase, ASSUME.format(q=q), retry=phase)
        elif q:
            _ask(run, n, q, phase)
        elif m:
            _weak(run, n, m.group(1).strip(), phase)
        else:
            if phase == "stage" and step.team:
                run["team"] = _team_of(step, out.get("asked"))
            elif phase == "revise" and step.debate:
                run["team"] = list(step.consult)
            if phase == "answer":
                run["notes"] = ""  # handled: a later debate round's answer is not a second try
            # Each work turn's own line, or none; fixes put into the first reply keep its line.
            kept = run.get("held") if out.get("patched") else ""
            run["held"] = str(out.get("held") or kept or "")[:HELD_MAX]
            # The saved reply now holds fixes the server put in: the maker's own session has only its
            # FIX blocks, so its next fixes-only try is shown that whole text (workflow_turns.current_reply).
            run["merged"] = bool(out.get("patched"))
            run["fix_answer"] = False
            _go(wf, run, step, phase)
    elif phase == "debate":  # advice only: a missing verdict counts as agreement
        panel = run.get("panel") or []
        i = int(run.get("debated") or 0)
        who = panel[min(i, len(panel) - 1)] if panel else None
        problem = objection(_last_reply(out, who)) if who else None
        if problem:
            run["objections"] = [*(run.get("objections") or []), [who, problem[:600]]]
        run["debated"] = i + 1
        _go(wf, run, step, phase)
    elif phase == "consult":  # advice only: a consultant's BLOCKED line never stops the step
        run["consulted"] = int(run.get("consulted") or 0) + 1
        _go(wf, run, step, phase)
    elif phase == "check":
        state, notes = verdict(_last_reply(out, step.checker))
        if state == "weak" and _advise(wf, run, step, notes):
            pass
        elif state in ("ask", "weak") and mode_of(run) == "auto":
            _unattended(wf, run, step, n, phase, ASSUME.format(q=notes) if state == "ask" else notes,
                        retry=weak_phase(step))
        elif state == "ask":
            _ask(run, n, notes, weak_phase(step))
        elif state == "weak":
            _weak(run, n, notes, weak_phase(step))
        else:
            _go(wf, run, step, phase)
    elif phase == "advise":  # advice only: the maker's fixes-only try comes next, then the last check
        run.update(advice=_last_reply(out, run.get("advisor"))[:ADVICE_MAX], advised=True,
                   phase=weak_phase(step))
    else:  # save
        _step_done(wf, run)
    if run["status"] != "done" and cap > 0 and run["cost"] >= cap:
        run.update(status="paused", why="Reached this run's cost cap.")
    return run


def resume(run):
    """A paused run made ready for its next turn; a stopped or done run is returned unchanged."""
    if run.get("status") != "paused":
        return dict(run)
    run = dict(run, status="running", why="", asked="", ask_phase="")  # Continue without an answer
    if run["phase"] == "approve":  # its card was answered no: Continue redoes that turn
        run.update(phase=run.get("card_phase") or "stage", card_phase="")
    elif run["phase"] in ("stage", "revise", "answer") and run.get("retried") and run.get("notes"):
        run["retried"] = False  # paused still weak: Continue gives the step a fresh retry
    return run


def answer(run, text):
    """The owner's reply to the run's open question: added to the brief, and the step goes back to
    the maker's work phase (the one a weak check retries; a maker that asked reruns its own phase),
    then on to its check. No retry is used. Pure: `run` is not changed."""
    run = dict(run)
    q = str(run.get("asked") or "")
    said = " ".join(str(text or "").split())[:ANSWER_MAX]
    phase = run.get("ask_phase") or run.get("phase")
    if run.get("phase") == "check":  # the checker asked: the rework changes only what the answer affects
        run["fix_answer"] = True
    run.update(brief=_with_answer(str(run.get("brief") or ""), f'{_ANSWER_HEAD}"{q}": {said}'), asked="",
               ask_phase="", phase=phase,
               status="running", why="")
    return run


def _with_answer(brief, line):
    """The brief with one more owner's answer, at most 2 * BRIEF_MAX long: the oldest answers go
    first, then the new one is cut; the original brief is never cut."""
    cap = 2 * BRIEF_MAX
    sep = "\n\n" + _ANSWER_HEAD
    head, *old = brief.split(sep) if brief else [""]
    answers = [_ANSWER_HEAD + a for a in old] + [line]
    def joined():
        return "\n\n".join(([head] if head else []) + answers)
    while len(answers) > 1 and len(joined()) > cap:
        answers.pop(0)
    over = len(joined()) - cap
    if over > 0:
        answers[-1] = answers[-1][:max(len(_ANSWER_HEAD), len(answers[-1]) - over)]
    return joined()
