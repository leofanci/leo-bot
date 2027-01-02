# Leo Bot — Running & Usage Guide

A local-first operating system for running a portfolio of projects, products,
profiles, and content from your machine. Files are the source of truth; everything
else is derived from them.

---

## Prerequisites

- **Python 3.10+** (stdlib only, nothing to install) — `python3 --version`
- **`claude` CLI**, logged in — `claude --version` (used for content + guideline AI jobs)

No other install. No server, no database to run, no `npm`.

---

## Quick start — the dashboard

```bash
cd /path/to/Leo Bot
python3 dashboard/server.py
```

It re-indexes from your files, then prints:

```
Leo Bot dashboard → http://127.0.0.1:8765/?token=<per-run token>
```

Open that link: the token is exchanged for a login cookie. A plain
`http://127.0.0.1:8765` shows a login-required page. The token changes every run. Stop the server with `Ctrl-C`. Pass `--port 9000` to change the
port, or `--no-reindex` to skip the startup rebuild.

### The layout

Three panels, left to right:

| Panel | What it's for |
|---|---|
| **Projects** (left rail) | Navigation tree. *Across everything* group at top; each project below it. Click a project to expand its sections; click a section or profile to load it in the Workspace. |
| **Workspace** (center) | The selected view — changes based on what you click in the rail. |
| **Consultant** (right) | The always-present AI advisor — arriving in a later build; a static placeholder for now. |

**Projects rail detail**

The *Across everything* group contains:

- **Needs you** — items waiting on your input or decision.
- **Operations** — cross-project to-dos and operational tasks.
- **Calendar** — month grid of all dated items across every project, today highlighted, ‹ Today › month navigation.

Each project expands into six sections:

> **Overview / Problem & validation / Experiments / Positioning & pricing / Product / Operations**

**Profiles** (your content presences) are nested inside each project. Click a profile to open its content board. Each profile has one or more **channels** (per-platform accounts).

**Workspace views**

- **Project section** — shows that section's data.
- **Profile content board** — plain stages **Idea → Draft → Scheduled → Published**, with row actions **＋ Add idea / ✦ Generate ideas / Edit / Delete**.
- **Calendar** — same month grid described above.

**Message box**

- **＋** opens a menu: attach a file, web search, or a skill (typing `/` opens the same menu). You can also paste or drag a file onto the box.
- **Mic** dictates: click it, speak, click again to stop. The words land in the box and nothing is sent until you press Send. It shows only where the browser has speech recognition (the Mac app, Safari, Chrome). That browser's own speech service turns your voice into text: Apple's in the Mac app and Safari, Google's in Chrome. The first time, macOS asks to let Leo Bot use speech recognition and the microphone. If you said no, allow it in System Settings, Privacy & Security.

---

## Add-on bots

Five domain bots ship switched off in every workspace. Switch one on in the workspace's Team when you need it:

| Bot | Skills |
|---|---|
| @sales, Sales Lead | discovery-call, prospect-list, deal-review, objection-handling |
| @finance, Finance Lead | unit-economics, runway-plan, contract-check |
| @support, Support Lead | support-triage, faq-builder, feedback-synthesis |
| @ops, Operations Lead | weekly-plan, process-doc, vendor-compare |
| @people, People Lead | role-scope, interview-plan, onboarding-plan |

- When a template is off, its skills are not added to the lead's menu. You can still type `/<skill>` to run it with the default responder.
- They draft and recommend. Sending, paying, signing, buying and posting stay your actions, or wait for your approval.
- *contract-check*, *runway-plan* and *unit-economics* are not legal, tax or investment advice. They flag what to confirm with a professional.

## Changing your team

HQ is your private space with Leo, your Chief of Staff (`@cos`). Open **Daily briefing** to review pending decisions, failed jobs and upcoming deadlines across projects. Nobody else joins HQ.

New projects start with Leo, plus any bot you tick when you create them. Existing projects keep their teams. Under **Settings, Projects**, open a project to switch bots on and to choose its lead. The lead answers new #general threads and can propose new bots. You can switch Leo off in that project after choosing another lead. DMs and topic channels keep their own routing.

### Settings

One menu on the left holds every page. Search at its top finds a setting by name; Enter opens the first result. The arrow on top goes back to the page you came from, and from the first page to your chat.

