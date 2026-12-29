"""Access scope: what the peer can ask about, and which conversations they can follow.

The config holds a list of entries, one per place: a folder, a repo, a single worktree, or our own copy of
a cloud repo. The most specific path wins, so you can open a whole project and close one folder in it.
Anything not covered by an entry is off limits.

    {"path": "/Users/ann/web", "on": true, "listen": true, "history": true}

on       our agent may read it when answering
listen   conversations started here are shared with the peer
history  past conversations and memory from here can be searched
"""

import glob
import json
import os
import re
import subprocess
import time
from functools import lru_cache

from breglib.config import CONFIG_PATH, HOME, UNINSTALLED, load_config, log, read_json, write_json

# The real path: the lock goes by those, and ~/.claude may well be a symlink to a bigger drive
CLAUDE_PROJECTS = os.path.realpath(os.path.expanduser("~/.claude/projects"))
TRANSCRIPT_START = 200_000  # bytes. The first message says where it was started, and can be a long one
REPOS_DIR = os.path.join(HOME, "repos")
WORKTREE_CACHE_SECONDS = 60
REPO_REFRESH_SECONDS = 600

_worktree_cache = {}
_started_in = {}  # {transcript: folder}; never changes, and there can be thousands of them
repo_status = {}  # {copy path: error}, surfaced in the UI


def real(path):
    return os.path.realpath(os.path.expanduser(path))


def is_inside(path, folder):
    return path == folder or path.startswith(folder.rstrip("/") + "/")


def is_readable(path):
    """Whether macOS lets the daemon itself in. Its privacy settings go by which program asks: the agent may get into a
    folder, often one on an external drive, where a background Python can't even list the files."""
    try:
        os.close(os.open(path, os.O_RDONLY))
    except PermissionError:
        return False
    except OSError:  # gone; reported separately
        pass
    return True


def worktrees(folder):
    """Linked worktrees living outside the repo. Main checkout only: opening one worktree must not expose the
    whole repo."""
    at, found = _worktree_cache.get(folder, (0, []))
    if time.time() - at < WORKTREE_CACHE_SECONDS:
        return found
    found = []
    if os.path.isdir(os.path.join(folder, ".git")):
        command = ["git", "-C", folder, "worktree", "list", "--porcelain"]
        try:
            output = subprocess.run(command, capture_output=True, text=True, timeout=10).stdout
        except (OSError, subprocess.TimeoutExpired):
            output = ""
        for block in output.split("\n\n")[1:]:
            path = re.search(r"^worktree (.+)$", block, flags=re.M)
            branch = re.search(r"^branch refs/heads/(.+)$", block, flags=re.M)
            if path and os.path.isdir(path.group(1)):
                found.append({"path": real(path.group(1)), "branch": branch.group(1) if branch else ""})
    _worktree_cache[folder] = (time.time(), found)
    return found


def _roots(config):
    """Every root with its entry: [(path, picked directly?, entry)]."""
    roots = []
    for item in config["access"]:
        path = real(item["path"])
        if item.get("url") and item.get("on") and os.path.isdir(path) and not _matches_origin(path, item["url"]):
            item = dict(item, on=False)  # an older menu could reuse a different repository's checkout
        roots.append((path, True, item))
        if item.get("on"):
            roots += [(tree["path"], False, item) for tree in worktrees(path)]
    return roots


def find_item(config, folder):
    """The entry that governs this folder, or None if it's off limits."""
    return _governing_item(_roots(config), folder)


def _governing_item(roots, folder):
    folder = real(folder)
    covering = [root for root in roots if is_inside(folder, root[0])]
    return max(covering, key=lambda root: (len(root[0]), root[1]))[2] if covering else None


def describe_sessions(config, rows):
    """Use one set of roots per menu refresh. A hook still checks permissions afresh."""
    roots = _roots(config) if rows else []
    for row in rows:
        item = _governing_item(roots, row["cwd"]) if row["cwd"] else None
        row["place"] = item["path"] if item else ""
        # It may be somewhere else by now, and that place has a say too, see hooks._share_permission
        now = _governing_item(roots, row["last"]) if row.get("last") else item
        row["shared"] = all(_shared(config, row["id"], place) for place in (item, now))
    return rows


