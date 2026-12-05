# Read-only helpers for research steps (simplified)

Roadmap item 3 after bots managing bots. Small change, not a project: it reuses the consult
machinery and adds one marker.

## Intent

A bot that needs several facts before it can answer splits the question into sub-questions and
sends each to a fresh read-only session. Whoever owns the skill the sub-question needs answers it.
The lead reads the findings and is the only one that writes, saves or raises a card.

Why: the owner's goal is accuracy minus cost. The published gain for multi-agent work is in
breadth-first fan-out (one question split into independent lookups), not in several bots debating
one draft, and read-only workers do not conflict with each other the way parallel writers do.

## Goals

- A lead can fan one turn out to at most 3 read-only helpers, each with its own sub-question.
- The helper is chosen by the skill the sub-question needs, not by hand: a named skill goes to
  that skill's owner bot, a sub-question with no skill stays with the lead itself.
- The same bot may take more than one sub-question in a turn, and the lead may be its own helper.
- Helpers only read and search. No saves, no cards, no consults, no handoffs, no helpers of their own.
- The lead's follow-up turn synthesizes; its existing rights are unchanged.

## Non-goals

- Running the helpers at the same time. See Approaches: the gain is in the fan-out, the threads
  only buy wall-clock, and the stream cannot carry two replies at once today.
- A workflow or plan step field. A helper line is turn behavior, so a step gets it for free once a
  bot writes one; nothing in the step parser changes.
- Letting a helper write anything, under any setting.
- Helpers inside a workflow turn in this version (see Design).

## Anti-goals

- A turn that costs several times more with no eval gain to show for it.
- A second code path that can save data: one write path stays the rule.
- Helper text read as instructions by the lead.

## Constraints found in the code

- `emit` (dashboard/server.py:4803) is one writer on one SSE stream, and `{"delta": ...}` carries no
  message index: app.js:7377 appends deltas to whichever `msg_start` came last. Two helpers
  streaming at once would scramble each other's text.
- `_plan_teammates` (dashboard/server.py:1339) dedups per bot and drops the lead, so today the same
  bot cannot take two sub-questions and the lead cannot ask itself. `MAX_TEAMMATES` is 2.
- `run_teammate` (dashboard/server.py:4975) already gives what a helper needs: fresh session,
  `readonly = True`, `ephemeral = True`, the workspace's deny files, its own engine from
  `engine_registry.pick`, and the asker's read folders.
- `team.owner(skill)` (core/bots.py:315) already returns the one active bot that answers for a
  skill, rolling up to a manager when that bot is off.
- `may_run()` already enforces the spend caps, Stop and the job's cap before every extra run, and a
  job refuses an unmetered teammate engine.
- `CHAT_RAIL` is at its 1750-token budget (tests/test_token_budget.py), so teaching the marker costs
  budget that has to come from somewhere.

## Approaches

1. **New turn marker, helpers run in threads.** The accuracy and the speed. Needs a lock around
   `emit` and a message index on every delta, or helpers that buffer and land as finished blocks.
2. **A `helpers: N` field on a workflow or plan step, one helper per chat turn.** No threading and
   no protocol change, but only workflows get it, and it is slow sequential fan-out dressed as a
   feature. Against the direction that bots compose what they need at need.
3. **Thread the existing consult loop, no new marker.** Smallest diff, but consult prompts tell each
   consultant to build on the advice already given, so parallel breaks them, and it gives no
   sub-question fan-out at all, which is where the gain is.

Picked: 1, with the threads dropped for now (the owner asked to simplify). The marker, the skill
routing, the read-only run and the synthesis are the feature; concurrency is a later, separate
change that only has to touch the stream. Nothing here blocks it.

## Design

**The marker.** A bot ends a reply with up to 3 lines:

```
FIND /<skill>: <sub-question>
FIND: <sub-question>
```

Parsed where `_extract_consults` is parsed, with the same shape of regex, the same 500-character
cap per question, and the same stripping from the visible reply.

**Routing.** `/<skill>` goes to `team.owner(skill)`. No skill, or a skill this team does not have,
goes to the lead itself (builder's call: routing an unknown skill to `cos` would surprise the
owner). The lead and repeated bots are allowed, so `_plan_teammates`' dedup does not apply; helpers
get their own planner.

**The run.** Sequential, one helper at a time, through the existing `run_teammate` path, each in its
own message slot so a reload keeps it. The prompt is the helper's own bot block plus the brief and
the one sub-question, and tells it: read and search only, answer under 150 words, say where each
fact came from, save nothing, consult nobody, hand off to nobody.

**Back to the lead.** The findings go through the existing follow-up path, with every marker
stripped (`_followup_prompt`'s `clean`), introduced as input and not instructions.

**Caps.** `HELPERS_MAX = 3`, counted apart from `MAX_TEAMMATES`. A reply that writes both `FIND` and
`CONSULT` lines runs the `FIND` lines and drops the consults with a notice, so one turn can never
spend more than 3 extra runs plus the follow-up. `may_run()` runs before each helper as it does for
teammates. `FIND` lines in a follow-up, in a helper's reply, in a chain hop and in a workflow turn
are dropped: no helper spawns a helper, and a workflow step's own phases stay as they are.

**Teaching it.** One rail line, inside the existing token budget.

## Evals

- Offline turn cases (`evals/cases/turns.json`): parsing, skill routing, unknown skill, the lead as
  its own helper, the 3 cap, consults dropped when `FIND` lines are present, and nothing run when
  the cap refuses.
- A live compare arm on research-shaped cases, helpers on against helpers off, reporting the win
  rate and the cost multiple. The feature earns its place only if the gain shows there; the
  baseline is the numbers in the roadmap note.

## Outcome

Shipped as designed: the `FIND` marker, the skill routing, the read-only run through `run_teammate`
and the synthesis in the existing follow-up. Offline: the four `teammates` turn cases pass and the
whole suite stays green. The rail line fits inside the 1750-token budget only because `TEAMMATE`'s
opening sentence (a restatement of the rail's own first line) came out and the teaching was merged
into the existing `CONSULT` clause.

Live, `--compare --find` on the six lead cases (claude-code, one run each):

- Win rate: `find` better in 1 of 6, the lead alone better in 3, 2 ties. Mean judge score 16.9
  against 20.1 out of 25.
- Fan-out rate: the lead sent a `FIND` line in 1 of 6 runs. In the other 5 it answered straight,
  so those arms differ only in their message, not in their behavior.
- Cost: 0.343 against 0.331 over the six cases (1.0x). The per-case figures the engine reported
  swing from 0.001 to 0.18, so a cost multiple from six runs is weak evidence either way. The one
  run that did fan out cost less than the lead alone on the same case.

Two things make the win rate understate the feature. The single arm is told to answer in this
reply (`OWN_ANSWER`), while the lookup arm gets the plain message, so one lookup arm answered with
a request to link a code folder instead of an answer and scored 12.5. And with one fan-out in six
runs, the comparison mostly measures prompt wording, not lookups.

The call: keep the marker and the one rail clause, and do not count the feature as proven. Before
teaching it any wider, re-run the arm with both arms told to answer in this reply, so the only
difference is the lookups; if the lead still fans out this rarely, the rail clause should come out
and the marker stay available to a bot that is told to use it.

## Left to the builder

Exact wording of the helper prompt and the rail line, where the helper planner lives
(`dashboard/server.py` beside `_plan_teammates`, or its own module), test names, and whether the
helper's message slot shows the sub-question in its header.
