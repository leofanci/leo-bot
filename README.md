<div align="center">
  <img src="docs/brand/leo-bot-wordmark.svg" alt="Leo Bot" width="268">

  <h1>Your projects. Your people. Your AI team.</h1>

  <p>Bring people and AI teammates into shared project channels. Give each AI teammate a job, files and instructions, then review the work together.</p>

  <p><a href="#see-leo-bot-in-action">Screenshots</a> · <a href="#install">Run from source</a> · <a href="#what-you-can-do">What you can do</a> · <a href="docs/sharing.md">Team access</a></p>
</div>

![Illustrated tropical shoreline](docs/brand/beach-banner.webp)

Leo Bot is a local-first workspace for teams and individual builders. Projects keep plans, products, profiles, channels and conversations in context. AI teammates work with scoped skills, memory, engines and folder access. You can run it on your Mac or a server; your workspace files live on that host. Connected AI engines process the context you give them.

## See Leo Bot in action

In this fictional workspace, the Fieldnotes team plans a beta for Trail Journal.

**Project channels.** Tag `@product` in the launch channel and review the beta plan in the same thread.

![The Fieldnotes launch channel with a beta plan from the Head of Product](docs/screenshots/project-channel.webp)

**AI teammates.** In **Settings**, each project lists its bots: open one to say what it does there and which accounts it may use. **Settings, Apps** says which bot may use which account.

![The launch conversation beside the Head of Product’s settings and skills](docs/screenshots/ai-team.webp)

## Install

**Requirements:** macOS or Debian/Ubuntu, Git and Python 3.10+. Connect a supported AI engine or use a logged-in Claude Code CLI for AI work. Provider fees and limits apply.

There is no published release installer yet. Copy the HTTPS clone URL from this repository's **Code** menu, then run:

```sh
git clone <repository-url> leo-bot
cd leo-bot
python3 dashboard/server.py
```

Open the login link printed in the terminal. It contains a per-run token; opening the bare localhost address does not log you in. On macOS, you can build the desktop app with `scripts/build-app.sh` after installing Xcode Command Line Tools. [Server setup](docs/server.md) covers always-on hosting.

## What you can do

- **Work in project channels.** Invite colleagues, assign an AI teammate in a conversation and review its proposal beside project context. Shared threads do not give guests access to the owner's linked folders or connected apps. [Sharing guide](docs/sharing.md)
- **Shape each teammate.** Set instructions, skills, memory and engine for a role. Give it only the folders and access its job needs.
- **Keep project structure.** Maintain intake, evidence, memos, experiments, roadmaps, content plans and activities as distinct artifacts, rather than one long chat. Files are the source of truth; SQLite is a rebuildable index.
- **Schedule repeat work.** Run a job later or on a cadence, inspect its history and choose whether writes need approval.
- **Control consequential work.** Set bot access levels, review proposed saves and app actions, and stop in-flight work. [Security model](docs/security.md)

## Linked folders

A workspace can link folders on the machine running Leo Bot as **Read** or **Edit**. A teammate can be restricted to selected folders and permissions. Linked folders remain private to the owner; invited people and shared threads cannot open them. AI engines may receive context you authorize for a task. See [folder access and security](docs/security.md) for the limits of each engine and access level.

## Where your data lives

An installed copy keeps data under `~/.leobot/data/`; a source checkout uses that same home folder. Project files, chats, team settings and portfolio activity live there, outside the public repository. `leobot backup` creates a local snapshot, but you must keep your own off-machine backup. Updates never touch your data: `leobot update` changes only the code in `~/.leobot/app`, takes a snapshot of `~/.leobot/data` first, and refuses to run if the data folder is inside the app folder. If a new version fails to start, it goes back to the old code. Your data is put back from that snapshot only if the new version had already changed its format, and what you had at that moment is saved first. `leobot uninstall` keeps your data unless you add `--data`. On a server, the hosting provider can read the host's disk. [Server and backup details](docs/server.md#backups)

## Develop and contribute

From a clone, run `python3 dashboard/server.py`. Stop another Leo Bot instance first if it uses the same home folder. Run tests with:

```sh
python3 -m unittest discover -t . -s tests
```

The `-t .` flag matters: it keeps tests away from your real home data. To use repository skills in a plain Claude Code terminal session, copy `skills/*` into your Claude Code skills directory; the Leo Bot dashboard loads them itself.

Public repository must contain **no usage data**. Keep real projects, profiles, posts, credentials and private notes out of tracked files. Before contributing, run `python3 -m unittest tests.test_no_usage_data`; enable local privacy hooks with `git config core.hooksPath .githooks`. Do not archive your working directory. For a clean committed tree, `scripts/export-public.sh` exports Git-tracked content only.

More detail: [usage guide](docs/guide.md) · [browser automation](docs/browser.md) · [engines](docs/engines.md) · [canvases](docs/canvases.md) · [runners](docs/runners.md)

## License

Copyright 2026 the Leo Bot author. Leo Bot is **open source** under the [GNU Affero General Public License v3.0](LICENSE) (`AGPL-3.0-only`). Use it for anything, your business included, change it and share it. If you distribute a changed version, or let others use one over a network, you must offer them its source under the same license. The bundled xterm.js terminal is MIT-licensed; see `dashboard/vendor/LICENSE-xterm`.