- **General** is how Leo Bot works for you: preferences, engines, browser, automation, spending and sharing.
- **Apps** is your connected accounts and who may use them.
- **All bots** is who each bot is, the same in every project.
- **Projects** lists each project with its bots under it. A project's page has its bots, people, folders, loops, engine and limits, usage and details. Opening another project here does not switch your chat. HQ has no invited people, and its usage covers every project.
- **New project** asks for a name, the bots to switch on and who may use each account. Folder, kind, status and short name are under More.

### A bot: in one project, and everywhere

The settings button on top of a bot's chat opens its page for that project.

- The switch under its name says what you are editing: **Only in** this project, or **Every project**.
- The lines below say what the bot can do there right now, in plain words.
- **Only in** a project: what to do there (it saves itself while you type), a level for each connected account, and its browser. Engine, file access, memory, skills and usage are under More. These instructions are added to the ones for every project. The first choice of each engine, model or file access list follows the wider setting and names it.
- **Every project**: where it works, picture, name, what it does, extra instructions, skills, engine and file access.
- **Add a bot**, under each project: switch on one you have, or make a new one. Start from scratch, or from a template to copy its role and skills. A name is enough: leave the job empty and the bot asks about it in its chat. The @handle comes from the name. Like every bot, it works end to end on your own messages, tagged or not: it edits files and runs commands in the project's Edit folders (Full access). With no Edit folder linked, its commands run in a scratch folder that is emptied when Leo Bot stops. Lower that on its page in Settings. Memory, access and connected accounts are never copied. Keep project facts out of its shared profile.
- **Project lead**, on top of a project's bots: who answers new #general threads. The lead cannot be switched off until you choose another one.
- Several bots can use the same skill. Tag a bot to choose it, or type `/skill` alone for the one that answers by default.
- **Reset to the original** undoes your edits to a bot that came with Leo Bot. **Duplicate** copies any bot without its skills: tick the ones the copy should use. **Delete** is on bots you made yourself.
- **History** lists the applied changes per bot. Changes you asked a bot for, in chat, can be undone from here.

### Apps: accounts and permissions

A bot that lacks an app or its browser answers with the steps and a link to the right settings page.

Connect an account once in **Settings, Apps**, with your own free Composio key. A new account can be used by nobody. Set its level on a bot's page, or from the account: on its card, *Let a bot use this* asks for a project, a bot and a level, so a mailbox can belong to one bot in one project:

- **Only reads**: it can look, never send or change anything.
- **Asks before sending**: every email, post or change waits for your click.
- **Sends on its own**: it goes out at once and shows in Approvals. Deletes, payments, ads, databases, code, sharing and paid lookups always ask.

Each account has its own level, also when one bot uses two accounts of the same app.

### Changes proposed in chat

In a private thread, ask Leo or your project lead to create a bot. Describe its job, who it reports to and what it may touch. Review the proposal before approving it.

Ask any active bot to propose a private skill, revise one or assign it to several bots. Check the full instructions and recipients on the card. Approval replaces the recipient list for that skill in this workspace only. Type `/skill-name` to run a custom skill with its first active recipient, or `@handle /skill-name` to choose another recipient. A built-in skill keeps its normal default responder. Give a modified version a new name. Private skills are for your private chats, not shared conversations or scheduled jobs.

