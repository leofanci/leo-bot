# Engines: what runs your bots

Connect providers in Settings, General, Engines. The same page sets the default for your messages, for invited people and for the terminal. Each reply says what it ran on.

| Engine | Login | Where it can run | Who it can answer |
|---|---|---|---|
| **Claude Code** | your Claude subscription or a key | Mac, server, runner | you |
| **API key**: Anthropic, OpenAI, OpenRouter, Ollama, any OpenAI-compatible address | a key you add | Mac, server | you and invited people |
| **Codex** | your ChatGPT login | your own Mac | you, in private threads |
| **Other CLIs** over ACP: Gemini CLI, OpenCode | that CLI's login | your own Mac | you, in private threads |
| **Runner** ([docs](runners.md)) | a person's own Claude login | their Mac | that person |

## Who runs on what

- Your messages: your default engine. A workspace can have its own.
- A bot: its engine on its page in the project, then the project's engine (*Engine and limits*), then its pick for
  every project (Settings, All bots), then your default. A project model overrides the bot’s default:
  Auto (the fast model for quick turns, the strong one for real work), Always fast or Always
  strong. On an API key, fast and strong are the two models you named for it. On Codex, name
  them under Settings, General, Engines, Models; one you leave empty uses your login's default.
- Sub-agents: on Claude Code and Codex a bot may split a big job across its engine's own
  sub-agents, with the same tools and rules. On every engine it can also CONSULT teammates
  and send FIND lookups.
- Web search: Claude Code, Codex and an Anthropic key search with their own tools. On an
  OpenAI-compatible key, bots get a `web_search` tool that uses the provider's own search:
  OpenAI's Responses API or OpenRouter's web plugin (both bill each search). Other
  OpenAI-compatible addresses (Ollama, DeepSeek...) search with the Tavily or Brave key you
  add under Settings, General, Engines, *Web search for keys without their own*; without one they
  fetch only pages you name.
- Invited people: the API key you pick under **Invited people**, or their own runner.
  With neither, bots tell them so and nothing is spent. They never use your login.
- Connected apps: Claude Code or an API key.
- Content jobs (plans, briefs), workflow checks, the contradiction check and memory tidy-up:
  the engine of the turn that started them. On Codex they run as one call with every tool off.
  CLIs over ACP keep tools of their own, so jobs started there use Claude Code or your people
  key, and a workflow check runs as a turn in the thread.

## Why Codex and other CLIs stay on your Mac

Those CLIs keep tools of their own that Leo Bot can't fully switch off, so a bot on one
may be able to read any file your user can. They run only where that equals you running
the CLI in your own terminal: your private threads, on your own machine, with no
connected apps. A thread anyone else can see moves to the people key, or tells you to
pick one. Claude Code and API keys are locked down in shared threads (see
[sharing](sharing.md)).

## Linked folders

On Claude Code and API-key engines, bots can change files in a workspace's Edit folders
on a tagged message, never git, editor or secret files. **Codex and other CLIs over ACP
are read-only in linked folders**: their own tools have no per-folder rule for that
never-write list, so Leo Bot never gives them edit access, and Settings, General, Engines says so.

## Your own CLI setup stays out

Claude Code and Codex start without your own plugins, skills and settings, so a bot never
picks up your personal setup. CLIs over ACP start as clean as they allow: Gemini CLI with
`-e none` (no extensions), OpenCode with `OPENCODE_DISABLE_CLAUDE_CODE=1` (no
`~/.claude/CLAUDE.md` or `.claude/skills`). Neither can skip its own context files
(`GEMINI.md`, `AGENTS.md` and OpenCode's own config), so Settings, General, Engines marks them
"Loads its own context files". To get Leo Bot's short reply style, use the Short replies
setting (Settings, General, Preferences), not a plugin of your own.

## Keys

Keys live in `team/engines.json`, owner-only. No bot can read that file and no screen
shows more than the last four characters.
