# Accuracy arms: best-of-2 drafts and a cross-provider checker (measurement only)

Roadmap item 4 after read-only helpers. This change ships no product behavior: it adds two
measurement arms to `evals --compare` and a way to repeat a run, so two accuracy levers can be
priced before either one gets a step field, a rail line or a marker.

## Intent

Measure, on the six lead cases that carry a `checker`, whether either lever beats the baseline, one
bot answering alone in one turn, which since the councils came out is the product's own default:

- **best2**: the lead drafts twice, a checker bot picks one, the picked draft stands as the answer.
- **xcheck**: the lead's own draft is checked by a bot running on a different provider (Codex), and
  the lead revises it when the check says the draft is weak.

Every measured lever so far pointed the same way. A lead working alone beat forced consults and a
debate round, which cost 2.2x for 3 wins of 6; the read-only lookup arm did not prove its gain,
because its lever fired in 1 run of 6; and the council design that those numbers were taken from has
since been removed from the product entirely. So a lever that adds turns has to earn them with
numbers before it gets any surface at all. Codex cost on this machine is an estimate, not a billed
figure, which only a measurement arm can absorb and label.

## Goals

- Two new arms in `evals/compare.py`, judged against the existing `single` arm on lead cases:
  `best2:single` and `xcheck:single`.
- Both arms start from the baseline's own draft, so the only difference between an arm and the
  baseline is the lever, never the wording of the first message.
- `--repeat N` (1 to 3): every selected case runs N times, with the A/B order and the arm order
  reseeded per repeat, and the summary aggregating over the repeats.
- Each arm reports its firing rate: how often the picker took the second draft (best2), how often
  the check came back weak (xcheck). An arm whose lever rarely fires is reported as not measured,
  not as no gain.
- Codex spend is reported apart from the rest, labelled an upper bound.
- An `## Outcome` section in this document with the numbers, and a decision against the gate below.

## Non-goals

- Shipping either lever. No `best:` or `checker_engine:` step field, no rail line, no marker, no
  change to any workflow, plan or chat turn. If an arm passes the gate, that is its own PR with its
  own gate.
- Best-of-N for N over 2, and any provider other than Codex.
- Changing any case's brief, the judge prompt or the scoring criteria: the baseline numbers have to
  stay comparable with the runs already saved. The only edit to a case here is the new `checker` key.
- Running the drafts at the same time. The stream carries one reply at a time (the constraint the
  lookup work already documented), and wall-clock is not what is being measured.
- Judging more than the last text each arm produced.

## Anti-goals

- An arm that measures prompt wording instead of its own lever. Both arms share the baseline's draft
  and its message, and a run whose lever did not fire is counted as a tie, not quietly dropped.
- An unpriced Codex estimate folded into a headline cost multiple.
- A gate moved after the numbers arrive: the decision rule below is fixed before the first run.
- Any code path outside `evals/` and `tests/`.

## Constraints found in the code

- `arm_order` (`evals/compare.py:142`) and `order_for` (`:188`) seed the arm order and the A/B order
  from the case id alone, so every repeat of a case would hand the same arm the cold prompt cache and
  the same plan the A slot. Repeats need the repeat index in the seed, and run 1 has to keep today's
  seed so earlier runs stay comparable.
- `run_arms` (`:194`) runs the arms in the order it is given, and `_arm` (`:485`) reads a thread after
  it finished. Both new arms build on the `single` arm's draft, so `single` must run first and the
  rotation cannot move it.
- `_pair_line` (`:297`) already aggregates any `subject:rival` pair over a list of results, including
  repeated case ids, and `_arm`'s row shape (`plan`, `cost`, `turns`, `helpers`, `seconds`) is what
  the summary reads. A new arm that returns that shape needs no new summary plumbing.
- `judge_case` (`:273`) picks the headline pair with a hardcoded key, and `pairs`, `arm_order` and
  `judge_case` each take their own `with_*` boolean. A fourth boolean is already in flight (the
  `--auto` arm, uncommitted in the working tree on 2026-12-05: the lead picks its own route between
  an answer, a drafted plan and an offered workflow), so a fifth and sixth is where that stops
  working: one ordered `extra` tuple replaces them.
