"""shell_rules.py: what a bot's shell may run (a bot on Full access, dashboard/engines/access).

Two walls, checked by the taint gate (dashboard/taint.py) the moment a command would run:

  1. Never, whatever the level or the conversation: commands that wreck the machine. A
     recursive delete of the disk root, the home folder or a system folder; formatting or
     erasing a disk; writing raw to a disk device; a fork bomb; killing every process;
     shutting down. A command Leo Bot cannot read (unbalanced quotes) is refused too. It is
     read as the shell reads it (`_flatten`): each line is its own command, and a
     here-document is text for the program it feeds, or commands when a shell runs it.
  2. Once the conversation holds outside content or app data (taint.Turn.outside): commands
     that send things off this machine (curl, wget, ssh, scp, rsync, nc, git push, a package
     publish, gh, mail). A page or a mail could tell the bot to ship private data out.

The names in wall 2 are a first check only: a program the bot writes could still open a socket.
So once outside content is in, an allowed command also runs inside the operating system's
sandbox (`sandboxed`, macOS sandbox-exec): no network but this machine's own (localhost, which macOS 27 refuses as well), no
DNS, writes only in the bot's edit folders and the temp folders (never a .git hook or config),
and no way to hand work to a process outside it (launchd, Apple events, open, osascript,
crontab). Codex has its own sandbox for this (dashboard/engines/codex.py). A Mac without
sandbox-exec, or another system, keeps wall 2 alone. Before outside content, Full access means
the bot runs commands as the owner does, but for Leo Bot's own code (the code wall, below).

The code wall, on every level, before and after outside content (`code_walls`): no bot command
changes Leo Bot's own code (REPO), the Python that runs osctl (`_python_dirs`) or the turns'
working folder (core.paths.TURN_CWD, where `python3 -m dashboard.osctl` starts), nor renames a
folder above them. So every allowed command but the plain osctl form runs sandboxed from the
first one: before outside content with the internet, writes and localhost as before, plus the
code denies and the hand-off denies (a hand-off would run the command outside the sandbox);
after outside content the write limit above plus the code denies. With no sandbox, a command
whose parsed target writes there (`writes_code`: a word or redirect target of a program that
can write) is refused with CODE_OFF. That check reads the command only: a program the bot
writes could still change the code, a limit the docs state.

A third wall while the run has a browser (its level above off, taint.Turn.browsing): the
browser relay is the only way a bot reaches a browser, so every command runs sandboxed from the
first one, outside content or not, and the sandbox also denies the browser's back doors
(`browser_walls`): every localhost port from the first command (a Chrome debug port, the bot
browser's own CDP port, whatever port they use), the engine's folder ~/.agent-browser (its
session sockets and saved logins: no read, write or connect), Leo Bot's <data>/run (the engine
key, the typed text) and writes to <data>/team (approvals, browser settings, the sandbox
profiles), Leo Bot's own code (REPO) and the Python that runs osctl (sys.prefix, sys.base_prefix,
the folder of sys.executable, its site-packages folders). Writes go only to the edit and temp folders from the first
command, and no folder above a walled one can be renamed (each ancestor up to the home folder
or / is denied as itself: a rename otherwise moves the folder out from under its path rule).
Before outside content the internet stays open. A run with no browser is kept from Leo Bot's part
of the engine folder too, and after outside content from the debug switch port and the engine's
live view ports (`_engine_denies`): another bot's session may be open there. With no sandbox, a browser level that can send (write, act) refuses the command (and
server.py refuses the turn up front); at Only reads the command runs as before.

Every profile Leo Bot writes to a file also denies writes to that file's folder, and the
rename of each folder above it, so no command it wraps can swap the profile of the next one.

The canvas wall, on every profile (`canvas_read_denies`): canvases and lists hold per-item outside
content labels that only the server's get-canvas/get-list hand over (core/canvases.py), so no
command reads or writes <data>/projects/<ws>/canvases, .../lists, <data>/team/canvases or
<data>/team/lists. With no sandbox, a command whose words name one of those, the data folder or a
folder between them (`reads_canvases`), or a recursive read of a folder above the data folder, is
refused with CANVAS_OFF. Codex runs commands in its own sandbox, so the gate runs that same check
on its commands (taint.Gates.shell). Like the code check, that reads the command only.

The one command that runs outside the sandbox, a plain `python3 -m dashboard.osctl ...`, is
rewritten to run Leo Bot's own osctl only: this server's own Python (sys.executable) in
isolated mode (-I: no current folder, no PYTHONPATH, no user site on sys.path) with the repo
put on sys.path explicitly, from the repo folder. A bot that writes dashboard/osctl.py into its
edit folder never gets that file run outside the sandbox. (-P needs Python 3.11; Leo Bot
supports 3.10.)
"""
import fnmatch
import glob as _glob
import hashlib
import os
import posixpath
import re
import shlex
import shutil
import sys
import tempfile
from pathlib import Path

# Words that run the next word as the command.
_WRAPPERS = {"sudo", "nohup", "env", "command", "exec", "time", "nice", "ionice", "caffeinate", "doas"}
_SEPARATORS = {";", "&&", "||", "|", "&", "\n"}
_SYSTEM = {"/", "/bin", "/boot", "/dev", "/etc", "/home", "/lib", "/lib64", "/opt", "/private", "/sbin",
           "/usr", "/var", "/system", "/library", "/applications", "/users", "/volumes", "/cores", "/root",
           "/srv", "/mnt", "/proc", "/sys"}
_HOME = re.compile(r"^(~|\$home|\$\{home\})(/.*)?$")
_FORK = re.compile(r":\s*\(\s*\)\s*\{[^}]*:\s*\|\s*:")
_RAW_DISK = re.compile(r">\s*/dev/(r?disk\d|sd[a-z]|nvme\d|hd[a-z]|xvd[a-z]|vd[a-z]|mmcblk\d)")
_SENDS = {"curl", "wget", "ssh", "scp", "sftp", "rsync", "ftp", "telnet", "nc", "ncat", "netcat", "socat",
          "mail", "mailx", "sendmail", "gh", "aria2c", "httpie", "http", "https", "lftp", "smbclient"}
_PUBLISH = {"npm", "pnpm", "yarn", "twine", "cargo", "gem", "poetry", "flit", "docker", "podman"}

NEVER = "This command could wreck the machine, so Leo Bot never runs it."
UNREADABLE = "Leo Bot could not read this command (unbalanced quotes): write it plainly."
BROWSER_SHELL_OFF = ("This did not run: {bot}'s browser is set to {browser} and its shell "
                     "to {shell}, and on {engine} Leo Bot cannot keep that shell away from the browser, "
                     "so a command could send past your approvals. On [its settings page]({page}), set the "
                     "browser to Only reads or Off, or "
                     "the shell to a level without commands, then ask again.")
