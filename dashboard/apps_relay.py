"""apps_relay.py — the only connected-apps endpoint a bot can reach.

An app turn's `claude -p` gets one HTTP MCP server pointing back at the
dashboard (POST /api/internal/apps/mcp) with a per-request turn token. The
relay forwards to the person's Composio session for that workspace (pinned
to the accounts the workspace picked), adding the key, and gates every call:

  tools/list   only the search, schema and multi-execute meta tools
  tools/call   each app tool inside a multi-execute: read -> runs now,
               a write on an "act" grant (not a delete, not paid) -> runs now and
               is logged in Approvals as done, unless the request holds outside
               content and the write names a destination this workspace never
               sent to (core/destinations.py): then it is held; not a read on a write grant -> held
               in Approvals (several in one call share a batch: one Approve all),
               a Report only job refuses every non-read, else refused;
               with several accounts of one app, the call names one of them

The bot's body is never forwarded as is: reads are rebuilt into a fresh
multi-execute, so extra fields (workbench sync, ...) never reach Composio.
The gate talks to an `Upstream` (one `forward` method), so other MCP servers
can sit behind it later without touching it.
"""
import hmac
import json
import re
import secrets
import threading
import time

from core import action_log, app_preview, app_rules, approvals, bots, composio, destinations, integrations, owner_steps

MAX_AGE = 1800  # hard cap; a token normally dies with its chat request
METHODS = ("initialize", "ping", "tools/list", "tools/call")
PASS_THROUGH = ("COMPOSIO_SEARCH_TOOLS", "COMPOSIO_GET_TOOL_SCHEMAS")
HELD = "Held for approval ({id}): {title}. It has not run. Tell the user it is waiting in Approvals."
NEW_DESTINATION = ("Held, not run: {title} names {where}, which this workspace has never sent to, and this "
                   "conversation read outside content (mail, pages, app data). A new destination always "
                   "waits for the owner's click.")
HELD_BATCH = ("{n} actions wait for one approval (Approve all in Approvals): {titles}. None has run. "
              "Tell the user the plan is waiting for one click.")
RAN = "Ran on its own: {title}. Say in your reply what went out."
CONNECT = ('"{slug}": no {toolkit} account is connected. This call was not performed. '
           '{steps} Then stop.')
NOT_YOURS = ('"{slug}": {toolkit} is connected, but you may not use it in this project. '
             'This call was not performed. {steps} Then stop.')
READ_GRANT = ('"{slug}": you may only read {toolkit}. This call was not performed. If the job needs it: '
              '{steps} Then stop.')
NOT_SENT = "Did not go out: {title} ({why})."
REFUSED = '"{slug}" is not available to this bot. This call was not performed.'
REPORT_ONLY = '"{slug}" is not a read, and this scheduled job only reports. This call was not performed.'
UNREADABLE = "This call could not be read as a list of app tools. It was not performed."
CAPPED = ("Not sent: {title}. {account} reached today's limit of {daily} sends. Try again tomorrow or ask "
          "the owner to raise it in [Settings, Apps](#/settings/apps).")
# A reply longer than this goes to a file (_shorten): Claude Code saves a result past about 25,000
# tokens where no bot may read it (seen at 51.8 KB of app JSON, which tokenizes densely).
LONG_REPLY = 30000
# The app refused the account's login itself (expired, revoked, a password change): the same
# call can never work until the owner reconnects it. Rate limits and missing permissions are not this.
LOGIN_REFUSED = re.compile(
    r"(?i)(?:\bstatus(?:[ _]?code)?\W{0,3}401\b|\b401\W{0,3}unauthori[sz]ed|\"code\"\W{0,3}190\b|\bcode\W{0,3}190\b"
    r"|error validating access token|session has been invalidated|\binvalid[_ ]grant\b|\binvalid[_ ]token\b"
    r"|access token (?:has )?expired|token (?:has )?(?:been )?(?:expired|revoked)|invalid authentication credentials"
    r"|connected account (?:is )?(?:not active|inactive|expired))")
