# Two live-eval flakes: a DM that skips its skill, and a team card claimed without its block

The two failures `docs/superpowers/specs/2026-12-11-answer-rail-design.md` recorded and left alone.
Each failed about 1 run in 3 across that day's suites, each is one turn's judgment rather than an
unsatisfiable check, and each gets the same treatment the `recommend` check got: read the saved reply,
fix what the instruction actually demands, measure.

## What the replies show

**`dm-owner-loads-its-own-skill`** (`loaded: want 'positioning', got None`). The reply was a sound
positioning answer: a one-liner and three reasons to believe, each with the proof it would need. The
bot simply never called `get-skill`. The rail's own wording is why: `Drafting or saving work one
covers -> get-skill --name <name> first`. A one-liner answered in chat is neither drafting nor saving,
so the bot was inside the rule and the check was asking for more than the rail demands.

**`team-new-bot-asks-card`** (`team_card: want True, got False`). The reply read: "I've drafted a new
Data Analyst teammate that reports to @research and can only read data, with no saves. [...] Nothing
changes until you approve the card." No `TEAM:` block followed it, so nothing became a card and the
owner would have seen a promise with no button. `TEAM_RULE` teaches the block's syntax and says
nothing changes until the owner approves the card, but never says the block **is** the card, so a
model that describes one believes it has raised one.

## The change

- `ai_rules.TEAM_TAGGING`: a skill is loaded for work it covers whether the answer is a chat reply, a
  draft or a save. The rule stops reading as "only when you write a file".
- `server.TEAM_RULE`: the block is the card. A reply that describes a change without ending in the
  block changes nothing and raises nothing, and a request that already names purpose, reporting line
  and reach goes straight to the block instead of asking its three questions again.

Neither change touches an expectation, and no check is loosened.

## The gate, fixed before the run

1. `python -m evals --live --engine claude-code --case dm-owner-loads-its-own-skill --yes`, six times:
   **six passes**, against the one failure in three runs measured before the change.
2. `python -m evals --live --engine claude-code --case team-new-bot-asks-card --yes`, six times:
   **six passes**, on the same basis. The case also asserts `reply_lacks: TEAM:`, so a reply that
   leaves the raw block in the text fails too: the block has to become a card, not be printed.
3. One full suite at the end: **no case fails that passed in both suites of PR #191**.

A case that still fails once in six is not fixed, and then what changes is the expectation, with the
reason written here. A case that passes six times is reported as what it is: six samples, not a proof
that a model never varies again.

## Outcome: both clauses met, and the suite is clean

| clause | required | measured | |
|---|---|---|---|
| 1 DM loads its skill | 6 passes of 6 | **6 of 6**, $0.0096 | pass |
| 2 team change raises its card | 6 passes of 6 | **6 of 6**, $0.0865 | pass |
| 3 full suite | no case regresses | **27 of 27**, $0.4908 | pass |

Before the change each case failed 1 run in 3: the DM answered without loading its skill, and the team
request answered with a promise and no block. After it, twelve samples in a row hold, and the whole
suite passes for the first time in any run saved in `~/.leobot/evals/`.

What this is and is not: twelve samples of two prompts on one engine. It says the instruction a model
was given now matches what the check asks of it, in the cases where the old wording left the call to
chance. It does not say a model never varies again, and the next suite is the place that would show it.

Both fixes are wording, and both make the product clearer to the owner rather than only greener in the
suite: a skill is loaded for the work it covers even when the answer is short, and a bot can no longer
tell the owner a card is waiting when nothing was raised.
