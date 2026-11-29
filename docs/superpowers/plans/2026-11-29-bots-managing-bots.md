# Bots Managing Bots Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Every bot editable (overlay over shipped roles, custom bots in the data folder), `cos` proposes team changes on one approval card with Undo, plus the three item 1 workflow fixes.

**Architecture:** `core/bots.py` merges shipped definitions, data-folder overlays and custom bots in `load_defs()`. A new `core/bot_store.py` owns every write to bot files and the change history. A new `core/team_changes.py` parses, checks, applies and undoes the `TEAM:` block, cut from replies in the same place as `PLAN:` (`dashboard/server.py`), stored on the message, and answered through `/api/team-change/*`.

**Tech Stack:** Python 3.10+ stdlib, `unittest`, vanilla JS (`dashboard/app.js`).

**Spec:** `docs/superpowers/specs/2026-11-27-bots-managing-bots-design.md`

## Global Constraints

- Public repo: fixtures use generic slugs only (`acme`, `demo`, `data-analyst`); run `python3 -m unittest tests.test_no_usage_data` before every commit.
- Commit messages: plain, no `Co-Authored-By` trailer (the privacy guard rejects non-example emails in history).
- All bot data under the data root's `team/` (`~/.leobot/data` by default), owner-only, never in `bots/` or `skills/`.
- Role text (body) at most 8,000 characters; history kept to the newest 500 lines.
- Id = handle: lowercase slug `^[a-z0-9][a-z0-9-]*$`, fixed once created; new ids never `ceo`, `hq`, `cos`, `all`, `everyone`, `here`, `plan`, a skill name or a workflow name.
- `TEAM:` block: at most 12 operations, at most 4 `create`.
- `model:` only `auto`, `fast`, `strong`; `engine:` only an engine id `dashboard/engines/config.py` reports ready.
- Run the full suite with `python3 -m unittest discover -t . -s tests` (the `-t .` keeps tests off real data).

## Review Focus

- A hand-edited `team/bots/<id>.md` with broken frontmatter: `load_defs()` skips that file (shipped role reads as shipped), never crashes the server. Test in Task 1.
- Two cards in one thread, the first applied after the second was drafted against stale state: the second's apply-time check refuses with a reason, no partial write. Test in Task 5.
- An overlay naming a skill that no longer exists after an update: the skill is ignored on that card, routing still works. Test in Task 1.
- Owner deletes a custom bot that a topic channel lists as lead: the channel falls back to `cos` as lead, members drop the id. Test in Task 2.
- A `TEAM:` block inside a fenced code block or quoted text in the middle of a reply: only a block at the reply's end counts, mid-reply text stays as is. Test in Task 4.

---

### Task 1: Merge overlays and custom bots in `load_defs()`

**Files:**
- Modify: `core/bots.py` (`Bot`, `load_defs`, `Team.__init__`, `Team.to_api`)
- Test: `tests/test_bot_overlay.py` (new)

**Interfaces:**
- Produces: `Bot` gains `title: str = ""`, `custom: bool = False`, `edited: bool = False`. `load_defs(root=paths.CODE, data=None) -> dict[str, Bot]` (`data=None` means `ROOT`). `bots.BOTS_DIR = "team/bots"` relative to the data root. `bots.skill_clashes(defs) -> list[str]` (one line per skill held by two data bots). `Team.to_api()` rows gain `title`, `custom`, `edited`; `about` = `title` or the body's first line.

- [ ] **Step 1: Write the failing tests**

