"""codex.py: the codex engine. Runs `codex exec --json` on the person's own login.

Verified against codex-cli 0.162: JSONL events are thread.started {thread_id},
item.started / item.completed {item: {type, text | command | server, tool}} and
turn.completed {usage}; failures are error {message} and turn.failed {error}.
`exec resume <id>` has no --sandbox flag, so the sandbox goes through -c everywhere.

Every turn: read-only sandbox, no user config, shell tool off, connectors and
sub-agents off, osctl through Leo Bot's own MCP relay. On a shell level (the bot's Approve
for me or Full access, server.py) the turn works in its first edit folder instead: a
workspace-write sandbox over its edit folders, the shell tool on, and Leo Bot's PreToolUse
hook (turn_hook.py, passed with -c) asking the gate before each command. Neither level has
network: every Codex run counts as outside content, so nothing may go out. Full access runs
with no approvals; Approve for me routes approvals to Codex's automatic review
(--approve-for-me). Verified live with codex-cli 0.167.2: a -c hook fires under `exec` with
--dangerously-bypass-hook-trust and its deny holds; --approve-for-me runs non-interactively. Codex still keeps tools of its
own that no flag lists (a live probe in the PR shows them), so this is a full-disk
engine: only the owner's private threads, only on the owner's own Mac (registry.pick). It is
never shared_safe. A bot's granted apps come through Leo Bot's apps relay (an MCP server, like
osctl's), with the same rules as on any engine; so does its browser (the browser relay).
"""
import json
import os
import shutil
import subprocess
import tempfile
from pathlib import Path

from dashboard import shell_rules
from dashboard.engines import config, prices
from dashboard.engines.base import (AGENTS_NOTE, TURN_ENV, Engine, SessionLost, drain, gate_vars, stop_child,
                                    system_prompt, turn_vars)
from dashboard.engines.claude_code import (CHAT_MODEL, ESCALATED_MODEL,
    APPS_MCP_PATH, APPS_TOKEN_ENV, APPS_USED_ENV, BROWSER_MCP_PATH, BROWSER_TOKEN_ENV, ENGINE_ENV, HOOK_COMMAND,
    OS_MCP_PATH, OS_TOKEN_ENV, RESULTS_ENV, RUNNER_TOKEN_ENV, results_dir,
)

ENGINE_ID = "codex"
FULL_DISK_NOTE = "This engine can read any file on this computer."
_INSTRUCTIONS_FILE = Path(__file__).with_name("codex_instructions.md")
# Bump when changing the base role: resumed Codex sessions retain their old instructions.
_INSTRUCTIONS_VERSION = 1
OS_TOOL_TIMEOUT = 600  # seconds; matches os_relay.TIMEOUT
COMPLETE_TIMEOUT = 300  # one tool-free call
_OFF = ("features.shell_tool=false", "features.apps=false", "features.multi_agent=false",
        "features.image_generation=false", "features.goals=false")


def _toml(value):
    return json.dumps(value, ensure_ascii=False)  # TOML basic strings share JSON's escapes


def parse_event(obj):
    """(kind, payload) events from one JSONL line, as a list."""
    t = obj.get("type")
    if t == "item.started":
        item = obj.get("item") or {}
        if item.get("type") == "mcp_tool_call" and item.get("server") != "codex":
            return [("tool", f"{item.get('server')}__{item.get('tool')}")]
        if item.get("type") == "command_execution":
            return [("tool", "shell")]
    elif t == "item.completed":
        item = obj.get("item") or {}
        if item.get("type") == "agent_message" and item.get("text"):
            return [("delta", item["text"] + "\n\n")]
    elif t == "turn.completed":
        usage = obj.get("usage") or {}
        tokens = sum(int(usage.get(k) or 0) for k in ("input_tokens", "output_tokens"))
        cached = int(usage.get("cached_input_tokens") or 0)
        parts = prices.usage(int(usage.get("input_tokens") or 0) - cached, 0, cached, usage.get("output_tokens"))
        # Codex reports the turn's input, not each call's: an upper bound on the context.
        return [("done", {"result": None, "subtype": "success", "tokens": tokens, "cost": None, "usage": parts,
                          "context": int(usage.get("input_tokens") or 0)})]
    elif t == "error":
        return [("error", str(obj.get("message") or "Codex failed"))]
    elif t == "turn.failed":
        return [("error", str((obj.get("error") or {}).get("message") or "Codex failed"))]
    return []


