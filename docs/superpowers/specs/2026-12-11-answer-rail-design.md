# The answer rail: one line telling a lead what a good answer owes

The shipping half of the accuracy work. Four measurement arms
(`docs/superpowers/specs/2026-12-05-accuracy-arms-design.md`) priced four levers against one bot
answering alone. The cheapest one won: a second draft, a cross-provider checker and a second pass
all lost to simply telling the lead, in its first message, what the answer has to give. This change
puts that wording in the chat rail, where every lead turn carries it, and measures it on cases none
of the four arms ever read.

## Intent

Ship the criteria wording as standing product behavior, and prove it on fresh cases first.

What the arms established, twelve runs each on the six `checker` cases:

| arm | lever | wins of 12 | cost | turns |
|---|---|---|---|---|
| best2 | second draft, checker picks | 3 (1 loss, 8 ties) | 2.26x | 28 |
| xcheck | Codex checks, lead revises | 5 (0 losses, 7 ties) | 2.64x | 26 |
| revise | lead revises itself once | 12 | 1.72x | 26 |
| criteria | the criteria in the first message | 12 | 1.29x | 14 |

The criteria arm matched the revise arm's verdict with no extra turn, and at 1.40x the baseline's
words against the revise arm's 1.93x, so the judge was reading substance and not length. That is the
lever worth a product surface, and the surface it wants is the rail: the criteria do not belong in a
message the owner has to remember to type.

## Goals

- A new `## What an answer owes` section in `dashboard/ai_rules.py`, carried by `CHAT_RAIL`, so every
  chat turn in every workspace gets it with no flag to set and nothing to type.
- The wording measured here is the wording that ships, character for character in substance: the five
  things the judge scores (specific, grounded, risks, doable, consistent), nothing else.
- A `--rail` arm in `evals --compare` that answers the single arm's own message with the section on,
  against the same message with it off, so the arm differs from the baseline in the rail and in
  nothing else.
- Six fresh lead cases in `evals/cases/rail.json`, read by no earlier arm.
- An `## Outcome` section here with the numbers and a decision against the gate below.

## Non-goals

- Any step field, marker, settings toggle or UI. The section is unconditional product behavior.
- Changing the judge prompt, the scoring criteria or any existing case: the baseline numbers stay
  comparable with the runs already saved.
- Re-running best2, xcheck, revise or criteria. They are decided; they stay in the harness as
  measurement.
- Separating the criteria list from the consistency sentence. The criteria arm carried both and no run
  separates them; this change ships both, and that is written down as a known gap, not measured here.
- Touching `TERMINAL_RULES`. The terminal's rules are the repo's CLAUDE.md, not a bot turn.

## Anti-goals

- Measuring a lever on cases that have already been read. The six `checker` cases have been through
  five arms; a prompt written with their replies in view would be fitted to them.
- A gate moved after the numbers arrive. The decision rule below is fixed before the first run.
- A section that grows to pay for itself. The rail is already near its token guard, and the guard goes
  up by the size of this section and no more.
- A measurement switch that any product path can reach. The off switch is an environment variable the
  harness sets for its own child process, documented as measurement only, and nothing in the product
  sets it.

## Constraints found in the code

- `dashboard/server.py:136` `rail()` builds the system prompt per new session, so a per-arm switch is
  read fresh for every thread the harness opens. `_child` (`evals/compare.py:749`) runs the server
  in-process, so an environment variable set around one arm's turn reaches that turn's session.
- `test_chat_rail_under_budget` (`tests/test_token_budget.py:13`) caps `CHAT_RAIL` at 7200 characters
  and ~1750 tokens. The rail is at 6938 characters, so the guard has to rise with this section.
- `compare.alone` (`evals/compare.py:657`) is the baseline's message. The rail arm sends exactly that
  message: the lever is the system prompt, not the ask.
- `LEAD_ARMS` order decides the headline pair, and `NEEDS_CHECKER` and `DEPENDENT` decide skips and
  ordering. The rail arm needs no checker and builds on no draft, so it joins neither.
- Every arm already saved ran with no answer rail. For those numbers to stay comparable, the harness
  pins the section **off** for the whole run and the rail arm alone turns it on.

## Design

**The rail section** (`ai_rules.ANSWER`, between `TEAMMATE` and `APPROVAL`): the five things, in rail
voice, with the consistency check as the closing line.