```python
class Overlay(unittest.TestCase):
    # setUp: tmp data root; helper write(rel, text) under it
    def test_shipped_only_when_no_data(self):
        d = bots.load_defs(data=self.root)
        self.assertFalse(d["cmo"].edited); self.assertFalse(d["cmo"].custom)
    def test_overlay_replaces_only_present_keys(self):
        self.write("team/bots/cmo.md", "---\nname: Brand Lead\n---\n")
        d = bots.load_defs(data=self.root)
        self.assertEqual(d["cmo"].name, "Brand Lead")
        self.assertIn("positioning", d["cmo"].skills)  # skills untouched
        self.assertTrue(d["cmo"].edited)
    def test_overlay_body_replaces_body(self): ...  # body present -> replaces
    def test_custom_bot_loads(self):
        self.write("team/bots/data-analyst.md", "---\nname: Data Analyst\ncustom: yes\nreports_to: research\nskills: market-sizing\ntitle: Numbers\n---\nRuns the numbers.")
        d = bots.load_defs(data=self.root)
        self.assertTrue(d["data-analyst"].custom); self.assertEqual(d["data-analyst"].title, "Numbers")
        self.assertEqual(d["data-analyst"].handle, "data-analyst")  # handle always = id
    def test_data_bot_wins_skill(self):
        # custom bot holds market-sizing (shipped on research): Team.owner -> data-analyst; research loses it
        t = bots.Team(bots.load_defs(data=self.root), {"data-analyst": True, "research": True})
        self.assertEqual(t.owner("market-sizing"), "data-analyst")
        self.assertNotIn("market-sizing", t.skills_of("research"))
    def test_two_data_bots_one_skill_lowest_id_wins(self): ...  # + skill_clashes() names it
    def test_broken_overlay_ignored(self):
        self.write("team/bots/cmo.md", "no frontmatter at all \x00")
        self.assertEqual(bots.load_defs(data=self.root)["cmo"].name, "CMO")
    def test_unknown_skill_in_overlay_ignored(self): ...  # skills: ghost-skill -> not in skills_of
    def test_custom_bot_cannot_shadow_cos_or_reserved(self): ...  # team/bots/ceo.md with custom: yes -> skipped
```

- [ ] **Step 2: Run** `python3 -m unittest tests.test_bot_overlay -v`. Expected: FAIL (`load_defs() got an unexpected keyword argument 'data'`).

- [ ] **Step 3: Implement.** In `load_defs`, after shipped defs: read `data/team/bots/*.md` sorted. A stem in shipped → overlay (frontmatter keys present replace; non-empty body replaces; `edited=True`; `custom:` and `handle:` ignored). A stem not shipped with `custom: yes` and a valid, non-reserved id → custom bot. Unreadable or frontmatter-less files are skipped. Handle is always the id. Unknown skills are dropped (check against `skill_loads.names()`). In `Team.__init__`, build `_owner` in two passes: first data bots (custom or overlay that lists the skill, in sorted id order, first wins), then shipped bots for skills not yet owned. `skills_of` then excludes skills owned elsewhere.

- [ ] **Step 4: Run** the new tests plus `tests.test_bots tests.test_domain_bots tests.test_paths_wiring`. Expected: PASS.

- [ ] **Step 5: Commit** `feat(bots): overlays and custom bots merge into the shipped team`

### Task 2: `core/bot_store.py`, owner writes and history

**Files:**
- Create: `core/bot_store.py`
- Test: `tests/test_bot_store.py`

**Interfaces:**
- Consumes: `bots.load_defs(data=)`, `bots._atomic_write`, `bots._write_private`, `rooms._load_topics/_save_topics`, `core.memory.memory_path`, `dashboard/engines/config.load/save`.
- Produces:
  - `BODY_MAX = 8000`, `HISTORY_MAX = 500`, `RESERVED_IDS = frozenset({"ceo","hq","cos","all","everyone","here","plan"})`
  - `id_problem(new_id: str, defs) -> str | None` (also refuses skill and workflow names)
  - `field_problems(bot_id: str, fields: dict, defs) -> list[str]` (keys: `name, icon, title, body, reports_to, skills, default_skill`; loop check on `reports_to`; `cos` reports to `ceo`; body ≤ BODY_MAX)
  - `create(bot_id: str, fields: dict, root) -> None` (writes `team/bots/<id>.md` with `custom: yes`)
  - `update(bot_id: str, fields: dict, root) -> dict` (overlay for shipped, rewrite for custom; returns the before values of the keys written)
  - `reset(bot_id: str, root) -> None` (shipped only: removes the overlay file)
  - `delete(bot_id: str, root, workspaces: list[str]) -> None` (custom only; drops memory files, `bot_instructions.json` keys, `engines.json` keys for the id, `state.json` entries, and channel membership; a channel led by the id gets `cos` as lead)
  - `duplicate(src: str, new_id: str, root) -> None` (fields copied, `skills` empty)
  - `record(card: str, ops: list[dict], root) -> None` / `history(root, bot_id=None) -> list[dict]` (`team/bots/history.jsonl`, newest last, trimmed to HISTORY_MAX)