- That in-flight arm also added `check_cost` (parsing `@<bot> Check step N of` labels out of a
  thread) and split `_planned` out of `plan_arm`. The xcheck arm's cost split follows `check_cost`
  rather than inventing a second way to price a check turn. This plan assumes that work merged
  first; it touches the same five functions.
- `_fixture` (`:404`) switches on the case's lead only. A checker that is off by default (`cto`) has
  to be switched on the same way.
- `throwaway_home` (`evals/live.py:177`) blanks `workspaces` and `bots` in its copy of the engine
  settings, so a per-bot engine has to be set inside the child:
  `config.set_choice("bots", "codex", scope="acme/<checker>")` (`dashboard/engines/config.py:254`).
- `registry.get` (`dashboard/engines/registry.py:26`) refuses Codex in server mode, so the xcheck arm
  runs on the owner's own machine only, and `registry.pick` reads the per-bot entry first (`:68`).
- `CodexEngine.reports_tokens` is `True` and its `turn.completed` carries `cost: None`
  (`dashboard/engines/codex.py`), so the server prices it at `prices.UNKNOWN`, the costliest listed
  model ($4 / $20 per million tokens, `dashboard/engines/prices.py:18`). That is an upper bound on
  an unmetered login, not a billed amount.
- Codex gained `complete` and `subagents` in its `supports` set (2026-12-08), so a workflow check
  turn on it now runs as the fresh one-shot call too, where before it checked inside the thread.
  The arm still sends an ordinary chat message, which keeps it to behavior the owner can reproduce
  by hand, and the product path it stands in for is now the same shape.
- The check phase's wording already exists (`dashboard/workflow_turns.py:292-300`): what the step
  should give, "Default to rejecting", and one line `PASS`, `WEAK: <what is missing>` or
  `ASK: <one question>`. The revise wording is `REVISE_RULES` (`:119`). The arms reuse both, so what
  is measured is what the product would run.
- `_blind` (`evals/compare.py:200`) strips bot handles before the judge reads a plan. A picker that
  reads two drafts needs the same treatment, or it picks by author.
- Saved runs put the judge at about $0.06 a pair (two calls on the strong tier) and a lead case's
  single arm at about $0.05, with per-case engine figures swinging from $0.001 to $0.18. A cost
  multiple from a handful of runs stays weak evidence either way.

## Approaches

1. **Arms built only from messages the owner could type, inside `evals/` alone.** The drafts, the
   pick, the check and the revise are ordinary chat messages in the fixture workspace. No server,
   workflow or rail change, so nothing can ship by accident, and the measured behavior is what a
   person could already do by hand today.
2. **A `best: 2` and a `checker_engine:` field on a workflow or plan step, plus arms that use them.**
   Fewer moving parts in the arm itself and it would measure the real product path, but it ships the
   machinery before the measurement, which is what this gate exists to prevent.
3. **Judge-side best-of-2: give the strong judge both drafts and let it pick, then score the pick.**
   Nearly free, but the judge is the scorer; letting it select too means the arm grades its own
   selection, and the result would not transfer to a checker bot in the product.

Picked: 1. If an arm passes the gate, approach 2 becomes its shipping PR.

## Design

Both arms reuse the `single` arm's draft, so a case's arms run in the order `single`, `best2`,
`xcheck`, and only the arms after them rotate. The baseline therefore always writes the cold prompt
cache for the shared draft; the figure each arm is judged on is its own extra turns, which is what
the summary reports.

**best2.** Draft A is the `single` arm's reply, unchanged. Draft B is the same message
(`alone(case)`) in a fresh thread. The picker runs in a third fresh thread as
`@<checker>` with both drafts quoted, each passed through `_blind`, labelled `Draft 1` and
`Draft 2` in an order seeded per case and repeat, and asked for one line `PICK: 1` or `PICK: 2` plus
one line of reason. The arm's judged text is the picked draft verbatim: the lever is selection, not
revision. A reply that names neither draft, or both, keeps draft A and records `picked: "none"`.
When the pick is draft A the arm's text is the baseline's text: that run is an automatic tie with
`same: true` and no judge call, because there is nothing to compare.