# The same pair on a turn: the turn still runs, with file edits and osctl but no commands.
BROWSER_SHELL_NOTE = ("## Shell off this turn\n"
                      "Your browser is set to {browser}, and on {engine} Leo Bot cannot keep a shell away from "
                      "it, so shell commands (other than osctl) are off this turn. Edit files and use osctl. If "
                      "the work needs a command, give the owner the one change: on [your settings page]({page}), "
                      "set the browser to Only reads or Off.")
NO_SANDBOX = ("This bot's browser can send, and this machine has no sandbox to keep shell commands away from "
              "the browser, so shell commands are off while it browses. Ask the owner to set the browser to "
              "Only reads or Off, or the shell level lower.")
CODE_OFF = "Leo Bot's own code and the Python that runs it are never changed by a bot. Work in your edit folder."
CANVAS_OFF = ("Canvases and lists are read only through osctl get-canvas and get-list, never by a shell "
              "command: they carry labels a file read would lose.")
SENDS_OFF = ("This conversation holds outside content or app data, so commands that send things off "
             "this machine (curl, wget, ssh, scp, rsync, git push, a publish, gh, mail) are off. Do the "
             "local work; tell the owner what to push or send.")


# A here-document fed to one of these runs as commands, so its text is read as commands too.
_RUNS_TEXT = {"bash", "sh", "zsh", "dash", "ksh", "fish", "eval", "source", ".", "su", "sudo", "doas",
              "xargs", "ssh", "parallel"}
_WORD_END = frozenset(" \t\n;&|<>()")
_HEREDOC_OP = re.compile(r"<<-?[ \t]*")


def _heredoc_word(command, i):
    """(delimiter, index after it) of the here-document word that starts at command[i], quotes
    taken off as the shell does, or None when there is none."""
    out, n = [], len(command)
    while i < n and command[i] not in _WORD_END:
        ch = command[i]
        if ch in "'\"":
            j = command.find(ch, i + 1)
            if j < 0:
                return None
            out.append(command[i + 1:j])
            i = j + 1
        elif ch == "\\" and i + 1 < n:
            out.append(command[i + 1])
            i += 2
        else:
            out.append(ch)
            i += 1
    word = "".join(out)
    return (word, i) if word else None


def _flatten(command, _depth=0):
    """The command on one line, read as the shell reads it: an unquoted line break ends a command
    (`;`), a backslash-newline joins two lines, a comment goes, and a here-document's text becomes
    one quoted word of the command it feeds (a `'` in it is plain text, as for the shell), or more
    commands when that line runs a shell (`bash <<EOF`, `cat <<EOF | sh`). An open quote stays
    open: shlex then refuses the command, as before."""
    if _depth > 8:
        raise ValueError("here-documents nested too deep")
    out, pending, line_start = [], [], 0  # pending: (delimiter, tabs stripped, where its word goes)
    i, n, quote, arith = 0, len(command), None, 0
    while i < n:
        ch = command[i]
        if quote == "'":  # plain text up to the next '
            quote = None if ch == "'" else quote
            out.append(ch)
            i += 1
            continue
        if quote in ('"', "$'"):
            if ch == "\\" and i + 1 < n:
                if command[i + 1] != "\n":
                    out.append(command[i:i + 2])
                i += 2
                continue
            if ch == quote[-1]:
                quote = None
            out.append(ch)
            i += 1
            continue
        if ch == "\\" and i + 1 < n:  # outside quotes: the next character is plain text
            if command[i + 1] != "\n":
                out.append(command[i:i + 2])
            i += 2
            continue
        if command.startswith("$'", i):
            quote = "$'"
            out.append("$'")
            i += 2
            continue
        if ch in "'\"":
            quote = ch
            out.append(ch)
            i += 1
            continue
        start = i == 0 or command[i - 1] in " \t\n;&|()<>"
        if ch == "#" and start:  # a comment, up to the line break
            j = command.find("\n", i)
            i = n if j < 0 else j
            continue
        if command.startswith("$((", i) or (start and command.startswith("((", i)):  # arithmetic: << shifts
            k = 3 if ch == "$" else 2
            out.append(command[i:i + k])
            arith += 2
            i += k
            continue
        if arith and ch in "()":
            arith += 1 if ch == "(" else -1
        if not arith and command.startswith("<<<", i):
            out.append("<<<")
            i += 3
            continue
        if not arith and command.startswith("<<", i):
            got = _heredoc_word(command, _HEREDOC_OP.match(command, i).end())
            if got:
                out.append(command[i:got[1]])
                pending.append((got[0], command.startswith("<<-", i), len(out)))
                i = got[1]
                continue
        if ch == "\n" and pending:  # the here-documents of this line: the lines after it
            i = _heredoc_bodies(command, i + 1, pending, out, line_start, _depth)
            pending = []
            out.append(" ; ")
            line_start = len(out)
            continue
        if ch == "\n":
            out.append(" ; ")
            line_start = len(out)
            i += 1
            continue
        out.append(ch)
        i += 1
    return "".join(out)


def _heredoc_bodies(command, k, pending, out, line_start, depth):
    """Read the here-documents `pending` (delimiter, tabs stripped, where its word goes in `out`)
    from command[k:], one after the other, into `out`; the index after the last delimiter line (the
    end of the command when one never comes, as the shell reads it)."""
    head = "".join(out[line_start:])
    runs = {posixpath.basename(w).lower() for w in re.findall(r"[^\s;&|()<>'\"`]+", head)} & _RUNS_TEXT
    n, words, more = len(command), [], []
    for delimiter, tabs, at in pending:
        body = []
        while k < n:
            j = command.find("\n", k)
            end = n if j < 0 else j
            line = command[k:end].lstrip("\t") if tabs else command[k:end]
            k = end + 1
            if line == delimiter:
                break
            body.append(line)
        text = "\n".join(body)
        if runs:
            more.append(" ; " + _flatten(text, depth + 1))
        else:
            words.append((at, " " + shlex.quote(text)))
    for at, word in reversed(words):  # last first: an insert moves the places after it
        out.insert(at, word)
    out.extend(more)
    return min(k, n)


def _segments(command):
    """The command's simple commands, as word lists. ValueError when it cannot be read."""
    flat = re.sub(r"\$\{(\w+)\}", r"$\1", _flatten(command))  # ${HOME} is $HOME, not a block
    flat = re.sub(r"\$\(|`|[(){}]", " ; ", flat)
    lex = shlex.shlex(flat, posix=True, punctuation_chars=";&|")
    lex.whitespace_split = True
    lex.commenters = ""
    words, out = [], []
    for tok in lex:
        if tok in _SEPARATORS or set(tok) <= set(";&|"):
            if words:
                out.append(words)
            words = []
        else:
            words.append(tok)
    if words:
        out.append(words)
    return out