- One card holds the whole change: new bots, edits to a bot, access levels, switching a bot on or off in this workspace, and a channel with its lead and members. A card holds at most 12 changes and 4 new bots.
- Each change shows a before and after line. A new bot shows its full role text. Access raises and shared skills are marked.
- **Approve** applies every change together. If a bot was deleted since the draft, or a check now fails (access above the proposer's level, an engine or skill no longer valid), nothing is applied and the card says so. A plain field someone else changed in between is not checked for and gets overwritten. The card works once, then shows "Applied" with **Undo**.
- **Reject** takes an optional note. It goes to the bot as your next message.
- **Undo** puts the old values back, but only while each one still holds the value the card set. Otherwise it says what changed since and does nothing. Undo on a new bot deletes it only while it has no memory and no turns; after that, use Delete in Settings, All bots. A new channel with messages stays, and the rest is undone.
- A block that fails its checks shows "The team change did not hold up" with the reason, and no card.
- Models are the tiers Auto, Fast and Strong. A card never names a raw model id.

### Limits

- Only Leo can propose changes to existing teammates or channels. Project leads can propose new teammates but cannot grant access.
- Any bot can propose changes to its own name, icon, title, role text and model. Private skill proposals are separate from global profile edits.
- Access never goes above the level of the bot that proposed it.
- After a conversation has read outside content (a web page, mail, app data), no card may raise access, create a bot, change role text, write or assign skills, or change who a bot reports to. The card says to start a fresh thread. Model changes, switching bots on or off and channel changes still work.
- Shared threads, invited people, scheduled jobs and workflow steps never produce a team card.

### A bot that sets itself up

A bot with no role text yet asks you a few questions, then proposes its own role text on a card. You can also type `/setup` in a bot's direct message to start the same questions for any bot.

### A workflow asking you a question

When a workflow step needs a fact only you can give, the run pauses and shows the question on the run bar. Answer in the run's thread. Your next message there is the answer, whatever it says: it goes into the run's brief, and the step runs again with it. Continue resumes the run without an answer.

### What bots note about you

When you correct how a bot works, or state a lasting preference or decision, the bot notes it once, in your own words. Nothing is noted for a one-off request ("for this one only"), and a bot adds no reasons or wider rules you did not give.

- **Where it lands.** A lesson about how you want every bot here to work goes on the list every bot in that workspace reads. A lesson about one bot's own work goes in that bot's memory for the workspace. HQ has its own list.
- **In your words.** Each note quotes what you said: at least 10 characters of it, or your whole message (a plain "yes" counts). Leo Bot checks the quote against the messages you typed in that thread. A quote from a bot's reply, an invited person or a message Leo Bot wrote is refused with "Not noted: those words are not in your messages." So is the text of the Approve and Skip buttons, and a bot's handoff you send on with *Ask @teammate*.
- **You see it.** The reply ends with a Noted card: the lesson, what you said, and the older line it replaces, if any. Undo takes it out (and puts a replaced line back) for 7 days.
- **After outside content, you approve first.** When the reply read a page, a mail or app data, the lesson comes as a "Note for ...?" card instead, and nothing is saved until you approve it. The same goes for a lesson left by a reply that did not finish.
- **Replaced, not deleted.** When a new lesson changes an older one, the older line stays in the file marked replaced. Bots no longer read it. Settings, a bot, Memory shows it struck through, with Forget.
- **Settings.** Each bot's Memory starts with "Every bot here": that list, where you can add or forget a rule yourself. It takes preferences and decisions.
- **Never noted from** shared threads, invited people's messages, scheduled jobs or workflow steps (a workflow step that tries says "Not noted" on the reply). A bot notes at most 3 lessons per reply. A teammate asked for advice reads the list but notes nothing.

## Bots passing work on

In chat a bot can pass the work to a teammate with a `HANDOFF @handle: <task>` line. Bots do not call teammates in for advice: to hear several areas, tag them yourself in a `#` thread. The bot that answers first knows who else you tagged and keeps to its own area; each bot after it reads that reply and adds only what its own area brings. A bot can also send up to 3 read-only lookups in one message with `FIND /<skill>: <question>` lines, each answered by whoever holds that skill, and then answer you with what came back. The teammate that gets the work may pass it on again, so one message can travel along a chain of bots (for example research, then marketing, then social). Every link shows in the thread (`from @bot · hop 2`), and your next untagged message goes to the last bot.

- Each bot keeps its own engine, access and approvals. A chain never widens what one bot may do.
- A bot can pass work only to an active bot in the same room.
- When two bots keep handing the work back and forth (four turns in a row), the chain pauses and asks you what to do next.
- A bot that asks for your approval ends the chain there: approve or reject, and the thread continues with that bot.
- Settings, General, Automation, *Bots passing work on*: hops per message and a cost cap per message. Both default to 0, which means no limit. Daily spending caps and Stop still apply.
- A project can set its own limits in its *Engine and limits*. An empty field uses the value above.
- A scheduled job may pass work along a chain too. Every hop runs in the job's mode, and its spend counts against the job's cap.

## Workflows

A workflow is a fixed sequence of skills, each run by a named bot. Start one in your own thread with `/<workflow> <brief>`, for example `/idea-to-experiment` followed by the idea in a few lines. The `/` menu tags workflows as "workflow".

- Each step is one ordinary chat turn by the bot the step names, so caps, chain limits, Stop and approval cards all apply as usual. Leo Bot runs the next step itself as soon as one ends, with your tab open or closed: the bar only shows where the run is.
- A step can name a checker: a second bot that answers PASS, WEAK or ASK (a question only you can answer). A weak or blocked step is tried once more with the notes, and the second check judges only whether those notes are fixed. If it is still weak, the run pauses. A run an Auto loop started never waits on a question or a weak check: its bots state an assumption instead of asking, and a step still weak after its retry goes on, with the checker's notes left in the thread. BLOCKED still pauses it. A step's own bot can also ask you a question when the missing piece is a fact, not work.
- A step can name up to 3 teammates under `consult:`. The step's bot writes a draft, each teammate advises on it in turn, then the bot revises it before the checker sees it. Advice and checks are read-only: they save nothing and raise no card. A weak check retries only the revision.
- A workflow you start never saves on its own. A step either writes its output in the thread, or proposes the save with an approval card. Approve and the run goes on; reject and it waits. A step with a checker writes its output and its proposal in one turn: the card shows only once the check passes, so no extra turn runs to propose it. Only a run an Auto loop started saves its steps by itself.
- The run pauses on a card, a step still weak after its retry, a failed turn, Stop, the cost cap, a restart of Leo Bot, or 30 minutes with no step. Closing the tab never pauses it. The bar above the message box shows the step and why it waits. Continue picks it up; Stop workflow ends it.
- Settings, General, Automation, *Cost per workflow run*: dollars one run may spend over all its steps. 0 means no cap.
- In a run, every turn of a bot on Auto uses the strong model, a step with no skill tag too; checks stay on the fast one. A bot set to Always fast or Always strong keeps that model.
- On Claude Code, every turn keeps the model's prompt cache for 5 minutes instead of an hour. A 5-minute cache costs less to write, and most replies come within 5 minutes; a later reply writes the thread to the cache again.
- Workflows run only in your own private threads, one run per thread. A thread invited people can see or an invited person's message never starts one. A loop can (see Loops).
- The default team brings `/idea-to-experiment`. There are no council templates: each task goes to the bot that owns its area, and brainstorming across areas happens in a `#` thread where you tag the bots yourself.
- A step line may say `team: yes`: its bot decides whether to work alone or which teammates to consult (at most 3; a teammate may bring in one more), and a `consult:` list becomes a hint. `debate: 1` or `2` adds rounds where the consultants reply AGREE or OBJECT to the full output and the bot answers only the objections. Every advice, debate and draft turn is read-only; the save comes in its own turn.
- The add-on bots bring one workflow each: `/deal-prep` and `/outreach` (@sales), `/price-to-runway` (@finance), `/feedback-to-test` (@support), `/process-setup` (@ops) and `/hire-plan` (@people). Switch the bot on first.
- `leobot eval --compare` (or `python -m evals --compare`) checks whether a one-step workflow beats its maker bot working alone, and a case's `baseline` workflow when it names one. It runs each case every way in a throwaway home on your default engine, then a strong model scores each pair of plans twice, in both orders, without knowing which is which: a pair's winner is the plan both calls picked. It spends, so it asks first. Results are saved in `~/.leobot/evals/`. The shipped cases are made up; `--cases-file <path>` runs your own cases from a file kept outside the repo. `--plan` adds a plan the maker bot drafts itself (`/plan`, approved automatically), judged against the bot alone and against the workflow; a case with `lead` instead of `workflow` always compares a drafted plan with that bot alone. `--auto` also sends each lead case as you would, with no `/plan`: the lead answers, offers a saved workflow (started as its button would) or drafts a plan (approved and run), and the result says which route it took. The summary shows what check turns cost.
- Five more `--compare` arms measure accuracy levers before anything is built on them. Two of them need a lead case that names a `checker` bot. `--best2` has the lead draft a second answer and the checker pick one of the two blind, and the picked draft stands as the answer. `--xcheck` has the checker read the lead's own draft on Codex (another provider, your own machine only) and the lead revise it once when the check comes back weak. Both start from the draft the lead alone wrote, so the only difference is the lever; a run whose lever did not fire counts as a tie and spends no judge call. `--revise` is `--xcheck` without the checker: the lead revises its own draft once, which prices what a check is worth on top of a revision, and it needs no `checker` bot. `--criteria` goes one step further back: it asks the lead once, with the judge's criteria in the message and no second turn, which tells you whether a revision is worth its turn or whether the wording alone was the lever. `--repeat N` runs every case up to 3 times, because one run of a case is noise. `--rail` asks the same message as the lead alone, with the answer rail (what a good answer owes) in the system prompt instead of the message: that is the one arm whose lever ships, so a run pins the rail off for every other arm and turns it on for this one. The summary reports how often each lever fired and what the Codex turns cost, as an upper-bound estimate: a login's model has no list price.
- A workflow is a skill file with `kind: workflow` and a `## Steps` list (`skills/idea-to-experiment/SKILL.md` is the reference). It cannot start when a step's bot is switched off (switch it on in the workspace's Team) or lacks the step's skill. Stop workflow works from step 1 on.