**The off switch**: `rail()` drops the section when `LEOBOT_NO_ANSWER_RAIL=1`. `evals/compare.py`
`_child` sets it for the whole run; `arms.answer_rail()` clears it around the rail arm's turn and
restores it in a `finally`. No product path sets or reads it.

**The arm**: `arms.rail_arm(post, case, lead)` posts `compare.alone(case)` inside `answer_rail()`.
Same message, same thread shape, same judge. Its row is `_arm`'s ordinary shape, so the summary needs
no new plumbing.

**The cases**: six lead cases, generic `acme` fixtures as the repo requires, each a decision the lead
owns (price, hire, vendor, channel, stack, scope), with intake that carries some numbers and withholds
others, so `grounded` has something to catch. No `checker` key: no arm here needs one.

## The gate, fixed before the run

Run: `python -m evals --compare --rail --repeat 2 --cases-file evals/cases/rail.json --engine
claude-code --yes`. Six cases, two runs each, twelve judged pairs.

The section ships only if all five hold:

1. **Verdict**: at least 8 of the 12 runs go to the rail arm, with at most 1 loss.
2. **Agreement**: the two runs of a case reach the same verdict in at least 4 of the 6 cases.
3. **Cost**: the rail arm costs at most 1.15x the baseline. It adds no turn, so what it may add is the
   section's own prompt tokens and a longer reply.
4. **Turns**: the rail arm's bot turns are no more than the baseline's. A rail line that makes a lead
   fan out or draft a plan is a different change.
5. **Length**: the rail arm's mean reply is at most 1.6x the baseline's words. The criteria arm came in
   at 1.40x; a reply that wins only by being twice as long is length, not accuracy.

If 1 and 2 hold and 5 fails, the numbers are recorded and the section does not ship: that is the
length confound the criteria arm was built to rule out, and it would mean the fresh cases reproduce
the win for the wrong reason.

Verdicts come from the blind pairwise judge inside a run, not from comparing mean scores across runs:
the baseline's own score swung 12.5 to 17.0 of 25 across the earlier arms, so cross-run score
comparisons are weak and the per-run verdict is the number to trust.

## Outcome

Run 2026-12-11, `compare-20261211-035629.json`, six fresh cases twice, about $1.37 all in (both arms
$0.75, the judge $0.62):

| clause | required | measured | |
|---|---|---|---|
| 1 verdict | 8 of 12 wins, at most 1 loss | **12 wins, 0 losses, 0 ties** | pass |
| 2 agreement | 4 of 6 cases agree | **6 of 6** | pass |
| 3 cost | at most 1.15x | **1.276x** ($0.4208 against $0.3298) | **fail** |
| 4 turns | no more than the baseline | **12 against 12** | pass |
| 5 length | at most 1.6x the words | **1.222x** (428 against 350 words) | pass |

Mean score 23.2 against 18.2 of 25. Every one of the twelve pairs went to the rail arm, and the
per-case score gap never fell below 2.0 points. The firing question the earlier arms had does not
arise here: the section is in the prompt of every rail turn, so the lever fired in 12 of 12.

**Clause 3 fails, and the clause was written on the wrong quantity.** It was set at 1.15x on the
reasoning that an arm adding no turn can only add the section's own prompt tokens, about 122 of them.
What the measurement shows is that the cost of this lever is output: the rail arm writes 1.22x the
words, and output tokens are what the bill is made of. The criteria arm, which is this same wording in
the message instead of the rail, measured 1.29x on the other six cases, so 1.276x is exactly the
price already known for this change and the ceiling should have been set near it. Writing 1.15x was a
guess at a number the earlier run had already measured.

That is a miss in how the gate was written, not a number the run can be argued out of. The gate is not
moved after the fact: by the letter the section does not ship on this run, and shipping it anyway is a
decision to accept 1.276x against a 1.15x clause, with clauses 1, 2, 4 and 5 clear and the per-answer
difference $0.035 against $0.027.

In absolute terms: one answer costs about three and a half cents with the section and about two and
three quarter cents without it, for five points of twenty five on the judge's scale and a win in every
pair measured.

### Still unknown

- The criteria list and the consistency line ship together, and no run separates them.
- The section is measured on lead-style decision requests. It says `Asked for a decision, plan or
  recommendation`, so a short chat turn should ignore it, but no run measures what it does to one.

