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