### Plans: workflows built for one request

You do not need a workflow file for a request that needs several teammates. The bot drafts the steps itself and you approve them.

- Ask for one with `/plan <request>` (after a bot's handle too: `@gtm /plan a price change for May`), or in plain words. A bot also proposes a plan on its own when the request needs two or more teammates' areas. That plan replaces its answer: one line on why, then the plan. A request one bot can do well gets a normal answer.
- The plan shows as a card under the reply: a title, the brief the steps work from, and one line per step (bot, skill if any, output, gate, checker). Only you see its buttons.
- **Approve** starts the run, once. It runs in the same thread when that is your private thread, otherwise in a new thread in #general. Everything after that is a normal workflow run: the bar, Continue, Stop workflow, the cost cap, and every gated step still asks with its own card. Approving a plan approves no save and no send.
- **Reject** takes an optional note. It goes to the bot as your next message: the bot redrafts the plan, or answers the request alone.
- A plan that names a bot not on the team (or not in this channel), or a switched-off bot shows "The plan did not hold up" with the reason, and no card.
- In a drafted plan, a step whose checker is its own bot is corrected: the checker becomes that bot's manager, or none. A drafted plan runs no advisors: the server drops any `consult:`, `team:` or `debate:` from its steps, since each advisor costs an advice turn plus a rewrite and the checker already covers review. The card marks each change. Workflow files stay strict and refuse it.
- A drafted plan is also trimmed, because every step and every check is a paid model turn. A checker stays only on the last step and on steps that save; back-to-back steps by the same bot with the same skill run as one step, unless the earlier one saves, either asks other bots for advice, or a step's output names another step by number. The card marks each trimmed step, and Save as template keeps the trimmed plan. Workflow files run as written.
- Plans aim for two or three steps. Only the last step saves: the server moves a middle step's save to it, so you approve one card for the whole result. A middle step hands on short notes, under 300 words. The last step writes the whole result, with every earlier step's part written out in full, since you and its checker read that reply alone. It writes it tight: headings, short bullets and tables, under 700 words. A step with a checker checks its own work first. When the check still finds something missing, the second try sends only its fixes, and the server puts them into the first reply; fixes that do not fit run the step once more in full. A step whose save card waits for its check works the same way, and its card keeps the first try's save line. When the checker asks you a question, the rework after your answer also sends only the changes your answer makes. When a plan's last step is still weak after that second try, one teammate from the plan gives terse advice on the gap (a cheap call outside the thread), the step sends fixes once more, and the checker checks again; still weak, the run waits for you.
- A check turn reads only the step's reply, in one call with no tools on the fast model, outside the thread's session: it does not re-read the whole thread. The thread's next turn gets the verdict in its recap. Engines without that call (a person's own Mac, ACP, Codex) check in the thread as before.
- Before drafting a plan, the lead looks at your saved workflows. When one fits, it offers it with a Start button instead of a new plan; a plan is drafted only when none fits. `/plan` always drafts a plan.
- A plan's step may leave out `skill:`: the bot then works from its own instructions.
- **Save as template**, on a started plan's card: give a name and press Save. The plan becomes `~/.leobot/data/team/workflows/<name>.md`, and `/<name> <brief>` starts it like any workflow. Shipped workflows and skills keep their names: a saved one cannot take a name in use, nor `plan`.
- A scheduled job's bot may also end with a plan. It waits as a card for you; it never starts by itself. A saved workflow it names with a `START:` line does start (see Loops).