def is_conversation_shared(config, session, folder):
    return _shared(config, session, find_item(config, folder) if folder else None)


def _shared(config, session, item):
    """Should this conversation be shared? Its own switch beats what its folder says about sharing. But a folder that
    was closed or taken off the list beats both: whoever does that expects everything in it to stop."""
    if session in config["muted"] or not (item and item.get("on")):
        return False
    return session in config["sessions"] or bool(item.get("listen"))


def reach(config):
    """Everything the agent may read for this reply.

    Nested paths are resolved by length: the longer one wins.
    """
    read, deny = [], []
    for path, is_chosen, item in _roots(config):
        if item.get("on"):
            if os.path.isdir(path) and path not in read:
                read.append(path)
        elif is_chosen:
            deny.append(path)
    # What we can't read, redact can't keep out of an answer, so the agent doesn't get to read it either
    secrets = [real(path) for path in config["secret_files"]]
    deny += [path for path in secrets if os.path.isfile(path) and not is_readable(path)]
    read = [path for path in read if path not in deny]
    # Skip roots already covered by another open root, unless a closed one sits in between
    main = [p for p in read if not any(p != q and is_inside(p, q) and not _is_cut(p, q, deny) for q in read)]
    return {"read": main, "deny": sorted(deny, key=len)}


def _is_cut(path, outer, deny):
    return any(is_inside(path, wall) and is_inside(wall, outer) for wall in deny)


def allows(scope, folder):
    """Whether `folder` is readable under this scope."""
    folder = real(folder)
    best_read = max((len(p) for p in scope["read"] if is_inside(folder, p)), default=-1)
    best_deny = max((len(p) for p in scope["deny"] if is_inside(folder, p)), default=-1)
    return best_read > best_deny


class Permission:
    """What the owner allowed when a run started: which switches were on ("daily.on" is the one inside "daily"), and
    what was open. Call it to ask whether all of that still stands. We ask every second while an agent runs, and once
    more before its answer goes out.

    Asking only once at the start isn't enough. The answer already holds what the agent has read, so closing a folder
    halfway has to stop that answer as well. Opening more doesn't.
    """

    def __init__(self, switches, opened):
        self._switches, self._opened = switches, opened
        self._seen, self._allowed = None, True

    def __call__(self):
        # A manual run can outlive removal, which leaves config.json and its timestamp untouched.
        if "connected" in self._switches and os.path.exists(UNINSTALLED):
            return False
        try:
            seen = os.stat(CONFIG_PATH).st_mtime_ns
        except OSError:
            return False
        if seen != self._seen:
            try:
                now = load_config()
            except RuntimeError:
                return False
            stands = all(_is_on(now, name) for name in self._switches) and _still_covers(_opened(now), self._opened)
            if stands and "sharing" in self._opened:
                mode, session, *folders = self._opened["sharing"]
                stands = now["mode"] == mode and all(is_conversation_shared(now, session, place) for place in folders)
            self._seen, self._allowed = seen, stands
        return self._allowed

    @property
    def scope(self):
        # A volume mounted after this snapshot was taken cannot be revoked through it. Wait for the next run.
        return {key: self._opened[key] for key in ("read", "deny")}

    def save(self):
        return {"switches": list(self._switches), "opened": {key: list(paths) for key, paths in self._opened.items()}}

    @classmethod
    def load(cls, saved):
        return cls(saved["switches"], saved["opened"])


def permission(config, *switches, sharing=None):
    opened = _opened(config)
    if sharing:
        opened["sharing"] = sharing
    return Permission(switches, opened)


def permission_to_say(config, *switches, folder=None):
    """For what the owner's own agent says, where no answering agent has read anything: these switches and, if something
    was read from a folder, that folder. What else is open or muted has no part in what was said, so closing or muting
    something else takes nothing back."""
    opened = {"read": [], "deny": [], "history": [], "history_off": [], "unlocked": []}
    if folder:
        opened.update(read=[real(folder)], deny=reach(config)["deny"])
    return Permission(switches, opened)


