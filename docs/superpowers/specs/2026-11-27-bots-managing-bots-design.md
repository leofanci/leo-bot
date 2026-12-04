# Bots managing bots: design

Status: draft. Item 2 of the orchestration work after phase 5, after `2026-11-24-workflows-at-need-design.md`.

## Intent

Bots in comparable agent apps are personal: each has its own identity, standing instructions, model, skills and tools, and new ones can be made at any time, by the owner or by a lead bot. Leo Bot's team is a fixed set of twelve roles that ship with the code (`bots/*.md`). The owner can switch them on or off and set engine, model, access and short standing instructions per workspace, but cannot add a bot, rename one, rewrite its role or move a skill. No bot can change the team at all.

With this change every bot becomes editable, the owner can make new bots, and the Chief of Staff can propose team changes (new bots, edits, model and access changes, topic channels) on one approval card, the same way a plan is proposed today. The general agent builds the team a request needs, instead of the request waiting for a role someone shipped.

The same work fixes three findings from item 1: per-step checkers stall a run when the brief lacks a fact, drafted plans name a step's own bot as its checker and are refused, and a drafted plan costs about six times a single answer.

Measure of success: accuracy minus cost, as in item 1. Team changes cost nothing on requests that do not ask for them, and the item 1 fixes lower plan cost without lowering plan wins.

## Goals

- Every bot is editable: name, icon, title, role text, reporting line, skills, default skill. Shipped roles and custom bots alike. The id (which is also the `@handle`) is fixed once a bot exists.
- The owner creates, edits, duplicates, resets and deletes bots from the Team screen.
- The Chief of Staff (`cos`) proposes team changes in a reply; the owner approves them on one card.
- Any bot may propose changes to itself: name, icon, title, role text, model. Nothing else (no access, engine, skills, reporting line or switch).
- New bots ask the owner a few questions before `cos` drafts them (setup by chat).
- Applied team changes keep a history with Undo.
- Item 1 fixes: checker asks instead of stalling, self-checkers are corrected instead of refused, plans cost less.

## Non-goals

- Groups or departments as a structure separate from channels. Topic channels (`<ws>/t-<name>`) already hold members and a lead; the org chart (`reports_to`) already says who leads whom.
- Per-bot tool lists beyond today's access levels and linked folders.
- Per-bot spending caps (the spend ledger still has no per-bot rows).
- Importing skills from outside sources, or a bot writing new skill files.
- Bots deleting bots. Deletion stays an owner action on the Team screen.
- Changes to the workflow format or runner beyond the item 1 fixes below. Workflows stay independent of channels; a run still happens in one thread.

## Anti-goals

- A team change that applies without the owner's click. Every change a bot proposes waits on the card, including creation (a new bot's role text is standing instructions).
- Outside content steering the team: a block drafted after a web page, app read or other outside content never raises access and never changes instructions or role text.
- Shipped updates silently lost: a field the owner never touched keeps following the code.
- Two bots answering for one skill: routing stays deterministic.
- Bot definitions or names in the tracked repo: custom bots and edits live only in the data folder.

## Approaches considered

Storage:

1. **Copy everything to data.** On first run the twelve roles are copied into the data folder and become the owner's records, as comparable apps do. Every field is the owner's, but later fixes to a shipped role never reach an installed copy.
2. **Overlay (chosen).** Every bot reads as the owner's. A shipped role keeps only the changed fields in the data folder and reads the rest from the code; a custom bot is a full record in the data folder. Updates reach untouched fields, and "Reset to shipped" drops the overlay. Matches how standing instructions and engine settings already layer.
3. **Split.** Shipped roles stay fixed and only custom bots are editable. Smallest, but the main roles stay impersonal.

How bots propose changes:

1. **`TEAM:` block in the reply, one card (chosen).** Same pattern as the `PLAN:` block: the server cuts the block, checks it, and shows a card the owner approves. No extra model call, no tool round trip, works on every engine.
2. **An osctl command per change** (`create-bot`, `update-bot`), saved when the reply ends like `propose-job`. Stricter input, but one card per command, osctl access needed in the turn, and a second syntax for one change set.
3. **Apply at once with Undo**, as some comparable apps do. Faster, but instruction, model and access changes must wait for approval here.

## Storage

All in the data folder (`~/.leobot/data` by default), owner-only, denied to bots and to `osctl read-file` like the rest of `team/`:

- `team/bots/<id>.md`: one file per custom bot, same frontmatter and body as `bots/*.md`, plus `custom: yes`.
- `team/bots/<id>.md` for a shipped id: an overlay. Only the frontmatter keys present (and the body, when present) replace the shipped values. An empty overlay file is removed.
- `team/bots/history.jsonl`: one line per applied card, owner-only, kept to the newest 500 lines. Per operation it stores the stored values before and after, wherever they live (bot file, `team/engines.json`, `state.json`, `rooms.json`), so Undo is one generic restore, not per-operation logic.

