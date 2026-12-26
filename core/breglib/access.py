"""Access scope: what the peer can ask about, and which conversations they can follow.

The config holds a list of entries, one per place: a folder, a repo, a single worktree, or a local read-only
copy of a cloud repo. The most specific path wins, so you can open a whole project and close one folder in it.
Anything not covered by an entry is off limits.

    {"path": "/Users/ann/web", "on": true, "listen": true, "history": true}

on       our agent may read it when answering
listen   conversations started here are shared with the peer
history  past conversations and memory from here can be searched
"""

import json
import os
import re
import subprocess
import time

from breglib.config import CONFIG_PATH, HOME, load_config, log, read_json, write_json

CLAUDE_PROJECTS = os.path.expanduser("~/.claude/projects")
REPOS_DIR = os.path.join(HOME, "repos")
WORKTREE_CACHE_SECONDS = 60
REPO_REFRESH_SECONDS = 600

_worktree_cache = {}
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
        roots.append((path, True, item))
        if item.get("on"):
            roots += [(tree["path"], False, item) for tree in worktrees(path)]
    return roots


def find_item(config, folder):
    """The entry that governs this folder, or None if it's off limits."""
    folder = real(folder)
    covering = [root for root in _roots(config) if is_inside(folder, root[0])]
    return max(covering, key=lambda root: (len(root[0]), root[1]))[2] if covering else None


def is_conversation_shared(config, session, folder):
    """Should this conversation be shared? A per-conversation override beats its folder."""
    if session in config["muted"]:
        return False
    if session in config["sessions"]:
        return True
    item = find_item(config, folder) if folder else None
    return bool(item and item.get("on") and item.get("listen"))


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
    """What the owner allowed when a run started: which switches were on, and what was open. Call it to ask whether all of
    that still stands. We ask every second while an agent runs, and once more before its answer goes out.

    Asking only once at the start isn't enough. The answer already holds what the agent has read, so closing a folder
    halfway has to stop that answer as well. Opening more doesn't.
    """

    def __init__(self, switches, opened):
        self._switches, self._opened = switches, opened
        self._seen, self._allowed = None, True

    def __call__(self):
        try:
            seen = os.stat(CONFIG_PATH).st_mtime_ns
        except OSError:
            return False
        if seen != self._seen:
            now = load_config()
            stands = all(now[name] for name in self._switches) and _still_covers(_opened(now), self._opened)
            self._seen, self._allowed = seen, stands
        return self._allowed

    def save(self):
        return {"switches": list(self._switches), "opened": {key: list(paths) for key, paths in self._opened.items()}}

    @classmethod
    def load(cls, saved):
        return cls(saved["switches"], saved["opened"])


def permission(config, *switches):
    return Permission(switches, _opened(config))


def _opened(config):
    history = [real(item["path"]) for item in config["access"] if item.get("on") and item.get("history")]
    unlocked = [real(path) for path in config["unlocked"]]
    return {**reach(config), "history": history, "unlocked": unlocked, "muted": config["muted"]}


def _still_covers(now, before):
    if any(not allows(now, path) for path in before["read"]):
        return False
    if any(allows(before, wall) for wall in now["deny"]):  # closed a place inside an open one
        return False
    if set(now["muted"]) - set(before["muted"]):
        return False
    return all(set(before[key]) <= set(now[key]) for key in ("history", "unlocked"))


def claude_slug(path):
    """Claude Code keeps conversations and memory per folder; the directory name is the path with every symbol
    replaced by a dash."""
    return re.sub(r"[^A-Za-z0-9]", "-", path)


def claude_history(config, scope):
    """Claude's conversation folders for the open places, plus the individually muted conversations in them."""
    try:
        names = os.listdir(CLAUDE_PROJECTS)
    except OSError:
        return [], []
    slugs = {claude_slug(path): path for path in scope["read"]}
    folders = []
    for name in names:
        folder = slugs.get(name)
        if folder is None and any(name.startswith(slug + "-") for slug in slugs):
            folder = _recorded_folder(os.path.join(CLAUDE_PROJECTS, name))
        item = find_item(config, folder) if folder else None
        if item and item.get("on") and item.get("history") and allows(scope, folder):
            folders.append(os.path.join(CLAUDE_PROJECTS, name))
    hidden = [
        os.path.join(folder, session + suffix)
        for folder in folders
        for session in config["muted"]
        for suffix in (".jsonl", "")
    ]
    return sorted(folders), [path for path in hidden if os.path.exists(path)]


def _recorded_folder(directory):
    """The slug can't be reversed (a dash could be any symbol), so read the path from the start of a transcript."""
    for name in sorted(os.listdir(directory)):
        if name.endswith(".jsonl"):
            with open(os.path.join(directory, name), "rb") as file:
                found = re.search(rb'"cwd":\s*("(?:[^"\\]|\\.)*")', file.read(200_000))
            if found:
                folder = json.loads(found.group(1))
                if claude_slug(folder) == os.path.basename(directory):
                    return folder
    return None


# ---------- Cloud repos: keep a local read-only copy ----------


def refresh_repos(config):
    """A cloud repo lives on someone else's server, out of reach for a local agent. Clone it once, then refresh
    now and then."""
    for item in config["access"]:
        if not (item.get("url") and item.get("on")):
            continue
        path = real(item["path"])
        if not is_inside(path, real(REPOS_DIR)):
            continue  # only ever touch copies we made, never the user's own folders
        stamp = os.path.join(path, ".git", "FETCH_HEAD")
        if os.path.exists(stamp) and time.time() - os.path.getmtime(stamp) < REPO_REFRESH_SECONDS:
            continue
        try:
            if os.path.isdir(os.path.join(path, ".git")):
                _git("-C", path, "fetch", "-q", "--depth", "1", "origin", "HEAD")
                _git("-C", path, "reset", "-q", "--hard", "FETCH_HEAD")
            else:
                os.makedirs(REPOS_DIR, exist_ok=True)
                _git("clone", "-q", "--depth", "1", "--", item["url"], path)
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
    if raw is None or "access" in raw:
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