def _program(words):
    """(program name, its arguments), past wrappers and VAR=value prefixes."""
    i = 0
    while i < len(words):
        w = words[i]
        base = posixpath.basename(w).lower()
        if base in _WRAPPERS or re.match(r"^[A-Za-z_][A-Za-z0-9_]*=", w):
            i += 1
            while base in ("sudo", "doas", "nice", "ionice", "env") and i < len(words) and words[i].startswith("-"):
                i += 1  # its own options
            continue
        return base, words[i + 1:]
    return "", []


def _fatal_target(path):
    p = path.strip().lower()
    if _HOME.match(p):
        rest = (_HOME.match(p).group(2) or "/").rstrip("/*")
        return rest in ("", "/", "/.")
    if not p.startswith("/"):
        return False
    norm = posixpath.normpath(re.sub(r"/+", "/", p))
    norm = norm[:-2] if norm.endswith("/*") else norm
    norm = posixpath.normpath(norm) if norm else "/"
    home = posixpath.normpath(os.path.expanduser("~").lower())
    return norm in _SYSTEM or norm == home or norm.startswith("//")


def _recursive(args):
    for a in args:
        if a == "--":
            break
        if a in ("--recursive", "-R") or (a.startswith("-") and not a.startswith("--") and "r" in a.lower()):
            return True
    return False


def _never(prog, args):
    if prog == "rm" and _recursive(args) and any(_fatal_target(a) for a in args if not a.startswith("-")):
        return True
    if prog in ("chmod", "chown", "chgrp") and _recursive(args) and \
            any(_fatal_target(a) for a in args if not a.startswith("-")):
        return True
    if prog.startswith("mkfs") or prog in ("fdisk", "sfdisk", "parted", "wipefs", "newfs_apfs", "newfs_hfs"):
        return True
    if prog == "diskutil" and args and args[0].lower() in (
            "erasedisk", "erasevolume", "partitiondisk", "zerodisk", "randomdisk", "secureerase", "reformat"):
        return True
    if prog == "dd" and any(a.lower().startswith("of=/dev/") for a in args):
        return True
    if prog in ("shutdown", "reboot", "halt", "poweroff"):
        return True
    if prog in ("kill", "pkill") and "-1" in args:
        return True
    return False


def _sends(prog, args):
    if prog in _SENDS:
        return True
    low = [a.lower() for a in args]
    if prog == "git" and any(a in ("push", "send-email", "request-pull") for a in low):
        return True
    if prog in _PUBLISH and any(a in ("publish", "upload", "push", "login") for a in low):
        return True
    if prog == "open" and any(a.startswith(("http:", "https:", "mailto:")) for a in low):
        return True
    return False


SANDBOX_EXEC = "/usr/bin/sandbox-exec"
REPO = Path(__file__).resolve().parent.parent  # Leo Bot's own code: the osctl it runs
_OSCTL_PREFIX = re.compile(r"^\s*python3?(?:\.\d+)?\s+-m\s+dashboard\.osctl(?=\s|$)")
_OSCTL_RUN = ("import runpy, sys; sys.path.insert(0, {repo}); "
              "runpy.run_module('dashboard.osctl', run_name='__main__', alter_sys=True)")
# Programs that hand work to a process outside the sandbox: it would run unconfined later.
_HANDOFF_PROGRAMS = ("/usr/bin/open", "/usr/bin/osascript", "/bin/launchctl", "/usr/bin/crontab",
                     "/usr/bin/at", "/usr/bin/batch", "/usr/bin/automator", "/usr/bin/shortcuts")


def _sb_str(path):
    return '"' + str(path).replace("\\", "\\\\").replace('"', '\\"') + '"'


CANVAS_DIRS = ("canvases", "lists")
_SB_REGEX_SPECIAL = frozenset(".[]()*+?{}|^$")


def _sb_regex(text):
    """`text` matched literally inside an SBPL #"..." regex: each regex metacharacter escaped. A
    quote, a backslash or a control character, which that literal cannot hold, matches any one
    character instead: the deny only gets wider."""
    return "".join("." if ch in '"\\' or ch < " " else "\\" + ch if ch in _SB_REGEX_SPECIAL else ch
                   for ch in text)


def _data_root(data_root=None):
    """The data folder as the sandbox sees it: its real path (macOS /var is /private/var)."""
    if data_root is None:
        from core import paths
        data_root = paths.DATA
    return os.path.realpath(str(data_root))


def canvas_read_denies(data_root=None, home=None):
    """No read (nor write) of a canvas or list file, in any workspace or HQ (module notes): the
    server's get-canvas/get-list is the one way in. No folder that holds them is renamed either
    (each workspace folder, projects, team, the data folder and each folder above it up to the home
    folder or /): a rename would move the files out from under these rules.
    `data_root`: default core.paths.DATA."""
    data = _data_root(data_root)
    rx = _sb_regex(data)
    holders = [data, os.path.join(data, "projects"), os.path.join(data, "team"),
               *_ancestors(data, Path.home() if home is None else home)]
    return ([f'(deny file-read* file-write* (regex #"^{rx}/projects/[^/]+/(canvases|lists)(/|$)"))']
            + [f"(deny file-read* file-write* (subpath {_sb_str(os.path.join(data, 'team', d))}))"
               for d in CANVAS_DIRS]
            + [f'(deny file-write-unlink (regex #"^{rx}/projects/[^/]+$"))']  # no rename; a new one is fine
            + [f"(deny file-write* (literal {_sb_str(h)}))" for h in holders])


def _python_dirs():
    """Where the Python that runs osctl lives: sys.prefix, sys.base_prefix, the folder of
    sys.executable, and its site-packages folders (site.getsitepackages, plus the user one when
    there is one), as real paths: a site-packages linked from outside the prefix counts too."""
    import site
    dirs = [sys.prefix, sys.base_prefix, os.path.dirname(os.path.realpath(sys.executable))]
    try:
        dirs += list(site.getsitepackages())
    except (AttributeError, OSError):  # some virtualenvs have no getsitepackages
        pass
    try:
        user = site.getusersitepackages()
    except (AttributeError, OSError):
        user = None
    if isinstance(user, str) and user:
        dirs.append(user)
    return sorted({os.path.realpath(d) for d in dirs if isinstance(d, str) and d})


def _ancestors(path, home):
    """The folders above `path`, up to and excluding the home folder and /: a deny on each stops
    a rename of a parent from moving a walled folder out from under its path rule."""
    out = []
    stop = {"/", os.path.realpath(str(home)), os.path.realpath(os.path.expanduser("~"))}
    cur = os.path.dirname(path)
    while cur and cur not in stop and cur != os.path.dirname(cur):
        out.append(cur)
        cur = os.path.dirname(cur)
    return out