`load_defs()` becomes the merge: shipped definitions from the code, overlays applied by id, then custom bots. Every caller keeps its signature.

Rules:

- **Id = handle:** a bot's id is its `@handle`, a lowercase slug, unique across shipped and custom bots, fixed once the bot exists. Never `ceo`, `hq`, `cos` for a new bot, never a reserved name (`all`, `everyone`, `here`, `plan`, a skill name or a workflow name). The display name changes freely. Keeping id and handle one value means mentions, `HANDOFF`, `CONSULT`, workflow `bot:`/`checker:` fields and saved templates keep resolving as today, with no rewrite on rename.
- **Title:** a new frontmatter key `title`, the one line shown in rosters. When unset it falls back to the body's first line, as `about` does today.
- **Role text:** the body, at most 8,000 characters. The existing per-workspace standing instructions (`team/bot_instructions.json`, 2,000 characters each) stay as they are and still apply after the role text.
- **Reporting line:** `reports_to` must name an existing bot or `ceo` and must not make a loop. `cos` always reports to `ceo`.
- **Skills, one owner each, data first:** a skill named on a custom bot or in an overlay belongs to that bot, and the shipped card that also lists it drops it from its effective skills. Moving a skill therefore writes only the receiving bot; the source needs no overlay. This holds through Reset to shipped (the source stays without the skill), through a code update adding the skill to a shipped card (the data bot keeps it), and through deleting the custom bot (the skill returns to its shipped card, else to `cos`). Two data bots never hold one skill: the check refuses it at write time, and on a hand-edited clash the lowest id wins and the Team screen shows a warning. A skill named on no card goes to `cos`, as today. Shared skills (`SHARED_SKILLS`) stay on no card.
- **Skill moves and saved templates:** templates are not rewritten. The card lists the saved workflow templates whose steps give the moved skill to the old owner, since those steps will fail their check until edited.
- **Add-on flag:** a custom bot is not an add-on. It starts switched on in the workspace where it was created and off in every other workspace.
- **`cos`:** editable, never deletable, never switched off.
- **Delete (owner only):** a custom bot's file goes; its memory, standing instructions and engine keys go too; workflow templates that name it fail their check until edited, as for a switched-off bot. A shipped bot cannot be deleted, only reset and switched off.
- **Duplicate:** a new custom bot with the source's fields and no skills (one owner per skill).
- **Workflow steps:** a drafted plan or a saved template may name custom bots like any other.

## The `TEAM:` block

Only `cos` proposes changes to other bots or to channels. Any bot may propose changes to itself. A reply carries at most one block, at its end, cut out by the server like `PLAN:`, `START:` and `APPROVAL:` lines:

```
TEAM: <short title>
why: <one line the owner reads>
1. create: data-analyst | name: Data Analyst | reports_to: research | skills: market-sizing | model: strong | instructions: <role text>
2. update: cmo | model: fast | instructions+: <text appended to the role text>
3. access: data-analyst | level: ask
4. switch: support | on: no
5. channel: t-launch | lead: gtm | members: gtm, social, data-analyst
```

- Operations: `create`, `update` (any editable field; `instructions:` replaces the role text, `instructions+:` appends), `access` (per workspace, this workspace by default, `scope: every` for all), `switch` (on or off in this workspace), `channel` (create a topic channel or set its lead and members in this workspace).
- `model:` takes `auto`, `fast` or `strong`, the existing tiers. `engine:` takes an engine id the owner already set up. The block never names raw model ids. Both are stored where they live today, `team/engines.json`, with the same scope rule as `access`: this workspace by default, `scope: every` for the machine-wide key. On `create` they apply the same way.
- At most 12 operations and 4 new bots per block.
- One check runs before the card shows: names unique and valid, `reports_to` valid with no loop, skills exist, engines ready, channel members active (or created in the same block), and the proposer allowed. A block that fails shows the notice "The team change did not hold up: <reason>". No card.
- Refused outright: a bot other than `cos` changing another bot or a channel; a bot's self-change outside its allowed fields; access above the proposer's own level; access, role text or instruction changes (a `create` carries role text) in a thread marked as having seen outside content (`dashboard/taint.py`, the existing thread mark, which never clears: the owner starts a fresh thread for such a change, and the notice says so); any block in a shared thread, an invited person's turn, a job run or a workflow step.

## The card

- One card per block, stored on the message like the plan card, never an `approvals` card.
- Per operation, a before and after line, with a short line diff for role text and the full text for a new bot. Access raises and skill moves are marked.
- **Approve** applies every operation together, or none when the check fails again at apply time (a bot renamed or deleted since the draft). The server reads the block from the stored message, never from the browser. The card works once and then shows "Applied" with **Undo**.
- **Reject** takes an optional note that goes to the bot as the owner's next message, as for plans.
- **Undo** restores the values recorded in history for that card, only while every one still holds the value the card set; otherwise it says what changed since and does nothing. Two operations need more than a restore:
  - `create`: Undo deletes the new bot only while it has no memory and no turns; otherwise it refuses and points to Delete on the Team screen.
  - `channel` that made a new channel: Undo removes it only while it has no messages; otherwise it restores nothing for that channel and says so. A members or lead change on an existing channel restores the old values.