LOST = ('{toolkit} account {label} lost its login (the app said: {why}). Leo Bot stopped using it. '
        '{steps}')
PICK_ACCOUNT = ('"{slug}": set "account" on the tool to one of your {toolkit} accounts here: '
                '{choices}. This call was not performed.')


class Tokens:
    """Turn tokens: one per chat request, bound to {ws, bot, chat, room, person}."""

    def __init__(self):
        self._live = {}
        self._lock = threading.Lock()

    def mint(self, ctx):
        token = secrets.token_hex(32)
        with self._lock:
            self._live[token] = (dict(ctx), time.time())
        return token

    def lookup(self, token):
        if not isinstance(token, str) or not token:
            return None
        now = time.time()
        with self._lock:
            for live, (ctx, made) in list(self._live.items()):
                if now - made > MAX_AGE:
                    del self._live[live]
                elif hmac.compare_digest(live.encode(), token.encode()):  # bytes: str raises on non-ASCII
                    return dict(ctx)
        return None

    def revoke(self, token):
        with self._lock:
            self._live.pop(token, None)

    def update(self, token, **fields):
        """Add these values to a live token's context (its age stays)."""
        with self._lock:
            if token in self._live:
                ctx, made = self._live[token]
                self._live[token] = ({**ctx, **fields}, made)

    def any_where(self, **match):
        """True while a live (not expired) token's context holds all of these values: a turn
        of that bot is running."""
        now = time.time()
        with self._lock:
            return any(now - made <= MAX_AGE and all(ctx.get(k) == v for k, v in match.items())
                       for ctx, made in self._live.values())

    def revoke_where(self, **match):
        """Revoke every live token whose context holds all of these values."""
        with self._lock:
            for live, (ctx, _) in list(self._live.items()):
                if all(ctx.get(k) == v for k, v in match.items()):
                    del self._live[live]


TOKENS = Tokens()


class Upstream:
    def forward(self, frame, mcp_session_id):
        """(JSON-RPC reply or None for a notification, mcp-session-id)."""
        raise NotImplementedError


class ComposioUpstream(Upstream):
    def __init__(self, person, ws, root=bots.ROOT):
        self.person, self.ws, self.root = person, ws, root

    def forward(self, frame, mcp_session_id):
        sess = composio.ensure_session(self.person, self.ws, self.root)
        try:
            return composio.forward(sess["mcp_url"], frame, mcp_session_id, self.root)
        except composio.ComposioError as e:
            if e.status not in (401, 404):
                raise
        # The session is gone (nothing ran): make a new one and send once more.
        composio.reset_session(self.person, self.ws, self.root)
        sess = composio.ensure_session(self.person, self.ws, self.root)
        return composio.forward(sess["mcp_url"], frame, None, self.root)


def choices_text(ids, root=bots.ROOT):
    known = integrations.known(root)
    return ", ".join(f'"{i}" ({(known.get(i) or {}).get("label") or i})' for i in ids)


def pick_account(call, toolkit, mine, root=bots.ROOT):
    """(account id or None, refusal or None) for one call by a bot that may use `mine`."""
    ids = mine.get(toolkit) or []
    asked = call.get("account")
    if len(ids) == 1 and asked in (None, "", ids[0]):
        return ids[0], None
    if asked in ids:
        return asked, None
    # An account named by its label ("instagram_x" or "@x"), as the bot's notes and Apps show it.
    name = str(asked or "").strip().lstrip("@").casefold()
    known = integrations.known(root)
    named = [i for i in ids if name and str((known.get(i) or {}).get("label") or "").lstrip("@").casefold() == name]
    if len(named) == 1:
        return named[0], None
    return None, PICK_ACCOUNT.format(slug=call["tool_slug"], toolkit=toolkit, choices=choices_text(ids, root))