# Files the owner's shell, git, Claude Code, ssh or a package tool reads at its next start: a write
# there would run a program later, as the owner, outside every sandbox (a Claude Code hook, an ssh
# ProxyCommand or rc, a package index or script setting). Each file is denied as itself (literal),
# with each link it goes through; each folder whole. Not every such file: README "What stays open".
STARTUP_FILES = (".zshrc", ".zshenv", ".zprofile", ".zlogin", ".bashrc", ".bash_profile", ".bash_login", ".profile",
                 ".gitconfig", ".claude/settings.json", ".claude/settings.local.json", ".ssh/config", ".ssh/rc",
                 ".npmrc", ".pypirc")
STARTUP_DIRS = ("Library/LaunchAgents", ".config/git", ".config/fish")
_WALLS_CACHE = {}


def _unfollowed(path):
    """`path` with its folders made real but its last part kept: the name of a link itself."""
    path = os.path.abspath(str(path))
    return os.path.join(os.path.realpath(os.path.dirname(path)), os.path.basename(path))


def _link_chain(path):
    """`path` and every link hop down to the real file, each as `_unfollowed` names it."""
    out, cur = [], _unfollowed(path)
    for _ in range(40):  # a link loop ends here
        out.append(cur)
        if not os.path.islink(cur):
            break
        try:
            cur = _unfollowed(os.path.join(os.path.dirname(cur), os.readlink(cur)))
        except OSError:
            break
    return out


def code_walls(home=None):
    """What no bot command may write, on every level (module notes): {"write_paths" (Leo Bot's
    code, the Python that runs osctl, the turns' working folder, STARTUP_DIRS: sorted real paths,
    no write under them), "literals" (sys.executable and each link hop to the real binary,
    STARTUP_FILES and where they link: no write on each as itself; the folder that holds them stays
    usable, a Homebrew bin folder for one), "ancestors" (each folder above all of them, denied as
    itself: no rename), "home"}. The folders are built once per process for each (REPO, TURN_CWD,
    home, Python and its real binary); the link chains are read again on every call, so an upgrade
    that moves a link, or a startup file that becomes one, is walled at once."""
    from core import paths
    home = Path.home() if home is None else Path(home)
    key = (str(REPO), str(paths.TURN_CWD), str(home), sys.executable, os.path.realpath(sys.executable),
           _python_dirs)
    writes = _WALLS_CACHE.get(key)
    if writes is None:
        writes = _WALLS_CACHE[key] = sorted({
            os.path.realpath(str(REPO)), *_python_dirs(), os.path.realpath(str(paths.TURN_CWD)),
            os.path.realpath(str(paths.SANDBOX_DIR)),
            *(os.path.realpath(str(home / d)) for d in STARTUP_DIRS)})
    writes = list(writes)
    literals = sorted({*_link_chain(sys.executable), *(p for n in STARTUP_FILES for p in _link_chain(home / n))})
    ancestors = sorted({a for p in writes + literals for a in _ancestors(p, home)})
    return {"write_paths": writes, "literals": literals, "ancestors": ancestors, "home": os.path.realpath(str(home))}


def _fold(path):
    """A path as the disk compares it: macOS disks ignore letter case."""
    return path.lower() if sys.platform == "darwin" else path


def in_code(path, walls=None):
    """`path` is under a code wall "write_paths" (followed to its real path), or names one of its
    "literals" (the name itself or where it leads) (code_walls)."""
    walls = walls or code_walls()
    real = _fold(os.path.realpath(str(path)))
    literals = {_fold(p) for p in walls.get("literals") or ()}
    if real in literals or _fold(_unfollowed(path)) in literals:
        return True
    return any(real == w or real.startswith(w + "/")
               for w in (_fold(p).rstrip("/") for p in walls["write_paths"]))


def holds_code(folder, walls=None):
    """`folder` is, holds or sits inside a code wall: never an edit folder or a writable root."""
    walls = walls or code_walls()
    real = _fold(os.path.realpath(str(folder))).rstrip("/") or "/"
    inner = [_fold(p) for p in [*walls["write_paths"], *(walls.get("literals") or ())]]
    return in_code(folder, walls) or any(p == real or p.startswith(real.rstrip("/") + "/") for p in inner)


def browser_walls(root, required=False, home=None, profile_dir=None):
    """What a run with a browser keeps its shell from (module notes): {"paths" (no read, write
    or socket), "write_paths" (no write), "ancestors" (no write on the folder itself: no rename),
    "home", "required"}. `required`: the browser can send, so a command with no sandbox is
    refused. Every localhost port is denied as well, and writes go only to the edit and temp
    folders (sandbox_profile)."""
    home = Path.home() if home is None else Path(home)
    real = lambda p: os.path.realpath(str(p))  # noqa: E731 - one short helper
    agent, run, team, data = real(home / ".agent-browser"), real(Path(root) / "run"), real(Path(root) / "team"), real(root)
    pdir = real(profile_dir) if profile_dir else None
    code = code_walls(home)
    writes = sorted({team, *code["write_paths"]} | ({pdir} if pdir else set()))
    walled = [team, run, agent, data] + ([pdir] if pdir else [])
    ancestors = sorted({a for p in walled for a in _ancestors(p, home)} | set(code["ancestors"]))
    return {"paths": sorted({agent, run}), "write_paths": writes, "literals": code["literals"],
            "ancestors": ancestors, "home": real(home), "required": bool(required)}


SWITCH_PORT = 9222  # the browser's own remote debugging switch (browser_upstream.SWITCH_PORT)


def _engine_denies(outside, home=None):
    """For a run with no browser: Leo Bot's own engine folder (session sockets, saved logins) is
    closed on every profile, because another bot's open session drives a browser with the owner's
    logins. After outside content the engine's live view ports and the debug switch port as well.
    The owner's own use of the engine, in other namespaces, stays."""
    home = os.path.realpath(str(Path.home() if home is None else home))
    folder = os.path.realpath(os.path.join(home, ".agent-browser", "namespaces", "leobot"))
    lines = [f"(deny file-read* file-write* (subpath {_sb_str(folder)}))",
             f"(deny network-outbound (remote unix-socket (subpath {_sb_str(folder)})))"]
    lines += [f"(deny file-write* (literal {_sb_str(a)}))" for a in _ancestors(folder, home)]
    if outside:
        ports = {SWITCH_PORT}
        for f in Path(folder, "run").glob("*.stream"):
            try:
                ports.add(int(f.read_text().strip()))
            except (OSError, ValueError):
                pass
        lines += [f'(deny network-outbound (remote ip "localhost:{p}"))' for p in sorted(ports) if 0 < p < 65536]
    return lines


def _browser_denies(browser):
    lines = ['(deny network-outbound (remote ip "localhost:*"))']
    for p in browser.get("paths") or ():
        lines.append(f"(deny file-read* file-write* (subpath {_sb_str(p)}))")
        lines.append(f"(deny network-outbound (remote unix-socket (subpath {_sb_str(p)})))")
    return lines + _write_denies(browser)


