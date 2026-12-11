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