- [ ] **Step 1: Write the failing tests**: `test_create_then_load`, `test_id_rules` (each of `cos`, `ceo`, `plan`, `positioning` (a skill), `Bad Id`, an existing id → a problem string), `test_reports_to_loop_refused` (`research` → `data-analyst` → `research`), `test_update_shipped_writes_overlay_and_returns_before`, `test_reset_removes_overlay`, `test_reset_refused_for_custom`, `test_delete_shipped_refused`, `test_delete_cleans_memory_settings_and_channels` (channel led by the bot → lead `cos`, member dropped), `test_duplicate_has_no_skills`, `test_body_over_8000_refused`, `test_history_trimmed_to_500`, `test_files_are_0600`.

- [ ] **Step 2: Run** `python3 -m unittest tests.test_bot_store -v`. Expected: FAIL (`No module named 'core.bot_store'`).

- [ ] **Step 3: Implement** with the frontmatter writer producing the same `key: value` lines `bots._parse` reads; files 0600 via `_write_private`-style mkstemp.

- [ ] **Step 4: Run** the test module. Expected: PASS.

- [ ] **Step 5: Commit** `feat(bots): owner-side bot store with history`

### Task 3: Owner endpoints and Team screen

**Files:**
- Modify: `dashboard/server.py` (`do_GET` `/api/bots`, `do_POST` next to `/api/bots/<id>/active`)
- Modify: `dashboard/app.js` (Team details near `botSetupHtml`, Team list)
- Test: `tests/test_bots_api.py` (new)

**Interfaces:**
- Consumes: Task 2 functions.
- Produces: `POST /api/bots/new {ws, id, name, body, reports_to?, title?, icon?}` (bot created, switched on in `ws` via `bots.set_active`), `POST /api/bots/<id>/edit {fields}`, `/api/bots/<id>/reset`, `/api/bots/<id>/delete {}`, `/api/bots/<id>/duplicate {new_id, ws}`, `GET /api/bots/history?bot=<id>`. All owner-only with `_authorized(require_origin=True)`; 400 with the problem line on refusal; each write is recorded in history with card `"owner"`. `GET /api/bots` rows carry `title`, `custom`, `edited`, and a `warnings` list from `skill_clashes`.

- [ ] **Step 1: Write the failing tests**: `test_new_bot_switched_on_only_here` (on in `acme`, off in a second workspace `demo`), `test_edit_skill_moves_and_lists_broken_templates` (response `moved_from: "research"`, `templates: [...]` for a saved template in `team/workflows/` whose step gives `market-sizing` to `research`), `test_invited_person_refused` (403), `test_reset_and_delete_rules`, `test_history_endpoint`.
- [ ] **Step 2: Run** `python3 -m unittest tests.test_bots_api -v`. Expected: FAIL (404s).
- [ ] **Step 3: Implement** endpoints. In `app.js` add to Team Details (owner only): Identity (name, icon, title), Role (textarea, `maxlength=8000`), Reports to (select of bots + CEO), Skills (multi-select; on save show the `moved_from` and `templates` lines), **Reset to shipped** when `edited`, **Duplicate**, **Delete** when `custom`; a **New bot** button in the Team header (id + name + role); a History list per bot. Reuse existing card classes.
- [ ] **Step 4: Run** the test module and `tests.test_engines_api`. Expected: PASS. Open the Team screen in the running app (`python3 dashboard/server.py`) and create, edit, reset and delete a bot once; note the result in the commit body.
- [ ] **Step 5: Commit** `feat(team): owner can create, edit, reset, duplicate and delete bots`

### Task 4: `TEAM:` block parse and check

**Files:**
- Create: `core/team_changes.py`
- Test: `tests/test_team_changes.py`