def _write_denies(walls):
    """No write under each of `walls` "write_paths", and no write on each "ancestors" folder
    itself (no rename): the one deny builder of the code wall and the browser wall."""
    return ([f"(deny file-write* (subpath {_sb_str(p)}))" for p in walls.get("write_paths") or ()]
            + [f"(deny file-write* (literal {_sb_str(p)}))"
               for p in [*(walls.get("literals") or ()), *(walls.get("ancestors") or ())]])


def _own_denies(profile_dir, home=None):
    """The folder the profile file is written to: never writable from inside it, nor any folder
    above it renamed."""
    if not profile_dir:
        return []
    pdir = os.path.realpath(str(profile_dir))
    return [f"(deny file-write* (subpath {_sb_str(pdir)}))"] + [
        f"(deny file-write* (literal {_sb_str(a)}))" for a in _ancestors(pdir, Path.home() if home is None else home)]


def _write_limit(writable):
    """Writes only in the edit folders and the temp folders (never a .git hook or config)."""
    temps = {os.path.realpath(p) for p in (tempfile.gettempdir(), "/tmp", "/private/tmp", "/private/var/folders")
             if p and os.path.isdir(p)}
    dirs = sorted({os.path.realpath(str(d)) for d in writable if d} | temps)
    return ["(deny file-write*)",
            "(allow file-write* " + " ".join(f"(subpath {_sb_str(d)})" for d in dirs)
            + ' (literal "/dev/null") (literal "/dev/tty") (literal "/dev/dtracehelper") (subpath "/dev/fd"))',
            '(deny file-write* (regex #"/\\.git/(hooks|config$)"))']


def sandbox_profile(writable=(), browser=None, outside=True, profile_dir=None, home=None, code=None,
                    data_root=None):
    """The sandbox-exec profile for a bot command (see the module notes). After outside content:
    no internet, writes only in `writable` and the temp folders. `browser` (browser_walls): also
    keep the command from the browser, write-limited from the first command; with `outside`
    False the internet stays (only localhost is denied). Neither: the command runs as the owner
    would, but for the code wall. `code` (code_walls, built when not given) is denied on every
    profile; browser_walls already holds it. `profile_dir`: where the profile file goes, denied
    to writes with every folder above it. The denies come last, so an edit folder that holds a
    walled path never opens it."""
    handoff = ["(deny appleevent-send)",
               "(deny process-exec " + " ".join(f"(literal {_sb_str(p)})" for p in _HANDOFF_PROGRAMS) + ")"]
    home = (browser or {}).get("home") if home is None else home
    lines = ["(version 1)", "(allow default)"]
    if outside:
        lines.append("(deny network-outbound (remote ip))")
        if browser is None:  # with a browser no localhost port either
            lines.append('(allow network-outbound (remote ip "localhost:*"))')
        lines.append('(deny network-outbound (remote unix-socket (path-literal "/private/var/run/mDNSResponder")))')
    lines += handoff
    if browser is not None or outside:
        lines += _write_limit(writable)
    if browser is not None:
        lines += _browser_denies(browser)
    else:
        lines += _write_denies(code_walls(home) if code is None else code) + _engine_denies(outside, home)
    lines += canvas_read_denies(data_root, home)
    return "".join(lines + _own_denies(profile_dir, home))


def can_sandbox():
    """This system can run a command inside sandbox-exec."""
    return bool(os.path.exists(SANDBOX_EXEC) and shutil.which(SANDBOX_EXEC))


def _profile_file(profile, profile_dir):
    """The profile written (again, each time) to a file in `profile_dir`, a folder a sandboxed
    command cannot write: the wrapped command stays short enough for an engine's own reviewer
    to judge. None when it cannot be written."""
    try:
        os.makedirs(profile_dir, mode=0o700, exist_ok=True)
        path = os.path.join(profile_dir, hashlib.sha256(profile.encode()).hexdigest()[:24] + ".sb")
        fd, tmp = tempfile.mkstemp(dir=profile_dir, suffix=".tmp")
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(profile)
        os.replace(tmp, path)
        return path
    except OSError:
        return None


def sandboxed(command, writable=(), shell="/bin/bash", profile_dir=None, browser=None, outside=True, data_root=None):
    """`command` wrapped to run inside the sandbox, or None when this system has none.
    `profile_dir`: write the profile there and pass its path (a short command) instead of
    the whole profile inline. `browser`, `outside`, `data_root`: see sandbox_profile."""
    if not can_sandbox():
        return None
    profile = sandbox_profile(writable, browser=browser, outside=outside, profile_dir=profile_dir, data_root=data_root)
    path = _profile_file(profile, profile_dir) if profile_dir else None
    spec = f"-f {shlex.quote(path)}" if path else f"-p {shlex.quote(profile)}"
    return f"{SANDBOX_EXEC} {spec} {shell} -c {shlex.quote(command)}"


_UNQUOTED_OFF = frozenset(";&|<>`\n\r")
_ERRORS_TOO = re.compile(r"[ \t]+2>&1[ \t]*$")


def _one_plain_command(command):
    """True when `command` holds no second command, pipe, redirect or command substitution. Read
    as the shell reads quotes: inside single quotes every character is plain text, so a memo's
    newlines or a `;` in its text are fine; inside double quotes only a backtick or `$(` would
    run something. Outside quotes a separator, a redirect, a backtick, `$(` or `$'` is refused.
    An unclosed quote is refused too."""
    i, n, quote = 0, len(command), None
    while i < n:
        ch = command[i]
        if quote == "'":
            if ch == "'":
                quote = None
        elif ch == "\\":
            i += 1  # the next character is plain text (a backslash-newline joins two lines)
        elif quote == '"':
            if ch == '"':
                quote = None
            elif ch == "`" or command.startswith("$(", i):
                return False
        elif ch in ("'", '"'):
            quote = ch
        elif ch in _UNQUOTED_OFF or command.startswith("$(", i) or command.startswith("$'", i):
            return False
        i += 1
    return quote is None


def _osctl_only(command):
    """One plain `python3 -m dashboard.osctl ...` call: Leo Bot's own command line, which keeps
    its own rules and writes Leo Bot's data, so it runs outside the sandbox. Quoted text may hold
    newlines and shell punctuation (`_one_plain_command`): a memo written over several lines is
    still that one plain call, and in the write-limited sandbox its save would fail. A last
    `2>&1` (errors to the same output, no file) is that plain call too."""
    if not isinstance(command, str):
        return False
    command = _ERRORS_TOO.sub("", command)
    if not _one_plain_command(command):
        return False
    try:  # one command, proven above: its words as the shell splits them (quoted brackets stay text)
        words = shlex.split(command, comments=False, posix=True)
    except ValueError:
        return False
    return (len(words) >= 3 and re.fullmatch(r"python3?(\.\d+)?", words[0]) is not None
            and words[1:3] == ["-m", "dashboard.osctl"])