## Loops

A loop is a scheduled job: one bot, one skill and one message, run on a schedule. A bot sets one up from your private thread, and you see it with Undo. Manage them in Settings: open the project, then Loops.

- A new loop starts in Report only: it reads and reports and saves nothing. Settings, General, Automation, *New loops start in* changes that default. You promote a loop to Approval or Auto yourself, on the Loops screen. A loop never raises its own mode or cap.
- A bot that has read outside content (a web page, mail, app data) can still set up a loop, but not above your default mode, and it cannot raise a loop's mode or cap. Every run of that loop then counts as outside content, so in Auto it asks before it saves. To clear that, open Edit on the Loops screen, check the text and Save.
- Every new loop has a stop condition. When a run finds that it holds, the bot ends its reply with `LOOP DONE: <why>` and the loop turns itself off.
- A loop expires after 30 days (Settings, General, Automation, *Loops expire after*; 0 means it never expires). An expired loop pauses until you click Renew. Renewing never runs the slots it missed: it runs once at the next check.
- A loop can wake only when something changed. It can watch a connected app (as before), or Leo Bot's own data: the workspace's waiting cards, one list, its memos or its experiments. The check runs as code before the model, so a quiet run costs nothing.
- A loop can start a saved workflow by ending its reply with `START: /<workflow> <brief>`. The run starts at once in a new thread of the workspace's #general and runs to its end on its own, in the loop's mode: in Auto each step saves its own work with no card (deletes, whole-document replaces and memory still wait for you), in Approval each save waits on its card, in Report only nothing is saved. The loop's cap and the workflow cost cap both hold. Where #general is shared with invited people, the line only offers a *Start* button.
- Before proposing a loop, a bot loads the *loop-design* skill: it picks the loop type and cadence, writes down the stop condition and what the notepad keeps, and shows you the design first. Each item a loop works on gets at most 3 tries; after that the loop stops and lists it for you.
- Two loop templates ship with Leo Bot. *weekly-review-loop* (@cos, Mondays) compares the week with last week's priorities. *signal-sweep* (@research, daily) reports only new outside signals that touch a decision. A template runs only as the bot it was made for.
- The add-on bots bring one template each: *pipeline-watch* (@sales, daily, wakes on the deals list), *reply-watch* (@sales, every 2 hours, wakes on new mail), *runway-check* (@finance, Mondays), *feedback-digest* (@support, Fridays), *daily-plan* (@ops, weekday mornings) and *hiring-watch* (@people, daily, wakes on the candidate list).
- The Loops screen shows each loop's mode, cap, schedule, stop condition, expiry, last and next run, cost over 7 days and its notepad (*State*). It lets you pause, edit, renew or delete each loop.

