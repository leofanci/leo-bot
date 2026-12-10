"""Plans: a workflow a bot drafts for one request, as a block at the end of its reply.

    PLAN: <short title>
    brief: <the request, written to stand alone>
    1. bot: research | output: three rival prices with sources | gate: no
    2. skill: launch-plan | bot: gtm | output: the plan | gate: approval | checker: product

Same step-line syntax as `## Steps` in a workflow file (core/workflows.py), with `skill:` optional.
The server cuts the block out of the reply like its other control lines, and the owner's
Approve on the card starts the usual runner with these steps (dashboard/workflow_turns.py).
"""
import re
from dataclasses import replace

from core import bots, workflows

BRIEF_MAX = 2000
TITLE_MAX = 80
_HEAD_RE = re.compile(r"^[ \t>#*_-]*PLAN[*_ \t]*:[*_ \t]*(.*)$")
_BRIEF_RE = re.compile(r"^[ \t>*_-]*brief[*_ \t]*:[*_ \t]*(.*)$", re.I)
_FENCE_RE = re.compile(r"^\s*(```|~~~)[\w-]*\s*$")
LEAN_CHECK = "checker removed: only the last step and saving steps are checked"
LEAN_MERGED = "merged with the same bot's next step"
LEAN_ADVICE = "advisors removed: the checker covers review"
LEAN_GATE = "save moved to the last step"
LAST_SAVES = "; it also saves what the earlier steps worked on"
_STEP_REF_RE = re.compile(r"\bsteps?\s+\d", re.I)  # "built on steps 1 and 2": a merge would renumber them


def _block_end(lines, start):
    """Index of the block's last line: the last `brief:` or step line after the head (blanks may sit between)."""
    end = start
    for i in range(start + 1, len(lines)):
        line = lines[i]
        if _BRIEF_RE.match(line) or workflows._STEP_LINE_RE.match(line):
            end = i
        elif line.strip():
            break
    return end


def extract(text):
    """(reply without any plan block, the first block's text or None). A code fence directly around
    a block is cut with it."""
    text = text or ""
    lines = text.splitlines()
    keep, first, i = [], None, 0
    while i < len(lines):
        if not _HEAD_RE.match(lines[i]):
            keep.append(lines[i])
            i += 1
            continue
        end = _block_end(lines, i)
        if first is None:
            first = "\n".join(lines[i:end + 1]).strip()
        prev = len(keep) - 1
        while prev >= 0 and not keep[prev].strip():
            prev -= 1
        nxt = end + 1
        while nxt < len(lines) and not lines[nxt].strip():
            nxt += 1
        opener = prev >= 0 and sum(bool(_FENCE_RE.match(x)) for x in keep[:prev + 1]) % 2 == 1
        if opener and _FENCE_RE.match(keep[prev]) and nxt < len(lines) and _FENCE_RE.match(lines[nxt]):
            del keep[prev:]
            end = nxt
        i = end + 1
    if first is None:
        return text, None
    clean = re.sub(r"\n{3,}", "\n\n", "\n".join(keep)).strip()
    return clean, first


def self_checker_fix(team, members=None):
    """maker -> the bot that checks a drafted step whose checker is its own maker: the maker's
    manager, or None when the maker is cos or the manager is switched off (or, in a topic channel,
    not among `members`)."""
    def fix(maker):
        if maker == bots.ROOT_BOT:
            return None
        up = team.manager(maker)
        b = team.get(up) if up else None
        if not b or not b.active or up == maker or (members is not None and up not in members):
            return None
        return up
    return fix


def parse(block, team=None, members=None):
    """The plan as a Workflow (`plan=True`, steps parsed with `skill:` optional); ValueError with a
    one-line reason when it does not hold up. With a `team`, a step that names its own bot as
    checker is corrected (see `self_checker_fix`) and its line rewritten; without one it is refused."""
    title, brief, lines = "", "", []
    for line in (block or "").splitlines():
        head, b, step = _HEAD_RE.match(line), _BRIEF_RE.match(line), workflows._STEP_LINE_RE.match(line)
        if head and not title:
            title = head.group(1).strip().strip("*_` ").strip()
        elif b and not brief:
            brief = b.group(1).strip().strip("*_` ").strip()
        elif step:
            lines.append(step.group(1).strip())
    if not title:
        raise ValueError("no title")
    if not brief:
        raise ValueError("no brief")
    fix = self_checker_fix(team, members) if team is not None else None
    steps = workflows.parse_lines(lines, need_skill=False, fix_self_checker=fix)
    lines = [workflows.with_checker(line, s.checker) if s.fixed_checker else line for line, s in zip(lines, steps)]
    lines = [_with_consult(line, s) if s.fixed_consult else line for line, s in zip(lines, steps)]
    lines, steps = lean(lines, steps)
    return workflows.Workflow(title[:TITLE_MAX], brief[:BRIEF_MAX], steps, "", plan=True, lines=tuple(lines))