def osctl_command(command):
    """A plain `python3 -m dashboard.osctl <args>` as Leo Bot's own osctl only (module notes),
    or None when it is not that plain form. The arguments keep their shell text."""
    m = _OSCTL_PREFIX.match(command)
    if m is None:
        return None
    code = _OSCTL_RUN.format(repo=repr(str(REPO)))
    return f"cd {shlex.quote(str(REPO))} && {shlex.quote(sys.executable)} -I -c {shlex.quote(code)}{command[m.end():]}"


# Approve for me on Claude Code (the review level): Claude Code's own reviewer must judge each
# command, and a hook that rewrites a command skips it (verified live with 2.1.325: "allow" skips
# the reviewer, "ask" is refused with no prompt to answer). So on that level the hook stays silent
# and the sandbox comes from the shell Claude Code runs every command in: CLAUDE_CODE_SHELL and SHELL
# name this wrapper (named zsh, as Claude Code takes only a bash or zsh), in Leo Bot's sandbox folder,
# which no bot command writes (code_walls). Each run it asks the gate for this turn's profile
# (the code wall before outside content; offline and write-limited after; the browser walls while
# browsing), takes it only from that sandbox folder, and runs /bin/zsh inside it. Leo Bot's own
# osctl comes as a one-time ticket the gate issued for that exact command; the wrapper redeems it
# only when the command is exactly `: leobot-osctl-ticket <nonce>`, and runs only the stored
# command, as Full access runs it. No gate, a refusal or a bad answer: nothing runs (exit 126).
# If Claude Code stops running commands in it, the gate sees a command ran with no call from this
# wrapper and refuses every later one (taint.Gates.ran).
REVIEW_SHELL_TICKET = "leobot-osctl-ticket"
_REVIEW_SHELL_CODE = r"""
import json, os, re, sys, urllib.request
args = sys.argv[1:]
def die(why):
    sys.stderr.write("Leo Bot did not run this command: " + why + "\n")
    sys.exit(126)
token, url = os.environ.get("LEOBOT_GATE_TOKEN"), os.environ.get("LEOBOT_GATE_URL") or ""
if not token or not url.startswith("http://127.0.0.1:"):
    die("this shell has no gate.")
# A ticket only when the command Claude Code runs is exactly `: TICKET <nonce>`: its -c script
# ends `eval ': TICKET <nonce>' < /dev/null`, then its `pwd -P` (verified live with 2.1.325). A
# quote inside a command comes in that script as '"'"', so no command of the bot's own ends so.
script = args[-1] if len(args) >= 2 and "-c" in args[:-1] else ""
ticket = re.fullmatch(r"(?s)(?:.* && )?eval ': TICKET ([0-9a-f]{32})' < /dev/null(?: && pwd -P >\| [^\s'\"]+)?",
                      script)
body = {"tool": "Bash-shell", **({"ticket": ticket.group(1)} if ticket else {})}
try:
    req = urllib.request.Request(url, data=json.dumps(body).encode(), method="POST",
                                 headers={"Authorization": "Bearer " + token, "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=10) as resp:
        answer = json.loads(resp.read() or b"{}")
except Exception:
    die("Leo Bot could not check it.")
if not isinstance(answer, dict) or answer.get("allow") is not True:
    die(str((answer or {}).get("reason") or "the gate refused it.") if isinstance(answer, dict) else "bad answer.")
# A command's own $SHELL names the owner's shell, never this wrapper: `$SHELL -c` inside it would
# re-enter here (a nested sandbox-exec and another gate call). CLAUDE_CODE_SHELL goes too.
env = dict(os.environ)
real = env.pop("LEOBOT_REAL_SHELL", "") or ""
env.pop("CLAUDE_CODE_SHELL", None)
if not real.startswith("/") or os.path.realpath(real).startswith(SANDBOX + "/"):
    real = "/bin/zsh"
env["SHELL"] = real
if ticket:
    run = answer.get("command")
    if not isinstance(run, str) or not run:
        die("bad answer.")
    os.execve("/bin/sh", ["/bin/sh", "-c", run], env)
profile = answer.get("profile")
if not isinstance(profile, str) or not profile.startswith("/") or not os.path.isfile(profile):
    die("no sandbox profile.")
profile = os.path.realpath(profile)
if not profile.startswith(SANDBOX + "/"):
    die("no sandbox profile.")  # only a profile the gate wrote, in Leo Bot's sandbox folder
os.execve("/usr/bin/sandbox-exec", ["/usr/bin/sandbox-exec", "-f", profile, "/bin/zsh", *args], env)
""".replace("TICKET", REVIEW_SHELL_TICKET)


def review_shell():
    """The review level's shell wrapper (notes above), written (again when it changed) into
    core.paths.SANDBOX_DIR/shell/zsh, owner-only. Returns its path."""
    from core import paths
    folder = Path(paths.SANDBOX_DIR) / "shell"
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    os.chmod(folder, 0o700)
    os.chmod(folder.parent, 0o700)
    path = folder / "zsh"
    code = f"SANDBOX = {os.path.realpath(str(paths.SANDBOX_DIR))!r}\n" + _REVIEW_SHELL_CODE
    text = f"#!/bin/sh\nexec {shlex.quote(sys.executable)} -I -c {shlex.quote(code)} \"$@\"\n"
    try:
        same = path.read_text(encoding="utf-8") == text and os.access(path, os.X_OK)
    except OSError:
        same = False
    if not same:
        fd, tmp = tempfile.mkstemp(dir=str(folder), suffix=".tmp")
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(text)
        os.chmod(tmp, 0o700)
        os.replace(tmp, path)
    return str(path)


def profile_path(writable=(), browser=None, outside=True, profile_dir=None, data_root=None):
    """The sandbox profile for these walls, written to a file in `profile_dir` (its path), or None
    with no sandbox or no folder for it."""
    if not can_sandbox() or not profile_dir:
        return None
    return _profile_file(sandbox_profile(writable, browser=browser, outside=outside, profile_dir=profile_dir,
                                         data_root=data_root), profile_dir)


def plan(command, outside=False, writable=(), profile_dir=None, browser=None, cwd=None, data_root=None):
    """(allow, reason, run): `run` is the command to run instead (sandboxed from the first
    command for the code wall, write-limited and offline after outside content, kept from the
    browser while the run has one: `browser`, browser_walls), or None to run it as written: no
    sandbox here, or an empty command. `cwd`: where it runs (default the first edit folder), for
    the no-sandbox code and canvas checks. `data_root`: whose canvases are walled (default
    core.paths.DATA)."""
    allow, reason = decide(command, outside)
    if not allow:
        return allow, reason, None
    if not isinstance(command, str) or not command.strip():
        return True, "", None
    if _osctl_only(command):
        own = osctl_command(command)
        if own is not None:
            return True, "", own
    run = sandboxed(command, writable, profile_dir=profile_dir, browser=browser, outside=outside, data_root=data_root)
    if run is None and browser is not None and browser.get("required"):
        return False, NO_SANDBOX, None
    # The engine's own folder for the command (cwd) and the first edit folder: an engine shell
    # can keep a `cd` from an earlier command, so both are checked.
    where = {c for c in (cwd, str(writable[0]) if writable else None) if c} or {None}
    if run is None and any(writes_code(command, c) for c in where):
        return False, CODE_OFF, None
    if run is None and any(reads_canvases(command, c, data_root) for c in where):
        return False, CANVAS_OFF, None
    return True, "", run