- Only the owner sees the buttons. Applying a change is the approval; no second card.

## Setup by chat

- When the owner asks `cos` for a new bot, `cos` asks up to three short questions (what the bot is for, who it reports to, what it may touch) unless the request already answers them, then drafts the `TEAM:` block.
- A bot whose role text is empty, or a bot DM that starts with `/setup`, gets a setup rule on its card: ask the owner a few questions, then propose changes to itself with a `TEAM:` block.
- The rule is text in the bot's instructions, not a workflow.

## Owner screens

- Team, bot Details: Identity (name, handle, icon, title line), Role (the body), Reports to, Skills (with the move warning), next to the existing Setup section (engine, model, access, standing instructions). Shipped bots show "Edited" and **Reset to shipped** when an overlay exists.
- Team: **New bot** (name and role text are enough; the rest has defaults), **Duplicate**, **Delete** on custom bots.
- History: the list of applied changes with Undo, per bot.

## Item 1 fixes

**Checker stalls.** A checker that finds a fact missing that only the owner can give replies `ASK: <one question>` instead of `WEAK`. The run pauses at once with the question on the run bar, without using the step's retry. The owner's next message in the run's thread, whatever it says, is the answer: it gets no ordinary bot reply, it is added to the run's brief as the owner's answer, and the step goes back to the maker's work phase for that step (the phase a weak check retries today) and then to the check. Continue still resumes without an answer, as for any pause. The step's maker may end with the same `ASK:` line instead of `BLOCKED:` when the missing piece is a fact, not work. The plan rule also tells the drafting bot to ask the owner first, or to state an assumption in the brief, when the request leaves out a fact every step needs.

**Self-checkers.** In a drafted plan (never in a workflow file), a step whose checker is its own bot is corrected instead of refused: the checker becomes the maker's manager, or none when the maker is `cos` or the manager is switched off. The card marks the change. Workflow files keep the strict check.

**Plan cost.** The plan rule asks for the fewest steps that cover the request (four or fewer unless the request needs more), a checker only on a gated step or the last step, and no consults unless a step crosses areas. A checker turn runs on the fast tier unless the bot's model is pinned. `evals --compare --plan` shows whether plan wins hold at the lower cost; the target is plan cost at most 3x a single answer with no fewer wins than item 1.

## Eval

- Offline (`leobot eval`): `TEAM:` blocks parse, check and refuse as specified, on generic `acme` fixtures: a new bot, a skill move, a self-change, a refused access raise, a refused block after outside content, a channel with a new member.
- Live: a few `acme` requests asking for a new bot or a model change produce a valid card; a few ordinary requests produce no `TEAM:` block (target zero).
- Rerun `--compare --plan` on the item 1 cases for the fixes above.

## Safety

- Team files stay owner-only. Bots change the team only through a card the owner applies.
- The block is parsed only from the owning bot's own reply text, never from teammates, tool output, web pages or app reads.
- Access never rises past the proposer's own level, never on a bot's own change, and never after outside content. Instruction and role text changes are refused after outside content.
- New bots start at `ask` unless the card sets more and the owner approves it.
- Shared threads, invited people, jobs and workflow steps never carry a `TEAM:` block.

## Decisions

- Every bot is editable except its id, which is also its handle; storage is an overlay over the shipped roles plus full records for custom bots, all in the data folder.
- No groups: topic channels and the org chart cover it.
- Only `cos` proposes changes to other bots and to channels; any bot may propose changes to itself, except its access.
- All proposed changes wait on one card; Undo after.
- Deletion is owner-only.
- The three item 1 findings are fixed here.

## Implementation calls

- A skill has one owner; data bots win over shipped cards; adding it to a bot moves it.
- Id equals handle and never changes.
- `model:`/`engine:` scope as `access`.
- History is a generic before/after store; Undo of a create or a new channel only while unused.
- Outside content means the existing thread mark.
- The owner's answer to `ASK:` gets no ordinary reply and reruns the maker's phase.
- Custom bots start on only in the workspace where they were made.
- Role text up to 8,000 characters; history kept to 500 lines.
- `ASK:` as the checker's and maker's missing-fact line; the owner's answer joins the brief.
- Self-checker becomes the maker's manager in drafted plans only.

## Left to the builder

Exact instruction wording, card layout, endpoint names, how the merge in `load_defs()` caches, how history lines are shaped, the eval cases' content (generic `acme` fixtures only), and where in the turn path the block is cut.