def no_access(slug, toolkit, ws, bot, root=bots.ROOT):
    """Why a bot with no account of this app cannot run the call: none is connected, or the
    owner has not let this bot use the connected ones in this project."""
    connected = any(row.get("toolkit") == toolkit for row in integrations.known(root).values())
    if connected:
        return NOT_YOURS.format(slug=slug, toolkit=toolkit, steps=owner_steps.allow_app(ws, bot))
    return CONNECT.format(slug=slug, toolkit=toolkit, steps=owner_steps.connect_app())


def _error(rid, code, message):
    return {"jsonrpc": "2.0", "id": rid, "error": {"code": code, "message": message}}


def _text(rid, lines, is_error=False):
    return {"jsonrpc": "2.0", "id": rid,
            "result": {"content": [{"type": "text", "text": t} for t in lines], "isError": is_error}}


def _gate(frame, ctx, sid, upstream, root, catalog, read_only=None):
    rid = frame.get("id")
    params = frame.get("params") if isinstance(frame.get("params"), dict) else {}
    name = params.get("name")
    if name in PASS_THROUGH:  # rebuilt like a read: only the name and arguments travel
        return upstream.forward({"jsonrpc": "2.0", "id": rid, "method": "tools/call",
                                 "params": {"name": name, "arguments": params.get("arguments")}}, sid)
    if name != app_rules.MULTI_EXECUTE:
        return _text(rid, [REFUSED.format(slug=name)], True), sid
    if callable(ctx.get("on_call")):
        ctx["on_call"]()
    calls = app_rules.calls_in(name, params.get("arguments"))
    if calls is None:
        return _text(rid, [UNREADABLE], True), sid
    # Re-read on every call: the owner may change access mid-turn.
    access = integrations.access(ctx["ws"], ctx["bot"], root)
    widest = integrations.effective_grant(ctx["ws"], ctx["bot"], root)
    mine = integrations.accounts_of(ctx["ws"], ctx["bot"], root)
    pinned = integrations.accounts_for(ctx["ws"], root)  # every account the project's session carries
    if catalog is not None:
        cat, paid, holds = list(catalog), frozenset(), frozenset()
    else:
        items = composio.catalog(root)
        cat = [a["slug"] for a in items]
        paid, holds = composio.paid_read_toolkits(items), composio.act_hold_toolkits(items)
    reads, notes, hold, runs, read_accounts = [], [], [], [], []
    read_only = read_only or (lambda slug: composio.tool_read_only(slug, root))
    # "Send without asking" (an act grant) sends on the owner's say-so: the owner chose it per bot
    # and app. What always asks (payments, ads, deletes...) is held by app_rules. Once the request
    # holds outside content, a send naming a destination this workspace never used is held too
    # (core/destinations.py), so injected text cannot pick a recipient. Reads still mark the turn.
    turn = ctx.get("taint")
    toolkits = set(cat) | app_rules.BLOCKED_TOOLKITS
    # No turn to read is counted as outside content: the new-destination rule fails closed.
    outside = True if turn is None else bool(getattr(turn, "outside", True))
    for c in calls:
        fresh = set()
        # The account decides the level: a bot may send from one and only read another.
        tk = app_rules.toolkit_of(c["tool_slug"], toolkits)
        account, refusal = pick_account(c, tk, mine, root) if tk in mine else (None, None)
        grant = {**widest, tk: access[account]} if account in access else widest
        verdict, tk = app_rules.decide(c["tool_slug"], grant, cat, c["arguments"], read_only, paid, holds)
        dests = None
        if verdict == "run":
            dests = destinations.of_arguments(c["arguments"])
            if outside:
                fresh = destinations.unknown(ctx["ws"], dests, root)
            if fresh:
                verdict = "hold"
            elif ctx.get("hold_sends") and tk and app_rules.is_send(c["tool_slug"], tk):
                # A job run or a workflow step: approving the plan never approves its sends.
                verdict = "hold"
        if verdict == "refuse":
            # An app Leo Bot knows but this bot may not use here: the owner can fix that in Settings, Apps.
            known = tk and tk not in app_rules.BLOCKED_TOOLKITS
            notes.append(no_access(c["tool_slug"], tk, ctx["ws"], ctx["bot"], root) if known and tk not in grant else
                         READ_GRANT.format(slug=c["tool_slug"], toolkit=tk,
                                           steps=owner_steps.raise_app(ctx["ws"], ctx["bot"])) if known and grant.get(tk) == "read" else
                         REFUSED.format(slug=c["tool_slug"]))
            continue
        if refusal:
            notes.append(refusal)
        elif verdict == "read" or (verdict == "run" and not ctx.get("report")):
            rec = None
            if verdict == "run":
                # Started before it is forwarded: the account's daily send cap is taken here, once.
                rec = approvals.start_app_run(root, ws=ctx["ws"], room=ctx.get("room"), chat=ctx.get("chat"),
                                              bot=ctx["bot"], person=ctx["person"], toolkit=tk,
                                              slug=c["tool_slug"], arguments=c["arguments"], account=account,
                                              daily=integrations.send_cap(account, root))
                if rec is None:
                    label = (integrations.known(root).get(account) or {}).get("label") or account
                    title = app_preview.build(c["tool_slug"], c["arguments"], tk, account=label)["title"]
                    notes.append(CAPPED.format(title=title, account=label,
                                               daily=integrations.send_cap(account, root)))
                    continue
            # The account travels only when the session has a choice: one account is the pin.
            reads.append({"tool_slug": c["tool_slug"], "arguments": c["arguments"],
                          **({"account": account} if len(pinned[tk]) > 1 else {})})
            read_accounts.append((account, tk))
            if rec is not None:
                runs.append((rec, tk, c, account, len(reads) - 1, None if outside else dests))
        elif ctx.get("report"):  # a Report only job: nothing waits for a click, nothing goes out
            notes.append(REPORT_ONLY.format(slug=c["tool_slug"]))
        else:
            hold.append((tk, c, account, fresh))
    batch = secrets.token_hex(6) if len(hold) > 1 else None
    held = [approvals.add_app_action(root, ws=ctx["ws"], room=ctx.get("room"), chat=ctx.get("chat"),
                                     bot=ctx["bot"], person=ctx["person"], toolkit=tk, slug=c["tool_slug"],
                                     arguments=c["arguments"], account=account, batch=batch)
            for tk, c, account, _ in hold]
    if batch:
        notes.append(HELD_BATCH.format(n=len(held), titles="; ".join(r["preview"]["title"] for r in held[:5])
                                       + (f"; and {len(held) - 5} more" if len(held) > 5 else "")))
    else:
        notes += [HELD.format(id=r["id"], title=r["preview"]["title"]) for r in held]
    notes += [NEW_DESTINATION.format(title=r["preview"]["title"], where=destinations.label(h[3]))
              for r, h in zip(held, hold) if h[3]]
    if not reads:
        return _text(rid, notes, not held), sid
    if turn is not None and len(reads) > len(runs):  # a read's result is app data from here on
        turn.saw_app_data()
    rebuilt = {"jsonrpc": "2.0", "id": rid, "method": "tools/call",
               "params": {"name": app_rules.MULTI_EXECUTE, "arguments": {"tools": reads}}}
    if runs:
        reply, sid = _forward_runs(rebuilt, sid, upstream, ctx, runs, notes, root)
        return _check_logins(reply, read_accounts, ctx, root), sid
    if not notes:
        reply, sid = upstream.forward(rebuilt, sid)
        return _check_logins(reply, read_accounts, ctx, root), sid
    # What was held or refused is told even when the reads fail: a bot that never hears its
    # write was held asks again, and a second card queues the same action twice.
    try:
        reply, sid = upstream.forward(rebuilt, sid)
    except composio.ComposioError as e:
        return _text(rid, [f"The reads did not run ({e})."] + notes, True), sid
    if isinstance(reply, dict) and isinstance(reply.get("result"), dict):
        _check_logins(reply, read_accounts, ctx, root)
        reply["result"].setdefault("content", []).extend({"type": "text", "text": n} for n in notes)
    elif isinstance(reply, dict):
        failed = (reply.get("error") or {}).get("message") if isinstance(reply.get("error"), dict) else None
        return _text(rid, [f"The reads did not run ({str(failed or 'no reply')[:200]})."] + notes, True), sid
    return reply, sid