**Interfaces:**
- Consumes: `bots.load_defs`, `bot_store.id_problem/field_problems`, `rooms`, `dashboard/engines/config` (`ACCESS` order, `MODELS`, ready engines), `skill_loads.names()`.
- Produces:
  - `MAX_OPS = 12`, `MAX_CREATE = 4`, `NOTICE = "The team change did not hold up: {why}"`, `FRESH_THREAD = "Start a fresh thread for this change: this one has read outside content."`
  - `@dataclass(frozen=True) Op(kind: str, target: str, fields: dict)`; kinds `create`, `update`, `access`, `switch`, `channel`
  - `@dataclass(frozen=True) Change(title: str, why: str, ops: tuple)`
  - `extract(text) -> (clean: str, block: str | None)`: only a block that ends the reply (optionally fenced), mirroring `plans.extract`
  - `parse(block) -> Change` (ValueError, one-line reason). Fields per line split on `|` like step lines; `instructions:` maps to `body`, `instructions+:` to `body_append`; `scope: every` allowed on `access`, `model`, `engine`
  - `problems(change, proposer: str, team, ws: str, outside: bool, access_of: Callable[[str], str]) -> list[str]`: every rule in the spec's "The `TEAM:` block" section; self-change allowed keys exactly `name, icon, title, body, body_append, model`

- [ ] **Step 1: Write the failing tests** (generic `acme` fixtures):

```python
def test_parse_spec_example(self): ...           # 5 ops, kinds in order
def test_extract_only_at_end(self):
    clean, block = team_changes.extract("Here:\n```\nTEAM: x\n```\nmore text after")
    self.assertIsNone(block)
def test_too_many_ops_and_creates(self): ...     # 13 ops / 5 creates -> problem lines
def test_non_cos_changing_other_bot_refused(self): ...
def test_self_change_allowed_fields_only(self): ...  # gtm: model ok; skills/reports_to/access/switch -> refused
def test_access_above_proposer_refused(self): ...
def test_outside_refuses_access_body_and_create(self):
    bad = team_changes.problems(change_with_create, "cos", team, "acme", True, lambda b: "act")
    self.assertIn(team_changes.FRESH_THREAD, bad)
def test_unknown_skill_engine_model_refused(self): ...  # model: gpt-x -> refused
def test_channel_member_created_in_same_block_ok(self): ...
def test_reports_to_loop_refused(self): ...
```

- [ ] **Step 2: Run** `python3 -m unittest tests.test_team_changes -v`. Expected: FAIL (`No module named 'core.team_changes'`).
- [ ] **Step 3: Implement.** Check order: parse limits, proposer rights, outside rule, then per-op field checks against a copy of `defs` with earlier ops applied in memory (so op 5 sees the bot op 1 creates).
- [ ] **Step 4: Run** the module. Expected: PASS.
- [ ] **Step 5: Commit** `feat(team): parse and check TEAM blocks`

### Task 5: Apply and Undo

**Files:**
- Modify: `core/team_changes.py`
- Test: `tests/test_team_changes.py` (class `ApplyUndo`)

**Interfaces:**
- Consumes: Task 2 writers, `bots.set_active`, `rooms.save_topic`, `engines.config.set_choice(name, value, scope, root)`.
- Produces: `apply(change, proposer, ws, root, outside, access_of) -> list[dict] | str` (the history ops, or a refusal line; re-runs `problems` first, under one module lock; on any write error restores the files written so far). `undo(card: str, root) -> str | None` (None when restored, else the line saying what changed since). History op shape: `{"op": kind, "target": id, "file": rel_path, "key": key, "before": v, "after": v}`.

- [ ] **Step 1: Write the failing tests**: `test_apply_all_or_nothing` (op 3 refers to a bot deleted after drafting → nothing written), `test_stale_second_card_refused`, `test_undo_restores_each_store` (body overlay, `engines.json` model, `state.json` switch, channel members), `test_undo_refused_after_later_change`, `test_undo_create_only_while_unused` (memory line written → refusal pointing to Delete), `test_undo_new_channel_only_while_empty`, `test_skill_move_needs_no_source_overlay`.
- [ ] **Step 2: Run** `python3 -m unittest tests.test_team_changes -v`. Expected: FAIL on the new class.
- [ ] **Step 3: Implement.** A created bot's "unused" means: no memory file entries and no chat message with `bot == id`.
- [ ] **Step 4: Run** the module. Expected: PASS.
- [ ] **Step 5: Commit** `feat(team): apply team changes atomically, undo from history`

