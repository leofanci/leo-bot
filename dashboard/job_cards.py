"""job_cards.py: scheduled jobs a bot sets up itself, with the owner's Undo.

A bot runs `osctl propose-job`, which checks the change here and queues it in the outbox
(core/jobs.py). When that turn ends the server checks it again, from the thread's own
workspace, and applies it only in the owner's private thread (never a shared thread, an
invited person's or a job's own run). `apply` checks it against the jobs and team as they
are then, writes it, and returns the Undo the thread's receipt offers (core/approvals.py).

A proposal is {"op": "create" | "update" | "delete", "job_id", "fields"}. Every field is
untrusted text a bot wrote; the receipt shows exactly what was saved.

In a conversation that holds outside content (dashboard/taint.py) a page or a mail may have
written the proposal: it never raises a job's mode or loosens its cap, and the job's words
keep the mark, so each of its runs starts as outside content too (jobs.starts_outside).
"""
import time

from core import bots, general, jobs, loop_templates, own_checks

OPS = ("create", "update", "delete")
_CREATE_NEEDS = ("bot", "skill", "name", "message", "schedule", "stop")
_UPDATABLE = ("name", "message", "schedule", "cap", "skill", "mode", "check", "stop")
_WORDS = ("name", "message", "stop")  # the fields whose text a run's prompt carries
_REACH = {"report": 0, "approval": 1, "auto": 2}  # how much a mode does without the owner
RAISE_OFF = ("this conversation read outside content (mail, pages, app data), so a bot cannot raise a loop's "
             "mode or cap from it: change it in Loops")
MODE_HELD = ("Job saved as {mode}: this conversation read outside content, so a bot cannot pick a higher mode. "
             "Change it in Loops.")
_LABELS = {"name": "Name", "message": "Message", "schedule": "Schedule", "cap": "Cap",
           "skill": "Skill", "mode": "Mode", "check": "Runs when", "stop": "Stops when"}
MODE_TEXT = {"approval": "Approval: saves wait for your click",
             "auto": "Auto: saves by itself; deletes, whole-document replaces, memory and app actions wait for you",
             "report": "Report only: reads and reports, saves nothing"}


def skill_problem(team, bot, skill):
    """Why `bot` cannot run `skill` as a job, else None. A loop template runs only as the bot
    it was made for; any other skill must be one of the bot's own."""
    tpl = loop_templates.load(skill)
    if tpl:
        return None if tpl["bot"] == bot else f"/{skill} is a loop made for @{tpl['bot']}"
    return None if skill in team.skills_of(bot) else f"/{skill} is not one of @{bot}'s skills"


def check_target(root, ws, bot, skill, projects):
    """ValueError when this workspace, bot, skill or engine could not run a job."""
    project = None
    if ws != bots.HQ:
        project = next((p for p in projects if p.get("slug") == ws), None)
        if project is None:
            raise ValueError(f"no workspace {ws}")
    team = bots.team(root, ws, project)
    b = team.get(bot)
    if not b or not b.active:
        raise ValueError(f"@{bot} is not an active bot in {ws}")
    problem = skill_problem(team, bot, skill)
    if problem:
        raise ValueError(problem)
    from dashboard.engines import registry
    from dashboard.engines.base import EngineRefused
    try:
        engine = registry.pick(root, ws, bot)
    except EngineRefused as e:
        raise ValueError(str(e)) from None
    if not registry.metered(engine):
        raise ValueError(f"Jobs need an engine that reports cost; {engine.label} does not. "
                         "Pick another engine for this bot in Settings, General, Engines.")


def _check_own(root, ws, check):
    """ValueError when an own-data check cannot be read from this workspace (another's list, HQ memos)."""
    if check and "own" in check:
        own_checks.digest(root, ws, check["own"], check.get("id"))


def _ws_name(ws):
    return "HQ" if ws == bots.HQ else ws


def _when(ts):
    return time.strftime("%a %d %b %H:%M", time.localtime(ts))


def _expiry(now):
    """When a loop made now expires (Settings, General, loop_days), or None (0: never)."""
    days = general.view()["loop_days"]
    return now + days * 86400 if days else None


def _show(field, value):
    if field == "cap":
        return f"${value:g} per 24 hours" if value else "no cap"
    if field == "mode":
        return MODE_TEXT[value]
    if field == "skill":
        return f"/{value}"
    if field == "check":
        if value and "own" in value:
            return f"{own_checks.label(value)} change"
        return f"{value['app']} {value['action']} shows something new" if value else "every time"
    return str(value)