class CodexEngine(Engine):
    id = ENGINE_ID
    label = "Codex"
    kind = "cli"
    shared_safe = False
    full_disk = True
    own_sandbox = True  # a shell level runs in Codex's sandbox: Leo Bot's gate does not rewrite commands
    supports = frozenset({"shell", "review", "apps", "browser", "complete", "subagents"})
    reports_tokens = True  # turn.completed carries usage; the login's model is priced as UNKNOWN

    def __init__(self, codex_bin="codex", root=None):
        self.codex_bin = codex_bin
        self.root = root

    def resolve_model(self, model):
        """The server's quick tier (haiku) is the fast model the owner named for Codex, its real-work
        tier (sonnet) the strong one; one not named is the login's own default (None)."""
        if model not in (CHAT_MODEL, ESCALATED_MODEL, None):
            return model
        named = config.cli_models(self.id, *([self.root] if self.root else []))
        if model == ESCALATED_MODEL:
            return named.get("strong") or named.get("fast") or None
        return named.get("fast") or named.get("strong") or None

    def known_models(self):
        """Model names this Mac's Codex login lists (its own cache), for the Settings field."""
        try:
            data = json.loads((Path.home() / ".codex" / "models_cache.json").read_text())
        except (OSError, ValueError):
            return []
        rows = data.get("models") if isinstance(data, dict) else data
        names = [r.get("slug") or r.get("id") for r in rows if isinstance(r, dict)] if isinstance(rows, list) else []
        return [n for n in names if config._model_name_ok(n)][:40]

    def is_fresh(self, session):
        state = session.engine_state.get(self.id) or {}
        return not state.get("session") or state.get("instructions_version") != _INSTRUCTIONS_VERSION

    @staticmethod
    def shell_dirs(policy, tokens):
        """The edit folders a shell-level turn works in, or () when it runs read-only: no shell
        level, no edit folder, or no gate for the hook to ask. An edit folder that is, holds or
        sits inside Leo Bot's own code (shell_rules.code_walls) is never a writable root."""
        if not (getattr(policy, "shell", False) and policy.edit_dirs and not policy.shared and gate_vars(tokens)):
            return ()
        walls = shell_rules.code_walls()
        return tuple(d for d in policy.edit_dirs if not shell_rules.holds_code(d, walls))

    def build_cmd(self, session, policy, model, tokens):
        state = session.engine_state.get(self.id) or {}
        dirs = self.shell_dirs(policy, tokens)
        review = bool(dirs) and getattr(policy, "level", "") == "approve"
        cmd = [self.codex_bin, "exec"]
        if dirs:
            cmd += ["--dangerously-bypass-hook-trust", *(["--approve-for-me"] if review else [])]
        if not self.is_fresh(session):
            cmd += ["resume", state["session"]]
        cmd += ["--json", "--ignore-user-config", "--ignore-rules", "--skip-git-repo-check"]
        if dirs:
            cmd += ["-c", 'sandbox_mode="workspace-write"',
                    "-c", f"sandbox_workspace_write.writable_roots={_toml(list(dirs))}",
                    # No network on either level: every Codex run counts as outside content (its
                    # own tools cannot be watched mid-run), and after outside content nothing goes
                    # out. Its sandbox enforces that for every program, not only the named ones.
                    "-c", "sandbox_workspace_write.network_access=false",
                    "-c", "features.shell_tool=true",
                    "-c", "hooks.PreToolUse=[{matcher=" + _toml("^Bash$") + ",hooks=[{type=\"command\",command="
                    + _toml(HOOK_COMMAND) + ",timeout=30}]}]"]
            if not review:
                cmd += ["-c", 'approval_policy="never"']
        else:
            cmd += ["-c", 'sandbox_mode="read-only"', "-c", 'approval_policy="never"']
        cmd += [
                # Web turns search OpenAI's index ("cached"): no live fetch of a host a page names.
                "-c", f'web_search="{"cached" if policy.web else "disabled"}"',
                "-c", f"model_instructions_file={_toml(str(_INSTRUCTIONS_FILE))}",
                "-c", "project_doc_max_bytes=0", "-c", "skills.include_instructions=false",
                "-c", "skills.bundled.enabled=false",
                # Its own sub-agents (spawn_agent): same sandbox, tools and Leo Bot relays as the turn.
                "-c", "features.multi_agent_v2=true",
                "-c", f"developer_instructions={_toml(system_prompt(session.rail, policy, (AGENTS_NOTE,)))}"]
        for off in _OFF:
            if not (dirs and off == "features.shell_tool=false"):
                cmd += ["-c", off]
        if tokens.os_token and tokens.os_port:
            url = f"http://127.0.0.1:{tokens.os_port}{OS_MCP_PATH}"
            cmd += ["-c", f"mcp_servers.os.url={_toml(url)}",
                    "-c", f"mcp_servers.os.bearer_token_env_var={_toml(OS_TOKEN_ENV)}",
                    "-c", 'mcp_servers.os.default_tools_approval_mode="approve"',
                    # Codex cuts an MCP call off at 60s; revise/generate runs take longer.
                    "-c", f"mcp_servers.os.tool_timeout_sec={OS_TOOL_TIMEOUT}"]
        if tokens.apps_token and tokens.apps_port:  # the bot's granted apps, through Leo Bot's relay
            url = f"http://127.0.0.1:{tokens.apps_port}{APPS_MCP_PATH}"
            cmd += ["-c", f"mcp_servers.apps.url={_toml(url)}",
                    "-c", f"mcp_servers.apps.bearer_token_env_var={_toml(APPS_TOKEN_ENV)}",
                    "-c", 'mcp_servers.apps.default_tools_approval_mode="approve"',
                    "-c", f"mcp_servers.apps.tool_timeout_sec={OS_TOOL_TIMEOUT}"]
        if self._browser(policy, tokens):  # the bot's browser, through Leo Bot's browser relay
            url = f"http://127.0.0.1:{tokens.browser_port}{BROWSER_MCP_PATH}"
            cmd += ["-c", f"mcp_servers.browser.url={_toml(url)}",
                    "-c", f"mcp_servers.browser.bearer_token_env_var={_toml(BROWSER_TOKEN_ENV)}",
                    "-c", 'mcp_servers.browser.default_tools_approval_mode="approve"',
                    "-c", f"mcp_servers.browser.tool_timeout_sec={OS_TOOL_TIMEOUT}"]
        if model:
            cmd += ["-m", model]
        return cmd

    @staticmethod
    def _browser(policy, tokens):
        return bool(getattr(policy, "browser", False) and not policy.shared
                    and getattr(tokens, "browser_token", None) and getattr(tokens, "browser_port", None))

    def turn_env(self, policy, tokens):
        drop = (APPS_TOKEN_ENV, APPS_USED_ENV, OS_TOKEN_ENV, ENGINE_ENV, RUNNER_TOKEN_ENV, BROWSER_TOKEN_ENV,
                *TURN_ENV)
        return {**{k: v for k, v in os.environ.items() if k not in drop},
                "LEOBOT_WORKSPACE": policy.workspace or "hq",
                **({} if policy.shared else {RESULTS_ENV: results_dir(policy.workspace)}),
                **turn_vars(policy),
                **({OS_TOKEN_ENV: tokens.os_token} if tokens.os_token else {}),
                **({APPS_TOKEN_ENV: tokens.apps_token} if tokens.apps_token else {}),
                **({BROWSER_TOKEN_ENV: tokens.browser_token} if self._browser(policy, tokens) else {}),
                **({APPS_USED_ENV: "1"} if policy.apps_used else {}),
                **(gate_vars(tokens) if self.shell_dirs(policy, tokens) else {})}

    def turn(self, session, text, policy, model, tokens):
        self.check(policy)
        had_session = bool((session.engine_state.get(self.id) or {}).get("session"))
        if had_session and self.is_fresh(session):
            # ChatSession retries with the visible conversation recap and a fresh app role.
            session.engine_state[self.id] = {}
            raise SessionLost("Codex's app instructions changed.")
        session.engine_state.setdefault(self.id, {})
        try:
            dirs = self.shell_dirs(policy, tokens)
            proc = subprocess.Popen(self.build_cmd(session, policy, self.resolve_model(model), tokens),
                                    cwd=dirs[0] if dirs else session.repo_dir, env=self.turn_env(policy, tokens),
                                    stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                    text=True, bufsize=1)
        except FileNotFoundError:
            yield ("error", "Codex is not installed on this machine.")
            return
        session._proc = proc
        stderr = drain(proc.stderr)
        try:
            proc.stdin.write(text + "\n")
            proc.stdin.close()
        except BrokenPipeError:  # it died at once: its own error, read below, is what to show
            pass
        errors = []
        try:
            for line in proc.stdout:
                try:
                    obj = json.loads(line)
                except ValueError:
                    continue
                if obj.get("type") == "thread.started" and obj.get("thread_id"):
                    session.engine_state[self.id] = {"session": obj["thread_id"],
                                                     "instructions_version": _INSTRUCTIONS_VERSION}
                for ev in parse_event(obj):
                    if ev[0] == "error":
                        errors.append(ev[1])
                    else:
                        yield ev
            proc.wait()
            err = stderr()[:500]
            if proc.returncode not in (0, None) or errors:
                detail = errors[-1] if errors else err
                if had_session and "no rollout found" in f"{detail} {err}".lower():
                    session.engine_state[self.id] = {}
                    raise SessionLost(detail)
                yield ("error", detail or "Codex failed. Check `codex login status`.")
        finally:
            stop_child(proc)
            try:
                proc.stdout.close()
            except OSError:
                pass
            session._proc = None

    # ---- one-shot calls (workflow checks, the contradiction judge, memory tidy-up) ---- #
    def complete(self, prompt, stdin_text, model):
        return self.complete_metered(prompt, stdin_text, model)["text"]

    def complete_metered(self, prompt, stdin_text, model):
        """One Codex call with no tools: no shell, web, apps or MCP, a read-only sandbox, an
        empty folder, nothing saved. `prompt` replaces Codex's own base instructions, and the
        input is untrusted text, so nothing in it can run anything."""
        with tempfile.TemporaryDirectory(prefix="leobot-codex-") as tmp:
            role = Path(tmp) / "role.md"
            role.write_text(prompt)
            cmd = [self.codex_bin, "exec", "--ephemeral", "--json", "--ignore-user-config", "--ignore-rules",
                   "--skip-git-repo-check", "-c", 'sandbox_mode="read-only"', "-c", 'approval_policy="never"',
                   "-c", 'web_search="disabled"', "-c", f"model_instructions_file={_toml(str(role))}",
                   "-c", "project_doc_max_bytes=0", "-c", "skills.include_instructions=false",
                   "-c", "skills.bundled.enabled=false"]
            for off in _OFF:
                cmd += ["-c", off]
            picked = self.resolve_model(model)
            if picked:
                cmd += ["-m", picked]
            env = {k: v for k, v in os.environ.items()
                   if k not in (*TURN_ENV, OS_TOKEN_ENV, APPS_TOKEN_ENV, BROWSER_TOKEN_ENV, RUNNER_TOKEN_ENV)}
            try:
                proc = subprocess.run(cmd, input=stdin_text or "Begin.", capture_output=True, text=True,
                                      cwd=tmp, env=env, timeout=COMPLETE_TIMEOUT)
            except FileNotFoundError:
                raise RuntimeError("Codex is not installed on this machine.") from None
            except subprocess.TimeoutExpired:
                raise RuntimeError("Codex took too long.") from None
        text, done, errors = [], None, []
        for line in proc.stdout.splitlines():
            try:
                obj = json.loads(line)
            except ValueError:
                continue
            for kind, payload in parse_event(obj) if isinstance(obj, dict) else ():
                if kind == "delta":
                    text.append(payload)
                elif kind == "done":
                    done = payload
                elif kind == "error":
                    errors.append(payload)
        if proc.returncode != 0 or errors or done is None:
            raise RuntimeError(errors[-1] if errors else (proc.stderr.strip()[:300] or "Codex failed"))
        return {"text": "".join(text).strip(), "model": picked or "codex", "usage": done["usage"],
                "cost": None, "truncated": False}

    def status(self):
        path = shutil.which(self.codex_bin)
        row = {"id": self.id, "label": self.label, "kind": self.kind, "installed": bool(path), "ok": False,
               "full_disk": True, "detail": "not installed"}
        if not path:
            return row
        try:
            out = subprocess.run([path, "login", "status"], capture_output=True, text=True, timeout=15)
            row["ok"] = out.returncode == 0
        except (OSError, subprocess.SubprocessError):
            pass
        row["detail"] = (f"logged in. {FULL_DISK_NOTE} Used only on your private threads."
                         if row["ok"] else "run: codex login")
        return row