def _rows(result):
    """[(index in the call, row)] of a multi-execute reply's per-tool results."""
    out = []
    for part in result.get("content") or []:
        try:
            data = json.loads(part.get("text") or "") if isinstance(part, dict) else None
        except ValueError:
            continue
        rows = ((data.get("data") or {}).get("results") if isinstance(data, dict) and isinstance(data.get("data"), dict)
                else None)
        for i, row in enumerate(rows if isinstance(rows, list) else []):
            if isinstance(row, dict):
                out.append((row.get("index") if isinstance(row.get("index"), int) else i, row))
    return out


def _check_logins(reply, accounts, ctx, root):
    """Mark each account whose call the app refused for its login as lost (core/integrations.py),
    so no bot calls it again, and tell the bot what the owner does. `accounts`: (account id or
    None, toolkit) per call, in order. Returns the reply."""
    result = reply.get("result") if isinstance(reply, dict) else None
    if not isinstance(result, dict):
        return reply
    told = set()
    for idx, row in _rows(result):
        resp = row.get("response") if isinstance(row.get("response"), dict) else {}
        if not (resp.get("successful") is False or resp.get("error") or row.get("error")):
            continue
        if not isinstance(idx, int) or not 0 <= idx < len(accounts):
            continue
        account, tk = accounts[idx]
        text = json.dumps({"error": resp.get("error") or row.get("error"), "data": resp.get("data")},
                          ensure_ascii=False)[:4000]
        found = LOGIN_REFUSED.search(text)
        if not account or not found or account in told:
            continue
        told.add(account)
        label = (integrations.known(root).get(account) or {}).get("label") or account
        why = " ".join(text[max(0, found.start() - 80):found.end() + 80].split())[:200]
        integrations.mark_lost(account, why, root)
        others = [a for a in integrations.accounts_of(ctx["ws"], ctx["bot"], root).get(tk, []) if a != account]
        result.setdefault("content", []).append({"type": "text", "text": LOST.format(
            toolkit=tk, label=f'"{label}"', why=why,
            steps=owner_steps.reconnect_app(label, others=[(integrations.known(root).get(a) or {}).get("label") or a
                                                             for a in others]))})
    return reply