def name_free(existing, ws, name, skip=None):
    """One name per workspace: a second card for the same job never makes a twin."""
    if any(j.get("id") != skip and j.get("workspace") == ws
           and str(j.get("name") or "").lower() == name.lower() for j in existing):
        raise ValueError(f"a job named {name} already exists here: propose a change to it")


def _in_scope(root, thread_ws, job_id):
    job = jobs.get(root, job_id) if isinstance(job_id, str) and job_id else None
    if job is None or (thread_ws != bots.HQ and job.get("workspace") != thread_ws):
        raise ValueError(f"no job {job_id}")
    return job


def proposal(root, *, thread_ws, op, job_id=None, fields=None, projects=()):
    """The checked proposal with its card text, or ValueError. `thread_ws` is the workspace
    of the thread it was proposed in: a workspace thread reaches only its own jobs, HQ any."""
    if op not in OPS:
        raise ValueError(f"op: one of {', '.join(OPS)}")
    fields = dict(fields or {})
    if op == "create":
        missing = [k for k in _CREATE_NEEDS if fields.get(k) in (None, "")]
        if missing:
            raise ValueError(f"a new job needs {', '.join(missing)}")
        ws = str(fields.get("workspace") or thread_ws).strip()
        if thread_ws != bots.HQ and ws != thread_ws:
            raise ValueError("a workspace thread proposes jobs for its own workspace only")
        clean = {k: jobs.clean(k, fields.get(k)) for k in ("bot", "skill", "name", "message", "schedule", "cap", "stop")}
        if not clean["stop"]:
            raise ValueError("a new job needs stop: when it has done its work")
        # A new loop starts in the owner's default mode (Report only unless they changed it).
        clean["mode"] = jobs.clean("mode", fields.get("mode") or general.view()["loop_mode"])
        clean["check"] = jobs.clean("check", fields.get("check"))
        clean["workspace"] = ws
        check_target(root, ws, clean["bot"], clean["skill"], projects)
        _check_own(root, ws, clean["check"])
        existing = jobs.load(root)
        if len(existing) >= jobs.MAX_JOBS:
            raise ValueError(f"at most {jobs.MAX_JOBS} jobs: delete one first")
        name_free(existing, ws, clean["name"])
        now = time.time()
        next_run = jobs.next_due({"schedule": clean["schedule"], "created": now})
        clean["expires"] = _expiry(now)
        name = clean["name"]
        rows = [["Bot", f"@{clean['bot']} /{clean['skill']}"], ["Workspace", _ws_name(ws)],
                ["Schedule", clean["schedule"]], ["Next run", _when(next_run)],
                ["Mode", MODE_TEXT[clean["mode"]]], ["Cap", _show("cap", clean["cap"])],
                ["Runs when", _show("check", clean["check"])],
                ["Stops when", clean["stop"]],
                ["Expires", _when(clean["expires"]) + ", then asks you to renew" if clean["expires"] else "never"],
                ["Message", clean["message"]]]
        return {"op": op, "job_id": None, "fields": clean, "summary": f"New job: {name}",
                "preview": {"title": f"New job: {name}", "fields": rows}}
    job = _in_scope(root, thread_ws, job_id)
    name = job.get("name") or job_id
    if op == "delete":
        rows = [["Bot", f"@{job.get('bot')} /{job.get('skill')}"], ["Workspace", _ws_name(job.get("workspace") or bots.HQ)],
                ["Schedule", job.get("schedule")]]
        return {"op": op, "job_id": job["id"], "fields": {}, "summary": f"Delete job: {name}",
                "preview": {"title": f"Delete job: {name}", "fields": rows}}
    unknown = sorted(k for k in fields if k not in _UPDATABLE)
    if unknown:
        raise ValueError(f"not changeable here: {', '.join(unknown)}")
    # An empty field is no change, except the cap: "" or 0 there means no cap.
    clean = {k: jobs.clean(k, v) for k, v in fields.items() if v is not None and (v != "" or k in ("cap", "check"))}
    if not clean:
        raise ValueError("say what changes: name, message, schedule, cap, skill, mode, check or stop")
    if "name" in clean:
        name_free(jobs.load(root), job.get("workspace"), clean["name"], skip=job["id"])
    if "skill" in clean:
        check_target(root, job.get("workspace") or bots.HQ, job.get("bot"), clean["skill"], projects)
    if clean.get("check"):
        _check_own(root, job.get("workspace") or bots.HQ, clean["check"])
    rows = []
    for k, v in clean.items():
        old = job.get(k) if k != "mode" else jobs.mode_of(job)
        rows.append([_LABELS[k], f"{_show(k, old) if old not in (None, '') else '-'} → {_show(k, v)}"])
    return {"op": op, "job_id": job["id"], "fields": clean, "summary": f"Change job: {name}",
            "preview": {"title": f"Change job: {name}", "fields": rows}}