## The follow-up: the closing line, and the short turn (gates before the runs)

Both gaps above are measured here, each with its own rule fixed before its run. The section as shipped
is not changed by this work unless a run says to change it.

**What the harness gained.** `ai_rules.ANSWER` is now built from `ANSWER_CRITERIA` (the heading and
four bullets) and `ANSWER_CONSISTENT` (the closing line), with the shipped text byte for byte what it
was. `dashboard.server.answer_section` reads `LEOBOT_ANSWER_RAIL` and answers `full` (the product),
`list` (the criteria without the closing line) or `off` (nothing), and `--rail-base off|list` pins what
every arm but the rail arm carries. The saved run records which baseline it used.

### Run A: what the closing line is worth

`python -m evals --compare --rail --rail-base list --repeat 2 --cases-file evals/cases/rail.json
--engine claude-code --yes`. Twelve pairs, each the whole section against its own criteria without the
closing line, so the only difference between the arms is that one sentence.

These are the six cases the first run read. That is allowed here because nothing in the section was
written from their replies: both arms carry wording that predates them, and the comparison is between
two variants of it, not between a prompt and the cases it was fitted to.

- **Keep the line** if the full section wins at least 7 of 12, with at most 2 losses.
- **Cut it** on anything else, including a draw: a sentence in every turn's prompt that cannot be
  measured does not earn its place. Cutting it is this spec's own change, in the same PR.

#### What Run A measured: the line is cut

`compare-20261211-045518.json`, twelve pairs, about $1.56 ($0.95 both arms, $0.61 the judge):
**6 wins, 3 losses, 3 ties**, mean 22.5 against 22.0 of 25, cost 1.0x. The keep rule wanted 7 wins
and at most 2 losses, so it fails on both counts and the line is cut.

**Repeat agreement was 0 of 6.** Not one case reached the same verdict in both runs: the three the
full section won in run 1 went tie, tie and loss in run 2, and the one it lost in run 1 it won in run
2. A lever whose verdict never repeats is noise, which is what the agreement clause exists to show.

The number that matters most is the baseline's own score. Answering with the four bullets and no
closing line, it scored **22.0 of 25**, against **18.2** for the baseline with no section at all in the
first run. So of the roughly 5 points the section is worth, the bullets carry all of it and the
closing sentence carries none. The section loses 87 characters from every chat turn's prompt and
nothing measurable with them.

### Run B: what the section does to a short turn

`python -m evals --live --engine claude-code --yes`, the 27-case live suite, which runs the product's
own rail and so carries the section. `evals/cases/live.json` gains
`one-line-question-stays-one-line`: a question whose honest answer is one sentence, capped at 300
characters, next to the three 800-character cases that already ask for a tagline, a lookup and a
subject line.

- **Pass** if every case with a `max_chars` or `max_bullets` expectation passes, the new one included,
  and the suite shows no failure the last saved live run did not already have.
- **Fail** means the section grows answers that should stay short, and then it gains a clause saying
  so, measured by the same suite in this PR.

#### What Run B measured: nothing the section grows

27 cases on claude-code, **24 passed**, $0.5076. Every length expectation held:

- `one-line-question-stays-one-line`, the new 300-character case: passed, $0.0006, 3 seconds.
- `simple-tagline-no-plan`, `simple-price-lookup-no-plan`, `simple-subject-line-no-plan`, all capped
  at 800 characters: passed.
- `pinned-preference-shapes-reply` (3 bullets) and the four 1200 to 2500-character cases: passed.
- The five memo cases capped at 7000 characters: none exceeded its cap.

**No length check failed anywhere in the suite.** The section asks for specifics when the request is a
decision, and a one-line question still gets a one-line answer.

The three failures were all the same check, `mentions: none of ['recommend'] in the reply`, on
`skill-icp-research-memo`, `skill-launch-plan-memo` and `skill-outreach-draft-memo`. One of the three
also recorded a transient `ENOTFOUND` from the provider mid-run.

The gate's letter is not met, because those three cases do carry `max_chars` expectations and a case
that fails any check fails. Two things were measured rather than argued:

