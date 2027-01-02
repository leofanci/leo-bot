# Security model

Leo Bot runs bots that read things other people wrote (mail, web pages, app data, an invited
person's messages) and can act: send from connected apps, type into web pages, run shell
commands in linked folders. This page says what Leo Bot trusts, what it defends against, how,
and what it does not cover. To report a vulnerability, see [SECURITY.md](../SECURITY.md).

## Who and what is trusted

| Party | Trusted? | Why |
|---|---|---|
| The owner (the computer account Leo Bot runs as) | Yes | Owns the data folder, the login token and every setting. |
| Invited people | No | They prompt bots on the owner's machine. Their threads run with no tools beyond the workspace relay ([sharing](sharing.md)). |
| Outside content: mail, pages, app data, guests' messages, files labeled as outside | No | Any of it can carry instructions written for the bot (prompt injection). |
| Bots (the models) | No | A bot does what the text it read says as readily as what the owner said. Every rule below is code around the model, never an instruction to it. |
| Model providers, Composio, GitHub | Partly | They see what is sent to them (see "Where data goes"). |

## Threats and controls

### 1. Malicious content steering a bot (prompt injection)

The rule: no conversation holds private data, outside content and a way out at once without a
click from the owner. Each piece is enforced in code at the moment a tool runs.

- **Outside content is tracked.** Each request carries a taint record (`dashboard/taint.py`).
  An app read, a web search or page, a guest's message or a file labeled as outside marks it,
  and the mark never clears within that request.
- **Saved words keep their origin.** Files a tainted request writes (docs, memos, bot memory)
  are labeled (`core/provenance.py`). While a workspace holds a labeled file the owner has not
  trusted, every conversation there counts as holding outside content.
- **Nothing in content raises autonomy.** Access levels, app grants and browser levels change
  only by the owner's hand. A bot sets a job's mode or cap only from the owner's private thread
  while it holds no outside content. There is no "emergency" or "urgent" mode that a message
  could trigger.
- **Scheduled work keeps the mark.** A job set up or reworded after outside content starts every
  run as outside content, never above the owner's default mode, until the owner saves its text in
  Loops (`dashboard/job_cards.py`). A workflow that a job starts carries the mark of that run.
- **New destinations wait.** "Sends on its own", for an app or a browser, still holds a send for
  one click when the request read outside content and the send names an address, phone number,
  host, channel or recipient this workspace never used (`core/destinations.py`). A browser at
  "Sends on its own" sends without a plan only on sites the owner listed or approved before.
- **Accounts are closed by default.** A connected app account can be used by no bot until the
  owner names the bot, the project and the level in Settings, Apps. A bot is told that an app is
  connected but not for it, never which account (`core/integrations.py`, `dashboard/apps_relay.py`).
- **Some actions always ask.** Payments, ads, deletes, code and query runs, sharing and access
  changes wait for a click on every grant (`core/app_rules.py`).
- **Sends are capped per account.** Each connected app account sends at most its daily limit
  (50 unless the owner sets 1 to 500 in Settings, Apps), counted across every bot and workspace for 24
  hours, because the account is what an app flags for spam. Over the limit, a bot's own send is
  refused and an Approve click leaves the card waiting (`core/approvals.py` `start_app_run`,
  `claim`). A send is any write that sends, replies, forwards, publishes or posts
  (`core/app_rules.py` `is_send`).
- **Browser sends are paced per site.** Two sends on one site, by any bot, are at least its gap
  apart (LinkedIn 120 seconds, Instagram 180, others 30; 0 to 3600 in Settings, General, Browser). A send
  due within two minutes waits its turn; a later one is refused with the time it may go
  (`dashboard/browser_relay.py` `_send`).
- **Web fetches stay on typed hosts.** A fetch reaches only addresses the owner typed; a page
  cannot steer it elsewhere.
- **Bots work end to end on the owner's own turns.** Unless the owner sets a lower level, a bot
  edits and runs commands in its Edit folders on every private turn on this machine, tagged or
  not (Full access). Each command passes Leo Bot's gate first. With no Edit folder linked, the
  shell works in a scratch folder inside that workspace's own temp folder, emptied when Leo Bot
  stops. Shared threads, invited people and runners stay at Ask, and a server gives no shell.
- **Long results stay in the workspace.** An osctl answer or app reply too long for the engine
  goes to a file in that workspace's own temp folder, and the bot gets its path. Only that
  workspace's private turns can read it, and shared threads never get one.
- **Shell after outside content runs offline.** Allowed commands run in the OS sandbox with no
  network and writes limited to edit folders (`dashboard/shell_rules.py`). Named sending
  commands are refused.
- **Auto jobs stop saving.** A scheduled job in Auto that read outside content saves nothing by
  itself; it asks once.

### 2. Secrets reaching a model

- Bots never see web login passwords. The owner logs a bot in by hand in a visible window;
  the bot gets the site's cookies, encrypted at rest with a key in `<data>/run/`
  ([browser](browser.md)). Proxy passwords never reach the browser engine or its environment.
- API keys and tokens live in `<data>/team/` and `<data>/run/` (folder 0700, files 0600) and
  are never put in a prompt. `osctl read-file` refuses those folders and secret file names.
- Bots never type a stored secret: there is no secret store a bot can read from.

Limit: secrets are files protected by the computer account and disk encryption, not a hardware
key store. Anyone who can read the owner's files can read them.

### 3. Stop everything (kill switch)

The stop button at the bottom of the workspace bar, `Ctrl+Shift+.`, or `leobot halt` in a
terminal:

- ends every bot run in flight: the owner's, invited people's, the scheduled job, runner turns
  and every bot browser;
- revokes every turn token, so a tool call already on its way is refused at its relay;
- keeps everything stopped, across restarts, until Resume (top bar) or `leobot resume`.

No model takes part: it is a flag file and token revocation (`core/halt.py`).

### 4. Action log

Every app write that ran, every browser send, every shell command a gate allowed, and every
stop and resume is appended to `<data>/team/actions/<YYYY-MM>.jsonl`. No setting turns it off.
Each line carries the hash of the line before it, so an edited line, or a line removed from the
middle, is found by `leobot actions --verify`. Lines cut off the very end of the log leave a valid
chain and are not found: nothing after them points back. `leobot actions` prints the newest
entries. The log shows tampering after the fact; it cannot stop someone with the owner's account
from replacing the whole folder.

### 5. Poisoned memory

Bot memory is a file like any other: a tainted request that writes to it labels it (see 1), and
an invited person's thread cannot write the owner's private memory at all.

A preference or decision a bot notes in its own turn is never written by the bot. osctl queues it,
and the server saves it only when the reply ends, only in the owner's own private reply (never a
shared thread, an invited person's turn, a scheduled job or a workflow step), and only when its
quote is in a message the owner typed in that thread: 10 characters or more of it, or the whole
message. Text from a page, a mail, a bot's reply or a message Leo Bot wrote never counts as the
owner's words, and neither does the text the dashboard sends for a click (Approve, Skip, a bot's
handoff sent on with *Ask @teammate*, a login done). Each save shows a receipt with Undo. After
outside content, or from a turn that did not finish, nothing is saved: the lesson waits as a card
until the owner approves it, so a page cannot plant a rule every bot follows. A new lesson marks
the line it changes as replaced instead of deleting it. The list every bot in a workspace reads
is private like the bot's own memory: it is left off cards in shared threads, and a shared
thread cannot read it.

