"""memory.py — each bot's memory: one markdown list per bot per workspace and scope.

Files stay the source of truth, at the paths `core/bots.py` documents:

  team/memory/<bot>.md                  HQ
  projects/<slug>/team/<bot>.md         that workspace's private memory
  projects/<slug>/team/shared/<bot>.md  its team memory
  projects/<slug>/team/all/notes.md     the list every bot of that workspace reads
  team/memory/all/notes.md              the same list for HQ

The every-bot list is addressed as bot id EVERYONE. It is never a team (shared) memory,
never indexed for recall (it is always read whole) and capped at ALL_CHARS.

One entry per line: `- YYYY-MM-DD [type] text`, type one of fact, preference,
decision. A line without a type (older files, hand edits) reads as a fact. A line a
newer one replaced ends with ` · replaced YYYY-MM-DD`: it stays in the file for the owner
to see, and never reaches a prompt, recall or the index. Every
write to a file holds `<file>.lock`, so a background tidy-up never loses an entry
that landed while it ran.

Recall searches a derived FTS5 index in its own file, `database/data/memory.db`
(never `os.db`, which every reindex swaps out). Each indexed file keeps its stat,
and recall re-reads a file whose stat changed, so a hand edit is never stale.
The index is disposable: missing or corrupt, it is rebuilt; without FTS5, recall
scans the file.
"""
import contextlib
import os
import re
import sqlite3
from dataclasses import dataclass
from datetime import date
from pathlib import Path

try:
    import fcntl
except ImportError:  # pragma: no cover - non-POSIX: writes go unlocked
    fcntl = None

from core import paths

ROOT = paths.DATA
TYPES = ("fact", "preference", "decision")
PINNED = frozenset({"preference", "decision"})
MAX_ENTRIES = 400
CONSOLIDATE_AT = 300
LINE_MAX = 300
TAIL_LINES = 20
RECALL_CHARS = 800
RECALL_MAX = 20
PINNED_IN_CARD = 10
HITS_IN_CARD = 5
# A memory this small goes on the card whole: the model reads every entry and judges what
# matters, so no search wording (and no engine) decides what it sees.
WHOLE_CHARS = 3000
REPLACED_KEEP = 20  # replaced lines a file keeps; past it the oldest goes
EVERYONE = "*"  # in place of a bot id: the list every bot of a workspace reads
ALL_CHARS = 3000  # live lines of that list, newlines included: it goes on every card whole
QUOTE_MAX = 150  # the owner's own words a noted lesson rests on
QUOTE_MIN = 10  # fewer chars count only as the owner's whole message ("yes", "no emoji")
INDEX_RELPATH = Path("database") / "data" / "memory.db"

_SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9-]*$")
_LINE_RE = re.compile(r"^- (\d{4}-\d{2}-\d{2}) (?:\[(fact|preference|decision)\] )?(.*)$")
_REPLACED_RE = re.compile(r" · replaced (\d{4}-\d{2}-\d{2})$")
FULL = "memory is full of decisions and preferences; forget one first"
ALL_FULL = "the list every bot here reads is full: forget a line in Settings first"
CHANGED = "That line changed since: see its memory in Settings."
_SAID = ' · said: "{}"'
# Curly quotes and apostrophes as typed on a phone or a Mac, read as the straight ones.
_STRAIGHT = str.maketrans({"\u2018": "'", "\u2019": "'", "\u201a": "'", "\u201b": "'", "\u201c": '"',
                           "\u201d": '"', "\u201e": '"', "\u201f": '"', "\u00ab": '"', "\u00bb": '"'})


def _probe_fts5():
    try:
        conn = sqlite3.connect(":memory:")
        try:
            conn.execute("CREATE VIRTUAL TABLE probe USING fts5(x)")
        finally:
            conn.close()
        return True
    except sqlite3.Error:
        return False


HAS_FTS5 = _probe_fts5()


def _bots():
    # core.bots re-exports this module's names at its end, so import it lazily:
    # either module can then be imported first.
    from core import bots
    return bots