# Programs that only write through a redirect: their own words are never a write target. `git`
# counts only for a read-only subcommand, `find` only without an action that writes or runs.
_READ_ONLY = {"cat", "less", "head", "tail", "ls", "grep", "rg", "find", "wc", "stat", "file", "diff", "git",
              "cd", "pushd", "pwd", "echo", "printf"}
_GIT_READ = {"status", "log", "diff", "show", "blame"}
_FIND_WRITES = {"-delete", "-exec", "-execdir", "-ok", "-okdir", "-fprint", "-fprint0", "-fprintf", "-fls"}


def _read_only(prog, args):
    if prog == "git":
        i = 0
        while i < len(args):
            a = args[i]
            if a in ("-C", "-c", "--git-dir", "--work-tree", "--namespace"):
                i += 2
                continue
            if a.startswith("-"):
                i += 1
                continue
            return a in _GIT_READ
        return False
    if prog == "find":
        return not any(a in _FIND_WRITES for a in args)
    return prog in _READ_ONLY


def _words_and_redirects(args):
    """(words, redirect targets) of one simple command's arguments: `> f`, `>>f`, `2> f`, `&> f`
    and `x>f` all name f; `2>&1` names none."""
    words, targets, pending = [], [], False
    for a in args:
        if pending:
            targets.append(a)
            pending = False
            continue
        if ">" not in a:
            words.append(a.lstrip("<"))
            continue
        before, _, after = a.partition(">")
        before = before.rstrip("0123456789&")
        if before:
            words.append(before)
        after = after.lstrip(">|")
        if after.startswith("&"):  # a file descriptor copy
            continue
        if after:
            targets.append(after)
        else:
            pending = True
    return words, targets


def _expand(word, cwd):
    """`word` as an absolute path (~ and $HOME expanded, relative to `cwd`), links not followed,
    or None when it cannot be known: another variable, or a relative word with no folder."""
    home = os.path.expanduser("~")
    if word == "~" or word.startswith("~/"):
        word = home + word[1:]
    elif word == "$HOME" or word.startswith("$HOME/"):
        word = home + word[5:]
    if not word or "$" in word:
        return None
    if not word.startswith("/"):
        if not cwd:
            return None
        word = os.path.join(cwd, word)
    return os.path.normpath(word)


def _resolve(word, cwd):
    """`word` as a real path (`_expand`, links followed), or None when it cannot be known."""
    path = _expand(word, cwd)
    return None if path is None else os.path.realpath(path)


_GLOB = re.compile(r"[*?\[]")
_SHELLS = {"bash", "sh", "zsh", "dash", "ksh", "fish"}
_OUTPUT_OPT = re.compile(r"^(?:--output(?:-file)?|--out|-o)(?:=|$)|^-o(?=.)")


def _glob_walled(word, cwd, walls):
    """A glob word (* ? [) that could name a code wall: it matches a walled path, one of its
    literals or a folder above them, or its fixed part already lies inside a wall."""
    path = _expand(word, cwd)
    if path is None:
        return False
    i = _GLOB.search(path).start()
    head = path[:i].rsplit("/", 1)[0]
    pattern = _fold((os.path.realpath(head) if head else "").rstrip("/") + path[len(head):])
    if head and in_code(head, walls):
        return True
    for target in [*walls["write_paths"], *(walls.get("literals") or ()), *walls["ancestors"]]:
        cur = _fold(target)
        while cur and cur != "/":
            if fnmatch.fnmatchcase(cur, pattern):
                return True
            cur = os.path.dirname(cur)
    return False


def _git_config_outside(args):
    """`git config --global|--system|--file ...` (or `git config` under a -c/-C prefix): a write to a
    git config outside the repo, which the owner's git reads later (STARTUP_FILES)."""
    i = 0
    while i < len(args) and args[i].startswith("-"):
        i += 2 if args[i] in ("-C", "-c") else 1
    if i >= len(args) or args[i] != "config":
        return False
    rest = args[i + 1:]
    reads = {"--get", "--get-all", "--get-regexp", "--list", "-l", "--show-origin", "--show-scope"}
    return (any(a in ("--global", "--system", "--file", "-f") or a.startswith("--file=") for a in rest)
            and not any(a in reads for a in rest))


def _script_of(prog, args):
    """The command string a shell (`bash -c "..."`, `sh -lc`, `eval ...`) runs, or None."""
    if prog == "eval":
        return " ".join(args)
    if prog in _SHELLS:
        for i, a in enumerate(args):
            if a.startswith("-") and not a.startswith("--") and "c" in a[1:]:
                return args[i + 1] if i + 1 < len(args) else ""
    return None


def writes_code(command, cwd=None, _depth=0):
    """The command, as written, names a write under the code wall (code_walls): a word or a
    redirect target of a program that can write lands under a walled path, on one of its literals
    or on a folder above them. A redirect there always counts, so does an output option
    (`-o`, `--output=`) of a read-only program. A shell's `-c` string and `eval` are read again,
    a glob counts when it could match a wall, and a path attached to an option (`-oPATH`) is read
    from its first / or ~. A command that cannot be read counts too. This reads the command only,
    and one command at a time (module notes): it is the check for a system with no sandbox."""
    if _depth > 8:
        return True
    try:
        segments = _segments(command)
    except ValueError:
        return True
    walls = code_walls()
    ancestors = {_fold(p) for p in walls["ancestors"]}

    def walled(word):
        if _GLOB.search(word):
            return _glob_walled(word, cwd, walls)
        path = _expand(word, cwd)
        if path is None:
            return False
        return (_fold(os.path.realpath(path)) in ancestors or _fold(_unfollowed(path)) in ancestors
                or in_code(path, walls))

    def candidates(w):
        out = [w]
        if "=" in w:
            out.append(w.split("=", 1)[1])
        if w.startswith("-"):
            cut = [i for i in (w.find("/"), w.find("~")) if i > 0]
            if cut:
                out.append(w[min(cut):])
            m = re.match(r"^-[A-Za-z]+(?=[.~/])(.+)$", w)  # -o../x, -o./x: the path after the letters
            if m:
                out.append(m.group(1))
        return out

    for seg in segments:
        prog, args = _program(seg)
        script = _script_of(prog, args)
        if script is not None and writes_code(script, cwd, _depth + 1):
            return True
        words, targets = _words_and_redirects(args)
        if any(walled(t) for t in targets):
            return True
        if prog in ("cd", "pushd"):
            dest = next((w for w in words if not w.startswith("-")), "~")
            cwd = _resolve(dest, cwd) or cwd
        if prog == "git" and _git_config_outside(args):
            return True
        if _read_only(prog, args):
            if prog != "git":  # ls -o, grep -o, find -o, rg -o only read
                continue
            for i, w in enumerate(words):
                if _OUTPUT_OPT.match(w):
                    value = re.sub(r"^(?:--output(?:-file)?|--out|-o)=?", "", w)
                    if value and walled(value):
                        return True
                    if not value and i + 1 < len(words) and walled(words[i + 1]):
                        return True
            continue
        for w in words:
            if any(walled(c) for c in candidates(w)):
                return True
    return False