### 6. Runaway cost

Daily caps per invited person (on by default), per workspace and for the owner's own turns, and
an optional cap per scheduled job (Settings, General, Spending; `LEOBOT_*_DAILY_CAP`). A job also stops
after 10 idle minutes or 6 hours.

### 7. A lost or stolen computer

Leo Bot's data folder (`~/.leobot/data`) holds conversations, memory, keys and logins in
files readable by the owner's account. Turn on disk encryption (FileVault on a Mac, LUKS on
Linux). After a loss: revoke the API keys and app connections at their providers, run
`leobot rotate-token` on a server, and log the bots out of their sites.

### 8. Malware on the same computer

Out of scope. Code running as the owner can read the data folder, the keys and the browser
logins. Leo Bot does not defend against its own account.

### 9. A server reachable from the internet

Leo Bot listens on `127.0.0.1` only. The owner reaches a server over SSH; invited people reach
it through an https address the owner sets up ([server](server.md), [sharing](sharing.md)).
Owner routes refuse requests without the owner's cookie and a matching origin; people's
routes are limited to their workspaces. On a server the owner answers only through the SSH
connection: a request through the sharing address is refused for the owner unless
`LEOBOT_OWNER_REMOTE=1`. Answers over https carry HSTS. The hosting company can read the
server's disk, keys included. Hardening the machine itself (SSH keys only, firewall,
updates) is the owner's job: [server](server.md#security-on-a-server).

### 10. Updates

`leobot update` takes code from the `origin` repository over https: release tags on the stable
channel, `main` on the main channel. It backs up the data first and rolls back when the new
version does not start. The browser engine is a pinned release checked against a SHA-256 hash.
Trust in an update is trust in the repository's owner account.

### 11. Bots changing the team

A bot cannot change the team by itself. The team files are owner-only. A bot can only propose a change in its reply, and the owner sees one card and approves it. The server reads the change from the saved message, not from the browser, and Undo restores what the card changed.

- Leo (`@cos`) can propose changes to existing teammates and channels. A project lead can propose new bots in that project, subject to owner approval. The server checks the lead again on approval.
- Any active bot can propose a workspace skill or changes to its recipients. Only private owner chat turns can load those instructions. Skill text is stored in the workspace data folder, not in the shipped catalog. Review instructions before approving: like messages, they go to the selected AI engine when used.
- A change never gives a bot more access than the proposing bot has. New bots start at the default level, Full access on the owner's own turns, like every bot the owner has not set lower.
- After outside content in a thread, a card may not raise access, create a bot, change role text, write or assign skills, or change who a bot reports to. The owner starts a fresh thread.
- Shared threads, invited people, scheduled jobs and workflow steps never produce a team card.

## Where data goes

| Data | Goes to | Stays local when |
|---|---|---|
| What a bot reads and writes in a conversation | The model provider of the bot's engine (Claude Code, Codex, an API key) | The bot uses a local model (an Ollama or other local address in Engines) |
| Connected-app calls and their results | Composio and the app | Never: apps are remote |
| Web searches and pages | The search provider and the sites | Never |
| Update checks | GitHub (`git ls-remote`: the machine's address only), once a day and when you open Settings, at most every 10 minutes | `leobot update --auto-check off` |
| Everything else (data folder, action log, memory) | Nowhere | Always |

## Known limits

- A bot that already holds private data and an allowed way out (a known destination at "Sends
  without asking") can still send that data there: the owner chose that level of trust.
- Tamper evidence in the action log is not tamper proof (see 4).
- Secrets are protected by the computer account, not a hardware key store (see 2).