@dataclass(frozen=True)
class Entry:
    date: str
    type: str
    text: str
    line: str  # the exact file line
    replaced: str = ""  # the date a newer line replaced it; "" while it is live


def parse(line):
    """One file line as an Entry; None for a blank line. Anything odd is a fact."""
    if not (line or "").strip():
        return None
    m = _LINE_RE.match(line)
    if m:
        text, gone = m.group(3), _REPLACED_RE.search(m.group(3).rstrip())
        if gone:
            return Entry(m.group(1), m.group(2) or "fact", text.rstrip()[:gone.start()], line, gone.group(1))
        return Entry(m.group(1), m.group(2) or "fact", text, line)
    s = line.strip()
    text = s[2:] if s.startswith("- ") else s
    gone = _REPLACED_RE.search(text)  # an undated line (a hand edit) a lesson replaced
    return Entry("", "fact", text[:gone.start()], line, gone.group(1)) if gone else Entry("", "fact", text, line)


def memory_path(bot_id, project=None, root=ROOT, shared=False):
    """`shared`: the team memory of a project workspace. HQ has none: nobody joins HQ.
    `bot_id` EVERYONE: the workspace's every-bot list, in its own folder (never a team memory)."""
    if bot_id == EVERYONE:
        if shared:
            raise ValueError("the list every bot reads is never in a shared thread")
        name = os.path.join("all", "notes.md")  # a folder: no bot id can name this file
    elif not _SLUG_RE.fullmatch(bot_id or ""):
        raise ValueError("invalid bot id")
    else:
        name = f"{bot_id}.md"
    root = Path(root)
    if project:
        if not _SLUG_RE.fullmatch(project) or not (root / "projects" / project).is_dir():
            raise ValueError(f"unknown project: {project}")
        team_dir = root / "projects" / project / "team"
        path = (team_dir / "shared" if shared else team_dir) / name
    elif shared:
        raise ValueError("HQ has no team memory")
    else:
        path = root / "team" / "memory" / name
    # The slug checks above already keep it inside root; this says so to path scanners too.
    base, full = os.path.normpath(str(root)), os.path.normpath(str(path))
    if not full.startswith(base + os.sep):
        raise ValueError("memory path outside the data folder")
    return Path(full)


def _read(path):
    try:
        lines = Path(path).read_text(encoding="utf-8").splitlines()
    except OSError:
        return []
    return [e for e in map(parse, lines) if e]


def _live(path):
    return [e for e in _read(path) if not e.replaced]


def _trim_replaced(entries):
    """`entries` keeping only the newest REPLACED_KEEP replaced ones (by the date replaced)."""
    gone = sorted((i for i, e in enumerate(entries) if e.replaced), key=lambda i: entries[i].replaced)
    drop = set(gone[:max(0, len(gone) - REPLACED_KEEP)])
    return [e for i, e in enumerate(entries) if i not in drop]


def _write(path, entries):
    _bots()._atomic_write(Path(path), "".join(e.line + "\n" for e in _trim_replaced(entries)))