def _outcomes(result):
    """{index in the call: error text or None} from a multi-execute reply, for the tools it reports
    on one by one ({"data": {"results": [{"index", "response": {"successful", "error"}}]}} in a
    text part). A tool it does not report on is missing: the caller falls back to the whole reply."""
    found = {}
    for idx, row in _rows(result):
        resp = row.get("response") if isinstance(row.get("response"), dict) else {}
        bad = resp.get("successful") is False or bool(resp.get("error")) or row.get("error")
        found[idx] = str(resp.get("error") or row.get("error") or "the app refused it")[:300] if bad else None
    return found


def _forward_runs(rebuilt, sid, upstream, ctx, runs, notes, root):
    """Send reads with the writes an "act" grant runs on its own, and log each write in Approvals
    (done, failed with the app's reason, or the may-have-run note when the call broke), so the
    owner sees what went out."""
    try:
        reply, sid = upstream.forward(rebuilt, sid)
        line = None
    except composio.ComposioError as e:
        reply, line = None, approvals.STALE_NOTE if e.status is None or e.status >= 500 else f"Failed: {e}"
    ok = isinstance(reply, dict) and isinstance(reply.get("result"), dict)
    if reply is not None and (not ok or reply["result"].get("isError")):  # some calls may have gone out
        line = approvals.STALE_NOTE
    per_tool = _outcomes(reply["result"]) if ok else {}
    ran, failed = [], []
    for started, tk, c, account, idx, clean_dests in runs:
        if line is None and idx in per_tool and per_tool[idx]:
            status, result = "failed", f"Failed: {per_tool[idx]}"
        elif line is None:
            status, result = "done", "Ran on its own."
        else:
            status, result = "failed", line
        rec = approvals.end_app_run(started["id"], status, result, root)
        action_log.record(root, "app_run", ws=ctx["ws"], bot=ctx["bot"], person=ctx.get("person"),
                          chat=ctx.get("chat"), slug=c["tool_slug"], account=account, status=status,
                          arguments=c["arguments"])
        if status == "done":
            if clean_dests:  # sent from the owner's own words: known from now on
                destinations.learn(ctx["ws"], clean_dests, root)
            ran.append(RAN.format(title=rec["preview"]["title"]))
        else:
            failed.append(NOT_SENT.format(title=rec["preview"]["title"], why=result))
    notes = ran + failed + notes
    if not ok:
        return _text(rebuilt.get("id"), [f"The calls did not finish ({line})"] + notes, True), sid
    reply["result"].setdefault("content", []).extend({"type": "text", "text": n} for n in notes)
    return reply, sid