## Outreach

@sales can run outreach from end to end: `/outreach <who you sell to>` builds a sourced prospect list, drafts one first message per row, then plans every message as its own send. The *reply-watch* loop sorts the replies as they come in.

- Nothing goes out without your click. In a workflow step or a scheduled run every send waits as its own card, even when the bot's app or browser is set to "Sends on its own". Approving the workflow's plan approves no send. In your own chat those settings apply as you chose them.
- When an app refuses an account's login (expired, revoked, a password change), or Composio stops listing an account bots use, Apps shows it as *Lost its login* and no bot calls it. Press *Reconnect* and log in again: the new account takes over every bot's access and the send limit, and the old one is removed. *Remove* drops it.
- Each connected account has a daily send limit: 50 unless you set 1 to 500 in Settings, Apps, *Sends per day*. It counts every bot and workspace using that account for 24 hours. Over the limit, a bot's own send is refused and an Approve click leaves the card waiting.
- Browser sends are paced per site: LinkedIn 120 seconds apart, Instagram 180, other sites 30 (Settings, General, Browser, *Seconds between sends*). A send due within two minutes waits; a later one is refused with the time it can go.
- A reply that asks to stop is marked do-not-contact and gets no answer.
- Results have no metric source. *reply-triage* ends with a tally line (sent, replied, interested, opt-outs) that you save as an evidence entry (`add-evidence`).

## The content pipeline (two stages)

The system splits **cheap idea → expensive content** so you never generate posts
you'll throw away.

1. **Plan** = a calendar of lightweight idea-slots (date, channel targets, pillar, concept).
2. **Expand to full content** = turn one *approved* idea into the finished post
   (hook, caption, structure, hashtags, CTA, visual brief + AI-image prompt).

Status flow (each step is a button on the board):

```
planned → approved_slot → briefed → approved → scheduled → published
                                  (rejected at any point)
```

Content generation uses the **VOICE CASCADE**: project voice (`project.md` body)
→ profile voice (`profile.md` body) → channel guidelines (`channels/<slug>/guidelines.md`).
All three layers are injected automatically.

Generating a new plan (more ideas on the board):

```bash
python3 generate.py plan <profile-slug> \
  --period "2026-06-30 to 2026-07-13" \
  --platforms tiktok,instagram --cadence 3 \
  --focus "optional steer, e.g. push the launch"
# then refresh the dashboard
```

`<profile-slug>` is looked up under `projects/*/profiles/<profile-slug>/` automatically.

Expanding one slot from the terminal (same as the board button):

```bash
python3 generate.py brief <profile-slug> <post-id>
```

---

## Channel guidelines

Each channel has `projects/<project-slug>/profiles/<profile-slug>/channels/<channel-slug>/guidelines.md`
with a `## General` section plus per-platform sections (`## Instagram`, `## TikTok`, …).
These are **injected into every generation** for that channel via the voice cascade,
so your rules ("on IG always Reels", "end with a question") are actually followed.