def _with_consult(line, step):
    """The step line with its corrected consult list (and debate, when none is left to debate)."""
    line = workflows.with_field(line, "consult", ", ".join(step.consult) or "none")
    return workflows.with_field(line, "debate", str(step.debate)) if "no debate" in step.fixed_consult else line


def _joins(a, b):
    """True when step `b` can run in the same turn as step `a` before it: same bot and skill, no
    approval between them, and no advice (consult, team, debate) on either."""
    advice = a.consult or a.team or a.debate or b.consult or b.team or b.debate
    return a.bot == b.bot and a.skill == b.skill and not a.gate and not advice


def lean(lines, steps):
    """(lines, steps) of a drafted plan with fewer turns: a bot's back-to-back steps merged into one,
    and a checker kept only on the last step and on steps that save (gate: approval). Each step and
    each check is a model turn; leads drafting plans name more of both than the request needs.
    No merge when an output names a step by number: merging would shift what it points at.
    Advice (consult, team, debate) is dropped first: each advisor costs an advice turn and a full
    rewrite of the step, and a lone maker with a checker scored as well at less cost."""
    lines, steps = _no_advice(lines, steps)
    lines, steps = _last_saves(lines, steps)
    out, numbered = [], any(_STEP_REF_RE.search(s.output) for s in steps)
    for line, step in zip(lines, steps):
        if out and not numbered and _joins(out[-1][1], step):
            output = f"{out[-1][1].output}, then {step.output}"
            out[-1] = (workflows.with_field(line, "output", output), replace(step, output=output, lean=LEAN_MERGED))
        else:
            out.append((line, step))
    for i, (line, step) in enumerate(out[:-1]):
        if step.checker and not step.gate:
            note = "; ".join(x for x in (step.lean, LEAN_CHECK) if x)
            out[i] = (workflows.with_checker(line, None), replace(step, checker=None, fixed_checker=False, lean=note))
    return [line for line, _ in out], tuple(step for _, step in out)


def _no_advice(lines, steps):
    """(lines, steps) with every step's consult, team and debate dropped, marked for the card."""
    out_lines, out_steps = [], []
    for line, step in zip(lines, steps):
        if step.consult or step.team or step.debate:
            for key, val in (("consult", "none"), ("team", "no"), ("debate", "0")):
                if any(k.strip().lower() == key for k, sep, _ in (x.partition(":") for x in line.split("|")) if sep):
                    line = workflows.with_field(line, key, val)
            note = "; ".join(x for x in (step.lean, LEAN_ADVICE) if x)
            step = replace(step, consult=(), team=False, debate=0, fixed_consult="", lean=note)
        out_lines.append(line)
        out_steps.append(step)
    return out_lines, tuple(out_steps)


def _last_saves(lines, steps):
    """(lines, steps) where only the last step saves: a middle step's gate moves to the last step,
    whose output then also covers the earlier steps' saves. A middle save raises a card mid-run
    and makes that step write a whole output instead of short notes for the next step."""
    if len(steps) < 2 or not any(s.gate for s in steps[:-1]):
        return lines, steps
    lines, steps = list(lines), list(steps)
    for i, step in enumerate(steps[:-1]):
        if step.gate:
            lines[i] = workflows.with_field(lines[i], "gate", "no")
            steps[i] = replace(step, gate=False, lean="; ".join(x for x in (step.lean, LEAN_GATE) if x))
    last = steps[-1]
    output = last.output + LAST_SAVES
    lines[-1] = workflows.with_field(workflows.with_field(lines[-1], "output", output), "gate", "approval")
    steps[-1] = replace(last, output=output, gate=True)
    return lines, tuple(steps)