def _is_on(config, switch):
    for key in switch.split("."):
        config = config[key]
    return bool(config)


def _opened(config):
    # History has its own subfolder exceptions, even when the files themselves stay open.
    history = {}
    for path, chosen, item in _roots(config):
        if chosen or path not in history:
            history[path] = item.get("on") and item.get("history")
    unlocked = [real(path) for path in config["unlocked"]]
    return {
        **reach(config),
        "history": [path for path, on in history.items() if on],
        "history_off": [path for path, on in history.items() if not on],
        "unlocked": unlocked,
        "muted": config["muted"],
    }


def _still_covers(now, before):
    if any(not allows(now, path) for path in before["read"]):
        return False
    if any(allows(before, wall) for wall in now["deny"]):  # closed a place inside an open one
        return False
    old_history = {"read": before["history"], "deny": before.get("history_off", [])}
    if any(allows(before, path) and allows(old_history, path) for path in now["history_off"]):
        return False
    if "muted" in before and set(now["muted"]) - set(before["muted"]):  # permission_to_say() names no conversation
        return False
    return all(set(before[key]) <= set(now[key]) for key in ("history", "unlocked"))


def branch(folder):
    """The Git branch this folder is on, or an empty string."""
    try:
        command = ["git", "-C", folder, "branch", "--show-current"]
        return subprocess.run(command, capture_output=True, text=True, timeout=10).stdout.strip()
    except (OSError, subprocess.TimeoutExpired):
        return ""


def claude_slug(path):
    """Claude Code keeps conversations and memory per folder; the directory name is the path with every symbol
    replaced by a dash.

    That can't be reversed, and it isn't unique either: /a/b-c and /a/b/c share a directory, and so do any two folders
    side by side whose Chinese names have the same length. To tell what's from where, ask started_in.
    """
    return re.sub(r"[^A-Za-z0-9]", "-", path)


def started_in(transcript):
    """The folder this Claude conversation was started in, or None if it doesn't say."""
    if transcript not in _started_in:
        name = os.path.basename(os.path.dirname(transcript))
        try:
            with open(transcript, "rb") as file:
                start = file.read(TRANSCRIPT_START)
            folders = [json.loads(found) for found in re.findall(rb'"cwd":\s*("(?:[^"\\]|\\.)*")', start)]
        except (OSError, ValueError):  # gone since it was listed, or not what we take it for
            return None
        folder = next((folder for folder in folders if claude_slug(folder) == name), None)
        if folder is None:  # it may have gone elsewhere afterwards, but it's filed under where it started
            return None
        _started_in[transcript] = folder
    return _started_in[transcript]


def claude_history(config, scope):
    """Claude's conversation folders for the open places, and what has to stay closed in them: muted conversations,
    those from a place that isn't open, and whatever we can't tell. Returns (folders, closed paths)."""

    def is_open(place):
        item = find_item(config, place)
        return bool(item and item.get("on") and item.get("history") and allows(scope, place))

    slugs = {claude_slug(path): path for path in scope["read"]}
    folders, closed = [], []
    for folder in sorted(glob.glob(glob.escape(CLAUDE_PROJECTS) + "/*/")):
        folder = folder.rstrip("/")
        name = os.path.basename(folder)
        if not any(name == slug or name.startswith(slug + "-") for slug in slugs):
            continue
        entries = os.listdir(folder)
        started = {entry[:-6]: started_in(os.path.join(folder, entry)) for entry in entries if entry.endswith(".jsonl")}
        places = set(filter(None, started.values()))
        if not started and name in slugs:  # nothing but memory
            places = {slugs[name]}
        opened = {place for place in places if is_open(place)}
        if not opened:
            continue
        folders.append(folder)
        fine = {session for session, place in started.items() if place in opened} - set(config["muted"])
        # Paths can share a slug. Even one unidentified conversation leaves its shared memory in doubt.
        if places == opened and None not in started.values():
            fine.add("memory")
        # The rest isn't always a conversation: some versions keep an index with the opening words of every one
        closed += [os.path.join(folder, entry) for entry in entries if entry.split(".")[0] not in fine]
    return folders, closed