def hold_autonomy(root, p):
    """A checked proposal from a conversation that held outside content: (the proposal to apply, a
    notice or None). A new job never starts above the owner's default mode; a change that raises
    the mode or loosens the cap is refused (ValueError)."""
    f = p["fields"]
    if p["op"] == "create":
        top = jobs.clean("mode", general.view()["loop_mode"])
        if _REACH[f["mode"]] <= _REACH[top]:
            return p, None
        rows = [[k, MODE_TEXT[top] if k == _LABELS["mode"] else v] for k, v in p["preview"]["fields"]]
        return ({**p, "fields": {**f, "mode": top}, "preview": {**p["preview"], "fields": rows}},
                MODE_HELD.format(mode=MODE_TEXT[top].split(":")[0]))
    if p["op"] == "update":
        job = jobs.get(root, p["job_id"]) or {}
        old = job.get("cap")
        if "mode" in f and _REACH[f["mode"]] > _REACH[jobs.mode_of(job)]:
            raise ValueError(RAISE_OFF)
        if "cap" in f and old and (not f["cap"] or f["cap"] > old):
            raise ValueError(RAISE_OFF)
    return p, None


def apply(root, rec, projects, outside=False):
    """Write what a proposal or approved card holds, after checking it again. `outside`: its
    conversation held outside content, so the job's words are marked.
    (result line, undo, job id); ValueError when it may no longer be saved."""
    stored = rec.get("job") or {}
    p = proposal(root, thread_ws=rec.get("ws") or bots.HQ, op=stored.get("op"),
                 job_id=stored.get("job_id"), fields=stored.get("fields"), projects=projects)
    f = p["fields"]
    if p["op"] == "create":
        job = jobs.create(root, ws=f["workspace"], bot=f["bot"], skill=f["skill"], name=f["name"],
                          message=f["message"], schedule=f["schedule"], cap=f["cap"], mode=f["mode"],
                          check=f.get("check"), stop=f["stop"], expires=f.get("expires"),
                          text_outside=outside)
        return (f"Job created: {job['name']}, next run {_when(jobs.next_due(job))}.",
                {"op": "delete", "job_id": job["id"]}, job["id"])
    before = jobs.get(root, p["job_id"])
    if before is None:
        raise ValueError(f"no job {p['job_id']}")
    if p["op"] == "update":
        marks = outside and any(k in f for k in _WORDS)
        try:
            job = jobs.update(root, p["job_id"], text_outside=True if marks else None, **f)
        except LookupError as e:
            raise ValueError(str(e)) from None
        old = {k: (before.get(k) if k != "mode" else jobs.mode_of(before)) for k in f}
        back = {"op": "update", "job_id": job["id"], "fields": old}
        if marks and not before.get("text_outside"):  # the words that carried no mark (see undo)
            back["clean"] = {k: before.get(k) for k in _WORDS}
        return f"Job changed: {job['name']}.", back, job["id"]
    if not jobs.delete(root, p["job_id"]):
        raise ValueError(f"no job {p['job_id']}")
    return (p["summary"].replace("Delete job", "Job deleted") + ".",
            {"op": "restore", "job": before}, before["id"])


def undo(root, u):
    """Run a receipt's Undo (from `apply`): the result line, or ValueError."""
    op = (u or {}).get("op")
    if op == "delete":
        job = jobs.get(root, u.get("job_id"))
        if job is None or not jobs.delete(root, u.get("job_id")):
            raise ValueError("that job is gone already")
        return f"Undone: job {job.get('name')} deleted."
    if op == "update":
        try:
            job = jobs.update(root, u.get("job_id"), **(u.get("fields") or {}))
            clean = u.get("clean")  # the mark goes only when every word is back to what it was before it
            if clean and all((job.get(k) or "") == (clean.get(k) or "") for k in _WORDS):
                jobs.update(root, job["id"], text_outside=False)
        except LookupError:
            raise ValueError("that job is gone") from None
        return f"Undone: job {job['name']} is back as it was."
    if op == "restore":
        job = jobs.restore(root, u.get("job"))
        return f"Undone: job {job.get('name')} is back."
    raise ValueError("nothing to undo")