@contextlib.contextmanager
def locked(path):
    """Hold `<path>.lock` for one write to a memory file (threads and processes)."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(f"{path}.lock", "a") as fh:
        if fcntl:
            fcntl.flock(fh, fcntl.LOCK_EX)
        try:
            yield
        finally:
            if fcntl:
                fcntl.flock(fh, fcntl.LOCK_UN)


def entries(bot_id, project=None, root=ROOT, shared=False):
    """Every live entry in file order (replaced lines left out); [] when the file is missing
    or the scope invalid."""
    return [e for e in all_entries(bot_id, project, root, shared) if not e.replaced]


def all_entries(bot_id, project=None, root=ROOT, shared=False):
    """Every entry in file order, replaced lines too (the owner's view in Settings)."""
    try:
        return _read(memory_path(bot_id, project, root, shared))
    except ValueError:
        return []


def read_memory(bot_id, project=None, root=ROOT, tail=TAIL_LINES, shared=False, replaced=False):
    got = all_entries if replaced else entries
    lines = [e.line for e in got(bot_id, project, root, shared)]
    return "\n".join(lines[-tail:]) if tail else "\n".join(lines)


def remember(bot_id, text, project=None, root=ROOT, today=None, shared=False, type="fact", *, expected_instance=None):
    """Append one dated, typed entry. Past MAX_ENTRIES the oldest fact goes; a
    decision or preference is never dropped, so a file full of them refuses. EVERYONE:
    the workspace's every-bot list, which refuses past ALL_CHARS instead."""
    if type not in TYPES:
        raise ValueError(f"unknown memory type: {type}; use fact, preference or decision")
    clean = " ".join((text or "").split())
    if not clean:
        raise ValueError("empty memory")
    if len(clean) > LINE_MAX:
        raise ValueError(f"memory line over {LINE_MAX} chars; keep it to one fact")
    new = parse(f"- {(today or date.today()).isoformat()} [{type}] {clean}")
    with _writing(bot_id, project, root, shared, expected_instance) as (path, kept):
        _write(path, _room_for(bot_id, kept, new) + [new])
    return str(path.relative_to(Path(root)))


@contextlib.contextmanager
def _writing(bot_id, project, root, shared, expected_instance):
    """One write to a memory file: (its path, every entry it holds), under its lock and, for a
    bot, its definition's lock with the instance still the expected one. Synced after."""
    path = memory_path(bot_id, project, root, shared)
    if bot_id == EVERYONE:
        with locked(path):
            yield path, _read(path)
        return
    bot = _bots().load_defs(data=root).get(bot_id)
    if bot is None:
        raise ValueError(f"unknown bot: {bot_id}")
    instance = bot.instance if expected_instance is None else expected_instance
    with locked(Path(root) / _bots().BOTS_DIR / f"{bot_id}.md"), locked(path):
        current = _bots().load_defs(data=root).get(bot_id)
        if current is None or current.instance != instance:
            raise ValueError(f"bot changed before memory write: {bot_id}")
        yield path, _read(path)
        sync_file(path, root, force=True)


def _room_for(bot_id, kept, new):
    """`kept` with room for `new`: a bot file drops its oldest facts past MAX_ENTRIES live lines
    (a file full of pinned lines refuses); the every-bot list refuses past ALL_CHARS. Replaced
    lines never count: _write keeps REPLACED_KEEP of them apart."""
    if bot_id == EVERYONE:
        if sum(len(e.line) + 1 for e in kept if not e.replaced) + len(new.line) + 1 > ALL_CHARS:
            raise ValueError(ALL_FULL)
        return kept
    over = sum(1 for e in kept if not e.replaced) + 1 - MAX_ENTRIES
    if over > 0:
        drop = set([i for i, e in enumerate(kept) if e.type == "fact" and not e.replaced][:over])  # oldest facts
        if len(drop) < over:
            raise ValueError(FULL)
        kept = [e for i, e in enumerate(kept) if i not in drop]
    return kept


def note_line(type, text, quote=None, today=None):
    """The file line of a noted lesson: `- YYYY-MM-DD [type] <text> · said: "<quote>"`
    (no said part without a quote). ValueError for anything that cannot be one."""
    if type not in PINNED:
        raise ValueError("a noted lesson is a preference or a decision")
    clean = " ".join((text or "").split())
    if not clean:
        raise ValueError("empty memory")
    if len(clean) > LINE_MAX:
        raise ValueError(f"memory line over {LINE_MAX} chars; keep it to one lesson")
    said = " ".join((quote or "").split()).replace('"', "'")
    if len(said) > QUOTE_MAX:
        raise ValueError(f"--quote over {QUOTE_MAX} chars: quote only the words it rests on")
    line = f"- {(today or date.today()).isoformat()} [{type}] {clean}" + (_SAID.format(said) if said else "")
    if parse(line).replaced:
        raise ValueError("a lesson never ends with a replaced mark")
    return line


def note(bot_id, text, project=None, root=ROOT, *, type, quote=None, replaces=None, today=None,
         expected_instance=None):
    """Save one lesson (see note_line) in a bot's memory or, for EVERYONE, the every-bot list.
    `replaces`: part of exactly one live line there, which is marked replaced. Returns
    {"line", "replaced" (that line as it was, or None), "path"}, or {"duplicate": True} when
    the same lesson is already there."""
    today = today or date.today()
    line = note_line(type, text, quote, today)
    new = parse(line)
    with _writing(bot_id, project, root, False, expected_instance) as (path, kept):
        if any(not e.replaced and (e.type, _lesson(e.text)) == (new.type, _lesson(new.text)) for e in kept):
            return {"duplicate": True}  # the same lesson, whatever words it was said in
        old = None
        part = " ".join((replaces or "").split()).casefold()
        if replaces is not None:
            hits = [i for i, e in enumerate(kept) if part and not e.replaced and part in e.text.casefold()]
            if not hits:
                raise ValueError("--replaces matches no line")
            if len(hits) > 1:
                raise ValueError(f"--replaces matches {len(hits)} lines: quote more of the one you mean")
            old = kept[hits[0]].line
            kept = [*kept[:hits[0]], parse(f"{old.rstrip()} · replaced {today.isoformat()}"), *kept[hits[0] + 1:]]
        _write(path, _room_for(bot_id, kept, new) + [new])
    return {"line": line, "replaced": old, "path": str(path.relative_to(Path(root)))}


def _lesson(text):
    """A line's text without the owner's words it rests on (` · said: "..."`)."""
    return text.split(_SAID.format("")[:-1], 1)[0].casefold()


def undo_note(bot_id, line, project=None, root=ROOT, restore=None):
    """Take back one noted lesson: remove `line` and make `restore` (the line it replaced, as it
    was) live again. ValueError CHANGED, and nothing written, when `line` is gone."""
    path = memory_path(bot_id, project, root)
    target = (line or "").strip()
    with locked(path):
        kept = _read(path)
        at = next((i for i, e in enumerate(kept) if e.line.strip() == target), None)
        if at is None:
            raise ValueError(CHANGED)
        del kept[at]
        back = (restore or "").strip()
        for i, e in enumerate(kept):
            if back and e.replaced and _REPLACED_RE.sub("", e.line.rstrip()) == back:
                kept[i] = parse(back)
                break
        _write(path, kept)
        if bot_id != EVERYONE:
            sync_file(path, root, force=True)
    return "Undone: no longer noted."


def _said_form(text):
    return " ".join(str(text or "").translate(_STRAIGHT).casefold().split())


def _bare(said):
    """A _said_form text without the quote marks or end punctuation around it."""
    return said.strip(" \"'").rstrip(".,;:!?\u2026").strip(" \"'")


def said_in(quote, texts):
    """Whether `quote` is in one of `texts`, read loosely: case, spacing and curly quotes aside,
    and without the quote marks or end punctuation a bot wraps it in. Under QUOTE_MIN chars it
    must be a whole message ("yes", "no emoji"), so one common word backs no lesson; under 3
    chars: never."""
    q = _bare(_said_form(quote))
    if len(q) < 3:
        return False
    said = [_said_form(t) for t in texts or () if isinstance(t, str)]
    return any(q in t for t in said) if len(q) >= QUOTE_MIN else any(q == _bare(t) for t in said)


def forget(bot_id, line, project=None, root=ROOT, shared=False):
    """Delete one entry (exact line, first match). True if removed."""
    path = memory_path(bot_id, project, root, shared)
    target = (line or "").strip()
    with locked(path):
        kept = _read(path)
        for i, e in enumerate(kept):
            if e.line.strip() == target:
                del kept[i]
                _write(path, kept)
                if bot_id != EVERYONE:  # the every-bot list is never indexed
                    sync_file(path, root, force=True)
                return True
    return False


# --------------------------------------------------------------------------- #
# Recall: a derived FTS5 index, one row per entry.
# --------------------------------------------------------------------------- #
# porter: "deals" finds "deal", "hiring" finds "hire" (measured by evals/recall.py).
_TOKENIZE = "porter unicode61 remove_diacritics 2"
_SCHEMA = (
    "CREATE VIRTUAL TABLE IF NOT EXISTS entries USING fts5(path UNINDEXED, workspace UNINDEXED,"
    " scope UNINDEXED, bot UNINDEXED, date UNINDEXED, type UNINDEXED, line UNINDEXED, text,"
    f" tokenize='{_TOKENIZE}')",
    "CREATE TABLE IF NOT EXISTS files(path TEXT PRIMARY KEY, mtime_ns INTEGER, size INTEGER)",
)


def _db_path(root):
    return Path(root) / INDEX_RELPATH


def _drop_index(root):
    db = _db_path(root)
    for f in (db, db.with_name(db.name + "-journal"), db.with_name(db.name + "-wal"),
              db.with_name(db.name + "-shm")):
        f.unlink(missing_ok=True)


def _connect(root):
    db = _db_path(root)
    db.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(db, timeout=5)
    try:
        row = conn.execute("SELECT sql FROM sqlite_master WHERE name = 'entries'").fetchone()
        if row and _TOKENIZE not in (row[0] or ""):  # an index from an older tokenizer: rebuilt
            with conn:
                conn.execute("DROP TABLE IF EXISTS entries")  # another process may have rebuilt it
                conn.execute("DROP TABLE IF EXISTS files")
        for stmt in _SCHEMA:
            conn.execute(stmt)
        conn.execute("SELECT count(*) FROM files").fetchone()
    except BaseException:
        conn.close()
        raise
    return conn


def _with_index(root, fn):
    """Run fn(conn) on the index; a corrupt file is deleted and the call tried once more.
    An OperationalError (busy, locked, no FTS5) is raised as is: the file may be fine."""
    for attempt in (1, 2):
        try:
            conn = _connect(root)
            try:
                with conn:
                    return fn(conn)
            finally:
                conn.close()
        except sqlite3.OperationalError:
            raise
        except sqlite3.DatabaseError:
            if attempt == 2:
                raise
            _drop_index(root)


def _where(path, root):
    """(workspace, scope, bot) of a memory file, from its place under root."""
    parts = Path(path).relative_to(root).parts
    bot = Path(path).stem
    if parts[0] == "team":
        return "hq", "private", bot
    return parts[1], ("shared" if len(parts) == 5 else "private"), bot


def _sync(conn, path, root, force):
    rel = str(path.relative_to(root))
    try:
        st = path.stat()
        sig = (st.st_mtime_ns, st.st_size)
    except OSError:
        sig = None
    row = conn.execute("SELECT mtime_ns, size FROM files WHERE path = ?", (rel,)).fetchone()
    if not force and (tuple(row) if row else None) == sig:
        return
    conn.execute("DELETE FROM entries WHERE path = ?", (rel,))
    conn.execute("DELETE FROM files WHERE path = ?", (rel,))
    if sig is None:
        return
    ws, scope, bot = _where(path, root)
    conn.executemany(
        "INSERT INTO entries (path, workspace, scope, bot, date, type, line, text)"
        " VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        [(rel, ws, scope, bot, e.date, e.type, e.line, e.text) for e in _live(path)])
    conn.execute("INSERT INTO files (path, mtime_ns, size) VALUES (?, ?, ?)", (rel, *sig))


def sync_file(path, root=ROOT, force=False):
    """Replace one file's rows when its stat changed (always with `force`, as writes do).
    Never raises: the index is derived, and a skipped sync only costs a later re-read
    (the file's stat no longer matches its row)."""
    if not HAS_FTS5:
        return
    root = Path(root)
    try:
        _with_index(root, lambda conn: _sync(conn, Path(path), root, force))
    except (sqlite3.Error, OSError):
        pass


def _memory_files(root):
    root = Path(root)
    return (sorted(root.glob("team/memory/*.md")) + sorted(root.glob("projects/*/team/*.md"))
            + sorted(root.glob("projects/*/team/shared/*.md")))


def rebuild_index(root=ROOT):
    """Rebuild the whole index from the files (index.py). Returns rows written."""
    if not HAS_FTS5:
        return 0
    root = Path(root)

    def build(conn):
        conn.execute("DELETE FROM entries")
        conn.execute("DELETE FROM files")
        for f in _memory_files(root):
            _sync(conn, f, root, force=True)
        return conn.execute("SELECT count(*) FROM entries").fetchone()[0]

    return _with_index(root, build)


# Words that match nearly every entry: a query keeps them only when it has nothing else.
_STOPWORDS = frozenset(
    "a about all an and any anyone are as at be been but by can could did do does doing for from "
    "get go going got had has have how i if in into is it its just me my now of on or our ours "
    "please should so still than that the their them then there these they this those to up us "
    "was we were what whats when where which who why will with would you your".split())


def _words(query):
    words = [w for w in re.findall(r"\w+", (query or "").lower()) if len(w) >= 2]
    return ([w for w in words if w not in _STOPWORDS] or words)[:20]


def _stem(word):
    """A rough stem for the substring scan (no FTS5): "hiring" finds "hire"."""
    for suffix in ("ing", "es", "ed", "s"):
        if len(word) - len(suffix) >= 3 and word.endswith(suffix):
            return word[:-len(suffix)]
    return word


# Words people use for the same thing. A query word also finds its group, so a question asked
# in other words ("why did people leave over the summer?") reaches the entry ("churn in August")
# whatever engine wrote the search. Generic business vocabulary only; one group per concept.
_SYNONYM_GROUPS = (
    "churn churned leave left leaving quit quitting cancel cancelled canceled cancellation attrition "
    "unsubscribe unsubscribed",
    "customer customers client clients user users buyer buyers subscriber subscribers",
    "price prices pricing cost costs charge charges fee fees expensive cheap",
    "summer june july august",
    "winter december january february",
    "spring march april",
    "autumn fall september october november",
    "audience target icp persona segment niche positioning",
    "option options choice choices alternative alternatives recommendation recommend",
    "feature features request requested requests ask asked wish wishes",
    "country countries region regions location locations geography international usa uk europe",
    "hire hiring hired recruit recruiting headcount",
    "revenue sales income mrr arr earnings",
    "traffic visits visitors pageviews",
    "competitor competitors rival rivals competition",
    "launch launched release released ship shipped",
    "complaint complaints ticket tickets issue issues problem problems bug bugs",
    "budget spend spending expense expenses",
    "signup signups registration registrations",
    "meeting meetings call calls",
)
_SYNONYMS = {}
for _g in _SYNONYM_GROUPS:
    _members = tuple(_g.split())
    for _m in _members:
        _SYNONYMS.setdefault(_m, _members)
        _SYNONYMS.setdefault(_stem(_m), _members)


def _concepts(words):
    """One tuple of terms per query word: the word, then the words for the same thing."""
    out = []
    for w in words:
        group = _SYNONYMS.get(w) or _SYNONYMS.get(_stem(w)) or ()
        out.append((w, *(t for t in group if t != w)))
    return out


def _has(tokens, term):
    s = _stem(term)
    return any(t.startswith(s) for t in tokens)


def _rank(candidates, words, concepts, limit):
    """Best first: most query words met (in any of their words), then most met word for word,
    then the search's own order. `candidates`: entry lines in that order."""
    scored = []
    for i, line in enumerate(candidates):
        e = parse(line)
        tokens = re.findall(r"\w+", (e.text if e else line).lower())
        met = sum(any(_has(tokens, t) for t in c) for c in concepts)
        if met:
            scored.append((-met, -sum(_has(tokens, w) for w in words), i, line))
    return [line for *_, line in sorted(scored)[:limit]]


def _fts(path, root, terms, limit):
    rel = str(path.relative_to(root))
    match = " OR ".join(f'"{t}"' for t in terms)

    def search(conn):
        _sync(conn, path, root, force=False)
        return [r[0] for r in conn.execute(
            "SELECT line FROM entries WHERE entries MATCH ? AND path = ?"
            " ORDER BY bm25(entries), rowid DESC LIMIT ?", (match, rel, limit))]

    return _with_index(root, search)


def _scan(path):
    """Every live entry, newest first (the no-FTS5 fallback ranks them all)."""
    return [e.line for e in reversed(_live(path))]


def _fit(lines, budget=RECALL_CHARS):
    out, used = [], 0
    for line in lines:
        if used + len(line) > budget:
            break
        out.append(line)
        used += len(line)
    return out


def recall(bot_id, query, project=None, root=ROOT, shared=False, limit=8):
    """Entry lines from one memory file matching `query`, best first, RECALL_CHARS at most.
    Never raises for a bad query, a bad scope or a broken index."""
    words = _words(query)
    try:
        limit = max(1, min(RECALL_MAX, int(limit)))
        path = memory_path(bot_id, project, root, shared)
    except (TypeError, ValueError):
        return []
    if not words:
        return []
    root = Path(root)
    concepts = _concepts(words)
    terms = list(dict.fromkeys(t for c in concepts for t in c))
    lines = None
    if HAS_FTS5:
        try:
            lines = _fts(path, root, terms, max(4 * limit, 40))
        except (sqlite3.Error, OSError):
            lines = None
    if lines is None:
        lines = _scan(path)
    return _fit(_rank(lines, words, concepts, limit))


def newest(bot_id, project=None, root=ROOT, shared=False, limit=8):
    """The newest entry lines, newest first, RECALL_CHARS at most ([] for a bad scope)."""
    try:
        lines = [e.line for e in reversed(entries(bot_id, project, root, shared))]
    except (TypeError, ValueError):
        return []
    return _fit(lines[:max(1, min(RECALL_MAX, int(limit)))])


def card_block(bot_id, project=None, root=ROOT, shared=False, query=""):
    """The memory a bot card carries: pinned entries (decisions, preferences) newest
    first, then the top recall hits for the message that opened the card. "" if none."""
    pinned = [e.line for e in reversed(entries(bot_id, project, root, shared))
              if e.type in PINNED][:PINNED_IN_CARD]
    seen = set(pinned)
    hits = [ln for ln in recall(bot_id, query, project, root, shared,
                                limit=HITS_IN_CARD + PINNED_IN_CARD) if ln not in seen]
    return "\n".join(pinned + hits[:HITS_IN_CARD])


def whole_block(bot_id, project=None, root=ROOT, shared=False):
    """Every entry, newest first, when the memory fits WHOLE_CHARS. "" if empty or larger."""
    text = "\n".join(e.line for e in reversed(entries(bot_id, project, root, shared)))
    return text if len(text) <= WHOLE_CHARS else ""


def everyone_block(project=None, root=ROOT):
    """The workspace's every-bot list, live lines newest first. "" if empty."""
    return "\n".join(e.line for e in reversed(entries(EVERYONE, project, root)))


def matching_block(bot_id, project=None, root=ROOT, shared=False, query=""):
    """A later turn's memory: the top recall hits for its message, minus the pinned lines the
    card already carried. "" if none, or when the card carried the whole memory."""
    if whole_block(bot_id, project, root, shared):
        return ""
    pinned = {e.line for e in entries(bot_id, project, root, shared) if e.type in PINNED}
    hits = [ln for ln in recall(bot_id, query, project, root, shared,
                                limit=HITS_IN_CARD + PINNED_IN_CARD) if ln not in pinned]
    return "\n".join(hits[:HITS_IN_CARD])