Edit them in the **Channels** tab on the profile board. **Refine with AI** sends
rough notes through `claude -p` and returns clean structured guidelines into the
editor — review, then **Save** (it doesn't save until you do).

The refine command:
```bash
echo "rough notes..." | python3 generate.py refine-guidelines <channel-slug>
```

`<channel-slug>` is looked up under `projects/*/profiles/*/channels/<channel-slug>/` automatically.

---

## How it works (the one invariant)

```
authored files ──index──▶ ~/.leobot/data/database/data/os.db (read-only) ──▶ dashboard views
      ▲                                                          │
      └──────── mutate FILE ◀── dashboard action ──▶ re-index ───┘
```

- **Authored files = source of truth** (markdown + JSON you write/edit).
- **`os.db` = a derived, disposable index** — fully rebuilt from the files by
  `index.py`. Never hand-edit it; deleting it is safe.
- The **dashboard mutates files, then re-indexes** — it never writes `os.db`
  directly (its DB connection is read-only, so it physically can't).
- A **PostToolUse hook** re-indexes automatically when a source file changes.

Rebuild the index manually anytime (rarely needed):

```bash
python3 index.py
```

---

## Where things live

```
Leo Bot/                     ← the code (~/.leobot/app, or a clone)
├── docs/                    ← this guide
├── database/                ← all DB stuff (the only db-related folder)
│   └── migrations/          ← schema (0001_init.sql); index.py applies *.sql in order
├── index.py                 ← builds os.db from the files
├── generate.py              ← claude -p jobs: plan, brief, refine-guidelines
├── prompts/                 ← prompt templates + platform constraints
├── hooks/reindex.py         ← auto re-index on source edits (PostToolUse)
├── dashboard/               ← db.py (read), fileops.py (write), server.py, app.html
```

Your data lives outside the code, in `~/.leobot/data` (or `$LEOBOT_HOME/data`):

```
~/.leobot/data/
├── database/data/os.db      ← derived index, regenerated
├── portfolio/               ← activities.md, milestones.json
└── projects/                ← all projects (nested: strategy/, products/, profiles/, channels/)
    └── <project-slug>/
        ├── project.md       ← project voice + metadata
        ├── subsections.json ← per-project tab subsection lists (intake, technical, roadmap, validation_tab)
        ├── strategy/        ← intake.md, memos/, experiments/
        ├── products/<slug>/ ← roadmap.md
        └── profiles/<slug>/ ← profile.md, content/, channels/<slug>/
```

---

## ID cascade (canonical references)

Every clickable thing in the dashboard gets a **composed ID**: a dot-separated path
from root → tab → artifact. The string *is* the parent chain — never skip a level.

```
pr2                         project 2
├── sec04                   Positioning & pricing tab
│   ├── mm1                 positioning memo
│   └── mm2                 pricing memo
├── sec03                   Experiments tab
│   └── ex1                 experiment
├── sec05                   Product tab
│   └── pd1                 product
│       └── ft1             roadmap feature
└── pf1                     profile
    ├── sec00               Posts tab
    │   └── po1             plan slot / idea
    │       ├── sl01        slot field (working_title, concept)
    │       └── br1         brief
    │           └── fd01    brief field (caption, slide-1, …)
    └── ch1                 channel
        └── sec00           Guidelines tab
```

**Segment prefixes**

| Prefix | Thing |
|--------|--------|
| `pr` | project |
| `sec` | tab (project section, profile Posts/Setup, channel Guidelines/Setup) |
| `mm` | strategy memo |
| `ex` | experiment |
| `pd` / `ft` | product / feature |
| `pf` / `ch` / `po` | profile / channel / post |
| `sl` / `br` / `fd` | slot field / brief / brief field |
| `vw` | global view (calendar, operations, …) |

**Which tab owns what**

| Tab (`sec`) | Artifacts |
|-------------|-----------|
| `sec01` Overview | assessment memo |
| `sec02` Problem & validation | problem-validation memo |
| `sec03` Experiments | experiments (`ex`) |
| `sec04` Positioning & pricing | positioning, pricing, competitors, icp, channels memos |
| `sec05` Product | products (`pd`) and features (`ft`) |
| `pfN.sec00` Posts | posts (`po`) and everything under them |

Form metadata (project name, profile voice, channel handle, post date/format) has
**no** field ids — edit via the entity id (`pr1`, `pr1.pf1`, `pr1.pf1.sec00.po3`).

**Lookup**

```bash
python3 dashboard/osctl.py get-id-catalog          # full list
python3 dashboard/osctl.py get-id-catalog --text # readable
python3 dashboard/osctl.py resolve-id --id pr2.sec04.mm1
```

In chat/terminal, `@pr2.sec04.mm1` or a bare slug (`acme`) when unambiguous.
Source of truth: `core/ids.py`. Dashboard tab layout from `GET /api/schemas`.

---

## Tab subsections (per project)

The six project tabs (`sec01`–`sec06`) are fixed for every project. **Subsections**
are the ordered `##` headings inside a tab's markdown doc — and they can differ
per project.

| Doc key | File | Tab |
|---------|------|-----|
| `intake` | `strategy/intake.md` | Problem & validation (filtered) |
| `technical` | `technical.md` | Technical |
| `roadmap` | `products/<slug>/roadmap.md` | Product (shared list per project) |

Config: `projects/<slug>/subsections.json`. Defaults ship in `GET /api/schemas`
(`subsections.docs.*.default_subsections`). Runtime reads the project file after
first write or re-index.

```bash
python3 dashboard/osctl.py get-subsections --project demo
python3 dashboard/osctl.py update-subsections --project demo --doc technical \
  --subsections "Stack,Prompt,Tools"
python3 dashboard/osctl.py add-subsection --project demo --doc technical --title "Evals"
python3 dashboard/osctl.py update-validation-tab --project demo \
  --subsections "Stage & evidence,Market,Goals"
```

- `update-subsections` / `add-subsection` — change doc heading lists; normalize
  rewrites the markdown file.
- `update-validation-tab` — choose which **intake** subsections appear on sec02
  (never includes "What it is"; titles must already be in the intake list).
- `update-intake` / `update-technical` / `update-roadmap` — extra `##` headings in
  pasted text auto-register on save.

Source: `core/subsections.py`. Chat and dashboard mutations go through `osctl` /
`fileops` (same normalize path).

---

## Results loop

Experiments and memos stay honest against what actually happened.

- **Metric source.** `osctl set-metric --project demo --stem will-pay --app acme --action ACME_GET_STATS --path data.followers` saves where an experiment's number comes from. Only a read-only app action is accepted; a write action, a URL argument or a paid or blocked app is refused with the reason. `path` is dotted keys, with digits for a list index. `update-experiment` cannot set it.
- **Scoring job.** Create a scheduled job with the `score-experiments` skill (ask a bot in your private thread; manage it in Loops). On each run the server reads every metric source (no click), takes the number, and asks the engine for a verdict against the success and kill criteria written in advance: on track, met, killed or inconclusive. What a source returns is quoted as data and never read by a bot. A failed read or bad path is `inconclusive` with the reason. Calls count against the job's cap.
- **Verdict card.** Each verdict is a card in the job's thread with the number, window, date, criteria and reason. Approve saves the result on the experiment (status `done` for met or killed, `running` for on track) and adds one evidence entry. No saves nothing. A second click does nothing. A repeat run with the same number does not make a second card; a new number replaces the old pending one.
- **Evidence log.** `osctl add-evidence --project demo --text "..." --ref <experiment or assumption id>` appends a dated, numbered entry (ids like `pr1.sec02.ev3`) under the intake's Evidence log. Entries are never edited.
- **Assumptions.** `osctl extract-assumptions` proposes the assumptions a memo rests on from its prose; once you agree, `--items-json` saves them with stable ids (`pr1.sec04.mm1.as2`) that carry across memo versions. `list-assumptions` shows them with their status.
- **Contradictions.** Evidence added against an assumption is judged once; only a contradiction raises a card, and only Approve marks the assumption `contradicted`.
- **Stale memos.** A memo holding a contradicted assumption shows a Stale flag naming the assumption and its evidence, and the state index tells the bots. Stale is worked out on every read, never stored. It clears when a new version replaces that assumption's text.

---

## Typical session

1. `python3 dashboard/server.py` → open the URL
2. Review the **Content board**; reject weak ideas, approve good ones
3. **Expand to full content** on the approved ones; read them in the drawer
4. Spot a recurring rule? Add it in **Channels** → Refine → Save
5. Need more ideas? `python3 generate.py plan <profile-slug> …`, then refresh
6. Strategy work (intake, memos, experiments) is edited as files under
   `projects/<slug>/strategy/`; the dashboard reflects them after a re-index.