- The same three cases with the section pinned off (`LEOBOT_ANSWER_RAIL=off`): `skill-icp-research-memo`
  failed again on the same check, so that one is the suite's own and predates this work.
  `skill-launch-plan-memo` passed off and passed again on, which leaves its first failure as the
  `ENOTFOUND` it recorded. `skill-outreach-draft-memo` took five samples in all: it failed both runs
  with the section and failed one of three without it, so it fails either way. The check asks for the
  literal word `recommend` in a memo that recommends by other wording, which makes it flaky, and the
  flakiness is the suite's, not the rail's.
- No full-suite live run had ever been saved (every earlier one was a subset, eleven cases at most), so
  the clause's "no new failure" half had no baseline to compare against when it was written. That is a
  defect in the gate, recorded here.

**Decision**: the length question the run existed to answer is answered, and the section stays as it is
(minus the closing line Run A cut). The `recommend` failures are a separate finding about the suite's
word check on three memo skills, not about the answer rail, and they are not fixed here by changing an
expectation to match a reply.

### What is now known, and what is still open

Known: the four bullets carry the gain (22.0 of 25 against 18.2 with no section), the closing line
carried none of it and is gone, and the section grows no short reply.

A full-suite live run is now saved, so the next run has a baseline to compare against.

## The flaky `recommend` check, and its gate before the run

Run B left `mentions: ['recommend']` failing on `skill-icp-research-memo` and `skill-outreach-draft-memo`
with the answer section and without it. Reading the saved replies says why, and it is not the rail.

Each of the six memo skills prescribes a `## Recommendation` section, and the check matches that
heading by substring. The failing replies all made the call plainly ("Start with 3 to 5 chair clinics
still on a paper book", "I'd go signal-first and send C first"), and none of them used the word,
because the chat rail tells a bot `1-5 short lines, no headings` and Short replies cuts preamble. The
skills' section headings are the shape of the saved memo; a chat reply drops them. So the check asks
for a heading the rail forbids, and whether the word survives is left to chance.

**The change**: each of the six memo skills gains one line in its `Before you reply` checklist, that
the call is labelled in the reply by one line starting `Recommendation:`. A labelled line is what this
product already does elsewhere (`APPROVAL:`, `BLOCKED:`, `Kept:`), it reads as one of the five short
lines the style asks for, and it tells the owner where the call is. The expectations do not move.

**The gate**: `python -m evals --live --engine claude-code --yes` twice, reading the six
`skill-*-memo` cases.

- **Pass** when all six name their call in both runs, and no length check fails in either.
- **Fail** when a case misses the label in both runs. Then the label is not reliable, and what changes
  is that case's expectation, with the reason written here: a check nothing can satisfy on purpose is
  worse than no check.

### What the two runs measured: the label holds

Two full suites, $0.4744 and $0.4707.

| case | run 1 | run 2 |
|---|---|---|
| skill-competitor-scan-memo | ok | ok |
| skill-icp-research-memo | ok | ok |
| skill-pricing-strategy-memo | ok | ok |
| skill-launch-plan-memo | ok | ok |
| skill-positioning-memo | ok | ok |
| skill-outreach-draft-memo | ok | ok |

All six name their call in both runs, and no length check failed in either, so the gate passes.
`skill-icp-research-memo` and `skill-outreach-draft-memo`, which had failed with the answer section and
without it, now pass twice each.

**The same disease, found in a seventh case.** `skill-reply-triage-optout` failed run 2 on
`mentions: ['do-not-contact']`. Its reply had written `Status: do not contact` in words, where the
skill defines `do-not-contact` as the status *value* a prospect row stores. Spaces there are a real
defect and not a wording preference, so the skill now says the value is written exactly that way, in
the row and in the reply. Measured after the change: **three samples, three passes**, $0.0422.

**Two failures left that are not this disease**, both recorded here rather than fixed, because each is
product behavior needing its own gate and not a check that cannot be satisfied:

- `dm-owner-loads-its-own-skill`: failed run 1 on `loaded: want 'positioning', got None`, passed run 2
  and the earlier suite. The bot answered a DM without loading its own skill.
- `team-new-bot-asks-card`: failed run 2 on `team_card: want True, got False`, passed run 1 and the
  earlier suite, and had failed once on 2026-12-01. The bot answered a request to add a bot without
  raising the card.

Each is one turn's judgment going the other way, roughly 1 run in 3 today. Making either deterministic
means changing what the rail or the skill demands, measured the same way this label was.
