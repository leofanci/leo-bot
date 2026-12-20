"""web_search.py: Leo Bot's own web search, for engines that have none of their own.

Claude Code, Codex, an Anthropic key, OpenAI and OpenRouter search with their provider's tools.
Any other OpenAI-compatible address (Ollama, DeepSeek, LM Studio...) searches here, through the
search key the owner added in Settings, General, Engines (team/engines.json, owner-only):

  tavily   POST https://api.tavily.com/search      (Authorization: Bearer <key>)
  brave    GET  https://api.search.brave.com/res/v1/web/search   (X-Subscription-Token: <key>)

A search returns an answer when the provider gives one, then titles, links and snippets as text.
Results are outside content: the caller marks the turn (dashboard/taint.py) before it runs.
"""
import json
import urllib.error
import urllib.parse
import urllib.request

PROVIDERS = ("tavily", "brave")
TIMEOUT = 20
MAX_BYTES = 1_000_000
MAX_RESULTS = 6
SNIPPET_CHARS = 400


class SearchError(ValueError):
    """Shown to the model as a failed tool call (the tool box shows a ValueError's text)."""


def _get(req, opener):
    try:
        with opener.open(req, timeout=TIMEOUT) as resp:
            return json.loads(resp.read(MAX_BYTES) or b"{}")
    except urllib.error.HTTPError as e:
        raise SearchError(f"the search service returned {e.code}") from None
    except (urllib.error.URLError, OSError, ValueError) as e:
        raise SearchError(f"the search service could not be reached: {type(e).__name__}") from None


def _text(answer, rows):
    lines = [answer.strip()] if isinstance(answer, str) and answer.strip() else []
    for r in rows[:MAX_RESULTS]:
        url = r.get("url") if isinstance(r.get("url"), str) else ""
        if not url.startswith(("http://", "https://")):
            continue
        snippet = " ".join(str(r.get("snippet") or "").split())[:SNIPPET_CHARS]
        lines.append(f"- {str(r.get('title') or '').strip()[:200]} {url}" + (f"\n  {snippet}" if snippet else ""))
    return "\n".join(lines) or "(no results)"


def tavily(query, key, opener=None):
    req = urllib.request.Request("https://api.tavily.com/search", method="POST",
                                 data=json.dumps({"query": query, "max_results": MAX_RESULTS,
                                                  "include_answer": True}).encode(),
                                 headers={"Content-Type": "application/json", "Authorization": f"Bearer {key}",
                                          "User-Agent": "Leo Bot"})
    data = _get(req, opener or urllib.request.build_opener())
    rows = [{"title": r.get("title"), "url": r.get("url"), "snippet": r.get("content")}
            for r in data.get("results") or [] if isinstance(r, dict)]
    return _text(data.get("answer"), rows)


def brave(query, key, opener=None):
    url = "https://api.search.brave.com/res/v1/web/search?" + urllib.parse.urlencode(
        {"q": query, "count": MAX_RESULTS})
    req = urllib.request.Request(url, headers={"Accept": "application/json", "X-Subscription-Token": key,
                                               "User-Agent": "Leo Bot"})
    data = _get(req, opener or urllib.request.build_opener())
    rows = [{"title": r.get("title"), "url": r.get("url"), "snippet": r.get("description")}
            for r in (data.get("web") or {}).get("results") or [] if isinstance(r, dict)]
    return _text(None, rows)


def searcher(setting):
    """query -> (text, usage) for the owner's search key, or None when there is none."""
    provider, key = (setting or {}).get("provider"), (setting or {}).get("key")
    if provider not in PROVIDERS or not key:
        return None
    run = tavily if provider == "tavily" else brave
    return lambda query: (run(query, key), {})