# ---------- Cloud repos: keep a local copy ----------


@lru_cache(maxsize=128)
def _origin(filename, inode, modified):
    # Check a copy once per version of its Git config. A permission check can visit the same root many times.
    return subprocess.check_output(
        ["git", "config", "--file", filename, "--get-all", "remote.origin.url"], stderr=subprocess.DEVNULL, timeout=5
    )


def _matches_origin(path, url):
    filename = os.path.join(path, ".git", "config")
    try:
        info = os.stat(filename)
        return _origin(filename, info.st_ino, info.st_mtime_ns) == os.fsencode(url) + b"\n"
    except (OSError, subprocess.SubprocessError):
        return False


def refresh_repos(config):
    """A cloud repo lives on someone else's server, out of reach for a local agent. Clone it once, then refresh
    before a reply, every ten minutes at most."""
    for item in config["access"]:
        if not (item.get("url") and item.get("on")):
            continue
        path = real(item["path"])
        if not is_inside(path, real(REPOS_DIR)):
            continue  # only ever touch copies we made, never the user's own folders
        # A manual summary can reach this path outside the daemon. A slow clone can outlive the switch.
        if not config["connected"] or not load_config()["connected"]:
            return
        try:
            if os.path.isdir(os.path.join(path, ".git")):
                if not _matches_origin(path, item["url"]):
                    raise RuntimeError("Can't verify the source. Remove this entry and add it again")
                stamp = os.path.join(path, ".git", "FETCH_HEAD")
                if os.path.exists(stamp) and time.time() - os.path.getmtime(stamp) < REPO_REFRESH_SECONDS:
                    continue
                _git("-C", path, "fetch", "-q", "--depth", "1", "origin", "HEAD")
                _git("-C", path, "reset", "-q", "--hard", "FETCH_HEAD")
            else:
                os.makedirs(REPOS_DIR, exist_ok=True)
                _git("clone", "-q", "--depth", "1", "--", item["url"], path)
                if not load_config()["connected"]:
                    return
                _git("-C", path, "fetch", "-q", "--depth", "1", "origin", "HEAD")
            repo_status.pop(path, None)
        except RuntimeError as error:
            repo_status[path] = str(error)
            log("Couldn't fetch %s: %s" % (item["url"], error))


def _git(*args):
    env = {**os.environ, "GIT_TERMINAL_PROMPT": "0", "GIT_ALLOW_PROTOCOL": "https:ssh:file"}
    env.setdefault("GIT_SSH_COMMAND", "ssh -o BatchMode=yes -o ConnectTimeout=15")
    try:
        result = subprocess.run(["git", *args], capture_output=True, text=True, timeout=300, env=env)
    except subprocess.TimeoutExpired:
        raise RuntimeError("Timed out")
    if result.returncode != 0:
        raise RuntimeError((result.stderr.strip().split("\n") or [""])[-1][:160] or "git failed")


# ---------- Config migration ----------


def migrate():
    """Up to 1.2 there was a single answer folder and sharing was per conversation. Keep what was readable,
    never widen sharing."""
    raw = read_json(CONFIG_PATH, None)
    if not isinstance(raw, dict) or "access" in raw:
        return
    write_json(CONFIG_PATH + ".bak_before_access", raw)
    folders = [raw.pop("workdir", None)] + raw.pop("add_dirs", [])
    listen = raw.pop("scope", "") == "all"
    raw["access"] = [
        {"path": real(folder), "on": True, "listen": listen, "history": True}
        for folder in folders
        if folder and not is_inside(real(folder), real(CLAUDE_PROJECTS))
    ]
    write_json(CONFIG_PATH, raw)
    log("Moved the old working folder over to the access scope: %s" % [item["path"] for item in raw["access"]])