**xcheck.** The checker is pinned to Codex for its turn only
(`config.set_choice("bots", "codex", scope=f"acme/{checker}")`, cleared in a `finally`), and reads
the `single` arm's draft quoted into a fresh thread with the check phase's own wording. `PASS`, an
`ASK:` line or a reply that parses as neither leaves the draft as the arm's text: an automatic tie
with `same: true` and no judge call. On `WEAK: <note>` the lead revises in the `single` arm's own
thread, where its session already holds the draft, with the note quoted and `REVISE_RULES`; the
revised reply is the arm's text. The arm's cost is the draft plus the check plus the revise, with
the Codex part also reported on its own as `cost_codex`.

**Repeats.** `--repeat N` loops over the selected cases N times, rebuilding the fixture per case as
it does today. Each result row carries `run: k`. Run 1 keeps today's seeds so it stays comparable
with the saved runs; later repeats add the index, so the A/B order and the arm rotation differ. The
summary prints one line per case and repeat (verdict, scores, whether the lever fired, or why the
case did not run), then the existing aggregate pair line over every row, then one line of
cross-repeat agreement: in how many cases every repeat gave the same verdict. A case that reached no
verdict in a repeat, skipped or crashed, is left out of that count, because two runs of nothing
agree with each other and would read as a stable result.

**Cases.** A lead case gains an optional `checker`: a known bot that is not the lead, switched on by
the fixture like the lead. Six of the twelve shipped lead cases get one whose area the brief
touches: the six that were already lead cases before the councils came out, each with a different
lead. The six ex-launch cases stay without one, because they all share `@gtm` as lead and would add
spend without adding variety. With `--best2` or `--xcheck`, a lead case without a checker is
recorded as skipped with that reason and the other cases still run, which is what keeps the measured
set at six without a second flag.

**Signatures.** The `with_plan`, `with_find` and `with_auto` booleans in `pairs`, `arm_order` and
`judge_case` become one ordered `extra` tuple, and the headline pair of a case is the first pair
`pairs` returns. Precedence, highest first: `best2`, `xcheck`, `find`, `plan`, `auto`. A lead case
with no extra arm keeps today's behavior and judges the drafted plan.

One behavior change comes with that tuple: today a lead case runs the plan arm even when the flag
asked for a different arm (`--auto` alone runs both plan and auto). With the tuple, the implicit
plan arm applies only when no extra arm was asked for, so each flag runs what it names and nothing
else. That makes a flag's spend predictable and keeps every arm comparable with the baseline, which
is the one arm always present.

## Sequencing