# Programs that name a folder without reading the files in it: they may name the data folder.
_NAMES_ONLY = {"ls", "cd", "pushd", "pwd", "echo", "printf", "mkdir", "stat", "file", "test", "["}
# Programs that read every file under a folder they are given.
_RECURSIVE_READERS = {"rg", "ag", "ack", "find", "tar", "zip", "7z", "rsync", "du", "tree", "git"}
_RECURSIVE_WITH_FLAG = {"grep", "egrep", "fgrep", "zgrep", "cp", "scp", "chmod", "chown"}


def _canvas_place(path, data):
    """Where a real path sits next to the canvas wall (canvas_read_denies): "in" (a canvas or list
    folder or what is under it), "holds" (the data folder, or a folder between it and a canvas
    folder), "above" (a folder above the data folder) or None."""
    p, d = _fold(path).rstrip("/") or "/", _fold(data)
    if p == d:
        return "holds"
    if p == "/" or d.startswith(p + "/"):
        return "above"
    if not p.startswith(d + "/"):
        return None
    parts = p[len(d) + 1:].split("/")
    if parts[0] == "projects":
        return "holds" if len(parts) <= 2 else ("in" if parts[2] in CANVAS_DIRS else None)
    if parts[0] == "team":
        return "holds" if len(parts) == 1 else ("in" if parts[1] in CANVAS_DIRS else None)
    return None


_REL_PIECE = re.compile(r"(?<![\w.~$/-])(?:[\w.-]+/)*(?:canvases|lists)(?:/[^\s'\"`;|&<>()]*)?")
_PATH_PIECE = re.compile(r"(?:~|\$HOME|/)[^\s'\"`;|&<>()]*")


def _braces(word, limit=64):
    """A word's bash brace expansions ({a,b}), at most `limit`."""
    m = re.search(r"\{([^{}]*,[^{}]*)\}", word)
    if not m:
        return [word]
    out = []
    for alt in m.group(1).split(","):
        out += _braces(word[:m.start()] + alt + word[m.end():], limit)
        if len(out) >= limit:
            break
    return out[:limit]


def reads_canvases(command, cwd=None, data_root=None, _depth=0):
    """The command, as written, names a canvas or list path (canvas_read_denies), in any program's
    words or redirects, a glob, a brace expansion, a VAR=value or inline code (`python3 -c '...'`);
    or names the data folder or a folder between it and a canvas folder (ls, cd and the like may);
    or runs a recursive read of a folder above the data folder, the folder it runs in counting
    too; or runs inside a canvas folder. A command that cannot be read counts too. The check for a
    system with no sandbox, and for engines with their own sandbox: it reads the command only, so a
    path the command builds at run time is not seen (module notes)."""
    if _depth > 8:
        return True
    try:
        segments = _segments(command)
    except ValueError:
        return True
    data = _data_root(data_root)

    def places(word, here):
        out = []
        for w in _braces(word):
            path = _expand(w, here)
            if path is None:
                continue
            hits = _glob.glob(path) if _GLOB.search(path) else [path]
            out += [_canvas_place(os.path.realpath(h), data) for h in hits]
        return out

    def candidates(w):
        out = [w]
        if "=" in w:
            out.append(w.split("=", 1)[1])
        if w.startswith("-"):
            cut = [i for i in (w.find("/"), w.find("~")) if i > 0]
            if cut:
                out.append(w[min(cut):])
        return out

    # Brace words are cut apart by _segments, and a path can sit inside inline code or a VAR=value
    # prefix: every path-like piece of the raw words counts too.
    try:
        lex = shlex.shlex(_flatten(command), posix=True, punctuation_chars=";&|<>()")
        lex.whitespace_split, lex.commenters = True, ""
        raw = list(lex)
    except ValueError:
        return True
    pieces = [t for t in raw if "{" in t] + [m.group(0) for t in raw for m in _PATH_PIECE.finditer(t)]
    if any("in" in places(w, cwd) for w in pieces):
        return True
    for seg in segments:
        here = _canvas_place(os.path.realpath(cwd), data) if cwd else None
        if here == "in":
            return True
        # From the data folder or one between it and a canvas folder, a relative path inside inline
        # code or a VAR=value reaches a canvas too (`python3 -c 'open("canvases/cv1.json")'`).
        if here == "holds" and any("in" in places(m.group(0), cwd) for w in seg for m in _REL_PIECE.finditer(w)):
            return True
        prog, args = _program(seg)
        script = _script_of(prog, args)
        if script is not None and reads_canvases(script, cwd, data, _depth + 1):
            return True
        words, targets = _words_and_redirects(args)
        found = [pl for w in [*words, *targets] if w for c in candidates(w) for pl in places(c, cwd)]
        if "in" in found:
            return True
        if "holds" in found and prog not in _NAMES_ONLY:
            return True
        recursive = prog in _RECURSIVE_READERS or (prog in _RECURSIVE_WITH_FLAG and _recursive(args))
        if recursive and "above" in found:
            return True
        if recursive and cwd and _canvas_place(os.path.realpath(cwd), data) in ("in", "holds", "above"):
            return True  # `rg x`, `grep -r x`, `find -name`: the folder it runs in
        if prog in ("cd", "pushd"):
            dest = next((w for w in words if not w.startswith("-")), "~")
            cwd = _resolve(dest, cwd) or cwd
    return False


def decide(command, outside=False):
    """(allow, reason) for one shell command. `outside`: the conversation holds outside
    content or app data."""
    if not isinstance(command, str) or not command.strip():
        return True, ""
    if _FORK.search(command) or _RAW_DISK.search(command.lower()):
        return False, NEVER
    try:
        segments = _segments(command)
    except ValueError:
        return False, UNREADABLE
    progs = [_program(w) for w in segments]
    if any(_never(p, a) for p, a in progs):
        return False, NEVER
    if outside and any(_sends(p, a) for p, a in progs):
        return False, SENDS_OFF
    return True, ""