def _shorten(reply, ctx):
    """A reply too long for the bot's engine to show goes to a file in the workspace's results
    folder; the bot gets its path and its start (chat_session.long_result_note)."""
    result = reply.get("result") if isinstance(reply, dict) else None
    parts = result.get("content") if isinstance(result, dict) else None
    if not isinstance(parts, list) or ctx.get("shared"):
        return reply
    text = "\n".join(p.get("text") or "" for p in parts if isinstance(p, dict) and p.get("type") == "text")
    if len(text) <= LONG_REPLY:
        return reply
    from dashboard import chat_session  # the engines' folder rules live there
    try:
        path = chat_session.save_result(text, chat_session.results_dir(ctx.get("ws")), prefix="app")
    except OSError:
        path = None
    if path:
        result["content"] = [p for p in parts if not (isinstance(p, dict) and p.get("type") == "text")] + [
            {"type": "text", "text": chat_session.long_result_note(text, path)}]
    return reply


def handle(frame, ctx, mcp_session_id, upstream, root=bots.ROOT, catalog=None, read_only=None):
    """One JSON-RPC frame from a bot -> (reply or None, mcp-session-id). `catalog` and
    `read_only` stand in for Composio's toolkit list and tool tags (tests)."""
    reply, sid = _handle(frame, ctx, mcp_session_id, upstream, root, catalog, read_only)
    if isinstance(frame, dict) and frame.get("method") == "tools/call":
        reply = _shorten(reply, ctx)
    return reply, sid


def _handle(frame, ctx, mcp_session_id, upstream, root, catalog, read_only):
    if not isinstance(frame, dict):
        return _error(None, -32600, "invalid request"), mcp_session_id
    method = frame.get("method") or ""
    if method.startswith("notifications/"):
        return upstream.forward(frame, mcp_session_id)
    if method not in METHODS:
        return _error(frame.get("id"), -32601, "method not available"), mcp_session_id
    if method == "tools/call":
        return _gate(frame, ctx, mcp_session_id, upstream, root, catalog, read_only)
    reply, sid = upstream.forward(frame, mcp_session_id)
    if method == "tools/list" and isinstance(reply, dict) and isinstance(reply.get("result"), dict):
        tools = reply["result"].get("tools") or []
        reply["result"]["tools"] = [t for t in tools if isinstance(t, dict) and t.get("name") in app_rules.META_EXPOSED]
    return reply, sid