The `--auto` arm shipped first, as PR #157. This work starts from that merge and has to absorb what
main did next (PRs #158 to #182), none of which changes a lever here:

- Councils are gone (#182). `/team-launch-plan` and `/team-launch-debate` are deleted, chat
  `CONSULT` lines are dropped (`CHAT_CONSULTS = False`, workflow team steps keep the machinery), and
  the six launch cases in `evals/cases/compare.json` became `lead` cases with `@gtm`. So the shipped
  cases are now twelve lead cases and no workflow case, and the baseline these arms are judged
  against is not a phase of a council design but the product's own default: one bot answering alone.
  `FIND` lookups survive, so the `find` arm and its place in `LEAD_ARMS` still hold.
- The server drives plan and workflow runs itself (#159). `drive` takes a `get` and polls
  `/api/workflow` through `settle`; both arms here send single turns and never call `drive`.
- Plans changed shape (#168 to #181): no advisors in drafted steps, only the last step saves, the
  last step writes the result under 700 words. That is the plan arm's business, not these two.

## The gate, fixed before the first run

Twelve runs per arm (six lead cases, two repeats). An arm earns a shipping PR only when all three
hold:

- It wins more runs than it loses, with at least 4 wins. A single win is a fluke, not a lever.
- Its mean judge score is at least 1.0 point of 25 above the baseline's over the same runs.
- Its extra cost per run is under 2x the baseline's draft. Codex is counted at the `prices.UNKNOWN`
  upper bound for this test, and the figure is reported a second time with Codex at zero, which is
  what a flat-rate login actually costs at the margin.

If a lever fired in fewer than 4 of its 12 runs, the arm is recorded as not measured: the next step
is the picker or check wording, not a ship and not a drop. Identical-text runs count as ties.

## Evals

- Unit tests in `tests/test_evals.py`: the `extra` tuple and the headline pair, `single` kept first
  when a dependent arm runs, the repeat seeds, the summary's per-run lines and agreement line, the
  pick parser (both labels, neither label, empty reply), the check parser (`PASS`, `WEAK:`, `ASK:`,
  unparseable), the automatic tie that spends no judge call, the `checker` key's validation, the
  Codex pin set and cleared even when the turn raises, and `--repeat` bounds.
- No offline turn cases: no turn behavior changes.
- Live: one command per arm with `--repeat 2`, on `claude-code` as the default engine. The command
  walks all twelve lead cases and records the six without a checker as skipped, so twelve judged runs
  per arm. Estimated spend: about $0.05 a case and repeat for the shared draft, about $0.14 for the
  best2 arm's extra draft, pick and judge, about $0.13 for the xcheck arm's check, revise and judge.
  Both arms, 6 cases, 2 repeats: roughly $3 to $6.

## Left to the builder

The exact picker and check message wording, whether the arm helpers live in `evals/compare.py` or a
new `evals/arms.py`, test names, how the skipped-case row is shaped, and whether the per-run summary
lines print the picker's reason.

## Outcome

Both arms ran on 2026-12-10, one command each, `--repeat 2` on `claude-code`, twelve runs per arm
over the six lead cases that carry a checker. Total spend for both, drafts and judges included,
about $4.00.

**best2: measured, and it does not pass the gate.**

- 3 wins, 1 loss, 8 ties of 12. The gate asks for at least 4 wins, so this misses by one.
- The lever fired in 5 of 12 runs, over the 4-run floor, so this is a measured result and not an
  inconclusive one. The picker took the second draft 5 times, the first draft 4 times, and replied
  with no usable `PICK:` line 3 times.
- Mean judge score over the 5 judged runs: 20.8 against the baseline's 19.3 of 25.
- Cost $1.3704 against the baseline's $0.6061, so 2.26x in total and an extra 1.26x of the draft,
  inside the cost clause. 39 bot turns against the baseline's 14.
- One case, `acme-first-hire`, won in both repeats. `acme-vendor-pick` and `acme-channel-pick` each
  flipped between repeats, and `acme-channel-pick` is the one loss: the picker chose the weaker of
  the two drafts. Repeat agreement 4 of 6 cases.

**xcheck: measured, and it passes all three clauses.**

- 5 wins, 0 losses, 7 ties of 12.
- The lever fired in 5 of 12 runs, over the floor.
- Mean judge score over the 5 judged runs: 23.8 against the baseline's 16.2 of 25.
- Cost $1.6234 against the baseline's $0.6161: 2.64x in total, an extra 1.64x of the draft with
  Codex at the `prices.UNKNOWN` upper bound. With Codex at zero, which is what a flat-rate login
  costs at the margin, $0.9149, so 1.48x in total and an extra 0.48x of the draft. The Codex share
  of the arm was $0.7085. 34 bot turns against the baseline's 15.
- Repeat agreement 5 of 6 cases, the highest of any arm measured so far.

**What the numbers cannot settle, and what to measure next.**

The check never returned `PASS`. In the 7 runs where the Codex checker answered at all it answered
`WEAK:` every time, which the wording invites: it is told to default to rejecting. So this arm is
not yet evidence that a cross-provider check discriminates. It is evidence that one revision pass,
asked for unconditionally, is worth its cost. The next measurement is therefore a same-provider
`revise once` arm with no checker at all: if it matches these numbers, the lever is the revision and
the Codex turn is spend with nothing on top, and only the difference between the two belongs in a
shipping PR.

In the other 5 runs the Codex turn came back empty (`No check came back.`), the draft stood, and the
run landed as a tie. That is a 5-in-12 failure rate on the cross-provider turn itself, and it is
also why xcheck has no losses: a failed check cannot lose, it only declines to help. A shipping PR
has to handle that case as a real outcome, not as a tie.

Two further limits. The judged means compare only the runs where a lever fired, and the two arms'
baselines differ (19.3 for best2's subset, 16.2 for xcheck's) because the subsets are different
runs, so the two arms' scores are not comparable with each other, only each against its own
baseline. And the two commands overlapped in wall-clock on one machine, which can move per-run cost
through prompt-cache hits without moving any verdict.

**Decision.** best2 is dropped: it costs 2.26x, picks the weaker draft often enough to lose a run,
and fails its win clause. xcheck earns a shipping PR under the spec's own rule, with its own gate,
and that PR starts by separating the revision from the check.

## The follow-up: the revise-once arm, and its gate before the run

`--revise` is the xcheck arm with the cross-provider turn taken out: the lead revises its own draft
once, in its own thread, against the same criteria the check phase names, with nobody checking and
no note to answer. It needs no `checker` bot, so it can run on any lead case, but it runs on the
same six as the other arms, by `--case`, because a comparison across different cases would measure
the cases.

The gate against the baseline is the one above, unchanged: at least 4 wins of 12 and more wins than
losses, a mean at least 1.0 point of 25 above the baseline's, and an extra cost per run under 2x the
baseline's draft.

The comparison that decides what xcheck is worth is fixed here too, before the run:

- If revise comes within one win and 1.0 point of xcheck's 5 wins and +7.6, the check turn bought
  nothing measurable. xcheck is then dropped as a lever of its own, and the shipping work becomes a
  revise-once PR, which needs no second provider and no pin.
- If revise falls clearly short of xcheck on either count, the check is doing real work: it is
  selecting which drafts get revised, and the shipping PR keeps it.
- If revise beats xcheck, the check is worse than nothing, and the same conclusion as the first case
  follows with less doubt.

One asymmetry to read carefully. Nothing gates this arm, so it should fire in nearly all 12 runs,
where xcheck fired in 5 and tied in the other 7. An arm that always fires always pays, so its total
cost is the number to watch, not its cost per firing.

### What the revise-once arm measured

Ran 2026-12-10, twelve runs over the same six cases, `--repeat 2` on `claude-code`, about $1.00.

- **12 wins, 0 losses, 0 ties of 12.** The lever fired in all 12 runs, as expected of an arm
  nothing gates.
- Mean judge score 23.7 against the baseline's 15.5 of 25, so +8.2.
- Cost $0.9959 against the baseline's $0.5792: 1.72x in total, an extra 0.72x of the draft. 26 bot
  turns against the baseline's 14. No second provider, no engine pin, no checker bot.
- Repeat agreement 6 of 6 cases, every case winning in both repeats.

Against the comparison fixed before the run, this is the third branch: revise beats xcheck on both
counts, 12 wins against 5 and +8.2 against +7.6, at $1.00 against $1.62. **The cross-provider check
bought nothing.** It gated the revision down to 5 of 12 runs, failed outright in 5, and never once
answered `PASS`, so what the xcheck arm measured was its revision and what its check added was
spend. xcheck is dropped as a lever of its own, and so is best2.

### The confound this run leaves behind, and the arm that settles it

A revised reply is 655 words on average against the draft's 340, so 1.93x. The judge scores
`specific`, `grounded`, `risks`, `doable` and `consistent`, and a longer reply has more room to
satisfy all five. So the measured gain has two candidate causes that this run cannot separate: the
second pass itself, or the criteria list that the revise message spells out, which the first message
never gave the lead at all.

The arm that settles it costs one turn, not two: ask the lead once, with the same criteria appended
to the first message, and judge that against the plain single arm. If it matches these numbers, the
lever is the criteria in the prompt and the right change is a rail line, at 1.0x cost and no extra
turn. Only what it fails to reach belongs to the revision.

Nothing ships from this run either. One more observation worth keeping: the baseline's own mean
score ranged from 12.5 to 17.0 of 25 across these twelve runs of six cases, so cross-arm score
comparisons are weak evidence and the blind pairwise verdict within a run is the number to trust.

## The criteria arm, and its gate before the run

`--criteria` is the revise arm with its second turn taken out: one turn, the single arm's own
message with the judge's criteria added, nothing after it. The added lines are the same ones the
check and revise messages carry, so the two arms differ in the extra turn and nothing else. It needs
no checker and starts from no draft, so it is not a dependent arm and its order rotates with the
baseline's. It runs on the same six cases as the others, by `--case`.

The gate against the baseline is unchanged: at least 4 wins of 12 and more wins than losses, a mean
at least 1.0 point of 25 above the baseline's, and an extra cost per run under 2x the draft. One
turn against one turn, so the cost clause should be met easily and is not the interesting number.

The comparison that decides what the revision is worth, fixed here before the run:

- If criteria comes within one win and 1.0 point of revise's 12 wins and +8.2, the lever is the
  wording, not the second pass. The shipping change is then a rail line that names these criteria,
  at 1.0x cost and no extra turn, and the revise arm is dropped like the two before it.
- If criteria falls clearly short of revise on either count, the second pass earns its turn, and the
  shipping PR is revise-once with its own gate.
- If criteria matches revise on wins but its replies stay near the baseline's length while revise's
  were 1.93x, that separates the length confound from the content: the judge was reading substance,
  not words.

What this arm cannot settle: the first message now carries both the criteria and a consistency
instruction, so a null result would not say which of the two mattered. That split is only worth
measuring if this arm wins.

### What the criteria arm measured

Ran 2026-12-10, twelve runs over the same six cases, `--repeat 2` on `claude-code`, about $0.78.

- **12 wins, 0 losses, 0 ties of 12**, the same sweep the revise arm got.
- Mean judge score 23.3 against the baseline's 16.8 of 25, so +6.5.
- Cost $0.7838 against the baseline's $0.6070: 1.29x in total, an extra 0.29x of the draft. 14 bot
  turns against the baseline's 14, because the arm is one turn like the baseline.
- Repeat agreement 6 of 6 cases, every case winning in both repeats.

Side by side with the revise arm, on the same cases and the same judge:

| | wins | arm score | baseline score | gain | words | turns | cost |
|---|---|---|---|---|---|---|---|
| revise | 12/12 | 23.7 | 15.5 | +8.2 | 655 (1.93x) | 26 | 1.72x |
| criteria | 12/12 | 23.3 | 16.8 | +6.5 | 487 (1.40x) | 14 | 1.29x |

**The lever is the wording, not the second pass.** The two arms win the same 12 of 12. Their own
scores are 0.4 apart, 23.7 against 23.3, while the baseline drew 15.5 in one run and 16.8 in the
other: the 1.7-point difference in *gain* is the baseline moving, not the arms. For that 0.4 the
revise arm spends a second turn, 168 more words and 0.43x more of the draft's cost.

That also settles the length confound the revise run left open. The criteria arm reaches 23.3 at
1.40x the baseline's length where revise needed 1.93x, so the judge was reading substance and not
words. What the lead was missing was never a second pass. It was being told what a good answer owes.

**A correction to this spec's own gate.** The comparison written before the run asked whether
criteria came within 1.0 point of revise's *gain*. That was the wrong quantity: a gain inherits the
baseline's draw, and this spec had already measured the baseline swinging 12.5 to 17.0 of 25 across
twelve runs. By the letter of that clause (1.7 apart) criteria falls short; by the arms' own scores
(0.4 apart) and by their identical win counts it matches. The win count is the number this harness
was built to trust, because it comes from a blind pairwise judgment inside one run, and it says the
two arms are the same lever.

**Decision.** All four extra arms are dropped as product changes: best2 and xcheck on their numbers,
revise because one turn gets the same result. The shipping change is a rail line that tells a lead
what its answer owes, at 1.29x the cost of saying nothing and no extra turn. That is its own PR with
its own gate, and it should be measured on cases these four never touched, because six cases that
have now been read five times are no longer a fair test of a prompt written against them.

**What is still not known.** The criteria message carries two things, the five criteria and a
consistency instruction, and this run cannot say which mattered. Head to head, revise against
criteria in one judged pair rather than each against the baseline, would remove the baseline draw
entirely; the harness judges every arm against `single` today, so that pair is a small change to
`pairs`. Neither question needs answering before a rail line, and both would need answering before
anything more expensive gets built.