### Task 6: Turn wiring, card and endpoints

**Files:**
- Modify: `dashboard/server.py` (cut point next to the `PLAN` loop at the `plans.extract` call; context assembly next to `workflow_turns.plan_rule`; new `_team_change_post`)
- Modify: `dashboard/workflow_turns.py` (only if a shared helper for the stored-card lock fits; else none)
- Modify: `dashboard/app.js` (render `m.team` like `planCard`)
- Modify: `dashboard/chat_store.py` (`kept()` keeps a message whose only content is a team card)
- Test: `tests/test_team_change_turns.py` (same harness as `tests/test_workflow_turns.py`)

**Interfaces:**
- Consumes: Task 4 `extract/parse/problems`, Task 5 `apply/undo`.
- Produces: message field `m["team"] = {"title","why","block","bot","status": "offered"|"applied"|"rejected","outside": bool,"card": "<chat>:<msg>"}`; `POST /api/team-change/approve|reject|undo {chat, msg}` (owner only; approve reads the block from the stored message, works once; reject returns `{"ok", "bot"}` like `reject_plan`); context rule `TEAM_RULE` for `cos` and `SELF_RULE` for every other bot on owner turns that may carry a plan (`plan_turn`), never on shared threads, invited people, jobs or workflow steps.

- [ ] **Step 1: Write the failing tests**: `test_cos_block_becomes_card`, `test_block_cut_from_every_reply_teammate_dropped`, `test_bad_block_notice` (text starts `The team change did not hold up:`), `test_job_and_step_and_shared_drop_block`, `test_outside_thread_refuses_create` (thread record `outside: True`), `test_approve_once_then_applied`, `test_reject_returns_bot`, `test_undo_endpoint`, `test_rules_in_context_for_owner_turn_only`.
- [ ] **Step 2: Run** `python3 -m unittest tests.test_team_change_turns -v`. Expected: FAIL.
- [ ] **Step 3: Implement.** `outside` for the check is `bool(turn.outside) or bool(rec.get("outside"))`. `access_of(b)` is `engines.config.access(ws, b)`. Card shows per op a before/after line, the role-text diff (`difflib.unified_diff`, at most 40 lines; full text for `create`), and marks access raises and skill moves (with the saved templates a move breaks, same list as Task 3's `templates`); buttons only for the owner.
- [ ] **Step 4: Run** the module and `tests.test_workflow_turns`. Expected: PASS. Check the card once in the running app.
- [ ] **Step 5: Commit** `feat(team): TEAM blocks become approval cards with Undo`

### Task 7: Setup by chat

**Files:**
- Modify: `dashboard/server.py` (rule text next to `TEAM_RULE`)
- Test: `tests/test_team_change_turns.py` (class `Setup`)

**Interfaces:**
- Produces: `NEW_BOT_RULE` (in `TEAM_RULE`: before drafting a `create`, ask at most three short questions, what it is for, who it reports to, what it may touch, unless the request answers them) and `SETUP_RULE` (on a bot whose body is empty, or a DM message starting `/setup`: ask a few questions, then propose a self-change block). `/setup` is reserved like `/plan`: `skill_loads` refuses a skill named `setup`.

- [ ] **Step 1: Write the failing tests**: `test_setup_rule_on_empty_body_bot`, `test_slash_setup_in_dm_adds_rule`, `test_setup_rule_absent_otherwise`, `test_setup_name_reserved`.
- [ ] **Step 2: Run**. Expected: FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run**. Expected: PASS.
- [ ] **Step 5: Commit** `feat(team): setup by chat for new bots`

### Task 8: Item 1 fixes

**Files:**
- Modify: `core/workflows.py` (`_parse_step`, `verdict`, `advance`, new `answer`), `core/plans.py` (`parse`), `dashboard/workflow_turns.py` (`PLAN_RULE`, `_instructions`, `prepare`), `dashboard/server.py` (paused-run answer routing)
- Test: `tests/test_workflows.py`, `tests/test_workflow_turns.py`

**Interfaces:**
- Produces: `workflows.parse_lines(lines, need_skill=True, fix_self_checker=None)`, where `fix_self_checker` is a `Callable[[str], str | None]` (maker → replacement checker) used only by plan parsing; `Step` gains `fixed_checker: bool = False`. `verdict(text) -> (state: "pass"|"weak"|"ask", notes)`. Run record gains `asked: str` (the open question). `workflows.answer(run, text) -> dict` (adds `Owner's answer to "<q>": <text>` to the brief, clears `asked`, sets `phase` to `weak_phase(step)`, status running, `retried` unchanged).

- [ ] **Step 1: Write the failing tests**:

```python
def test_plan_self_checker_becomes_manager(self):
    # gtm reports to cmo: "checker: gtm" on a gtm step -> checker cmo, fixed_checker True
def test_plan_self_checker_on_cos_becomes_none(self): ...
def test_workflow_file_self_checker_still_refused(self): ...
def test_check_ask_pauses_without_retry(self):
    run = workflows.advance(wf, run_in_check, {"replies": [("product", "ASK: Which city?")]}, 0)
    self.assertEqual((run["status"], run["asked"], run["retried"]), ("paused", "Which city?", False))
def test_maker_ask_pauses_like_check(self): ...
def test_owner_answer_resumes_into_work_phase(self): ...   # server: next owner message in thread -> no ordinary reply, tick runs
def test_continue_still_resumes_without_answer(self): ...
def test_plan_rule_asks_for_few_steps_and_last_step_checker(self):
    self.assertIn("four or fewer", workflow_turns.PLAN_RULE)
def test_check_turn_not_escalated(self): ...              # model reason of a check turn is not "explicit-skill"/"edit-turn" unless the checker's model is pinned
```

- [ ] **Step 2: Run** `python3 -m unittest tests.test_workflows tests.test_workflow_turns -v`. Expected: the new tests FAIL.
- [ ] **Step 3: Implement.** Plan card shows `checker changed to @<id>` for fixed steps. `_instructions` check phase ends: "Reply with one line, PASS, WEAK: <what is missing>, or ASK: <one question> when only the owner can give a missing fact." Maker phases get the same `ASK:` line next to `BLOCKED:`. `PLAN_RULE` adds: the fewest steps that cover the request (four or fewer unless it needs more); a checker only on a gated step or the last step; consult only when a step crosses areas; ask the owner first, or state an assumption in the brief, when a fact every step needs is missing.
- [ ] **Step 4: Run** full suite `python3 -m unittest discover -t . -s tests`. Expected: OK.
- [ ] **Step 5: Commit** `fix(workflows): checkers ask instead of stalling, self-checkers corrected in plans, leaner plans`

### Task 9: Evals and docs

**Files:**
- Modify: `evals/cases/turns.json`, `evals/turns.py` (`_EQUAL` gains `team_card`), `evals/cases/live.json`
- Modify: `docs/guide.md` (new section "Changing your team" after "Add-on bots"), `docs/security.md` (team changes line)
- Test: `tests/test_evals.py`

- [ ] **Step 1: Add offline cases** (`category: "team"`): new bot card, skill move card, self model change card, refused access raise, refused create after outside content, channel with new member, plain request with no block (`team_card: false`). Add `tests/test_evals.py::test_team_cases_pass` running `run_all` on the `team` category.
- [ ] **Step 2: Run** `python3 -m unittest tests.test_evals -v` and `python3 -m evals`. Expected: all team cases pass.
- [ ] **Step 3: Add live cases** to `live.json`: two `acme` requests for a new bot or a model change (expect a card), two ordinary requests (expect none). Do not run live here: a billed run needs the owner's go-ahead.
- [ ] **Step 4: Write the docs sections**; run `tests.test_no_usage_data`. Expected: OK.
- [ ] **Step 5: Commit** `test(evals): team change cases; docs: changing your team`

### After the tasks

- Billed runs, only after the owner's go-ahead: `python -m evals --live` (team cases) and `python -m evals --compare --plan --engine claude-code` on the item 1 cases; targets in the spec (plan cost ≤ 3x single, wins not below item 1's 5/9).
- Branch, PR, CI, resolve review threads, squash-merge, pull `main`, delete branch.
