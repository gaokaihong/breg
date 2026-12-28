"""Lists places the user might open up: folders their agent worked in recently. Names and times only, never
content."""

import glob
import os
import re
import subprocess

from breglib.access import CLAUDE_PROJECTS, find_item, is_inside, is_readable, real, repo_status, started_in, worktrees
from breglib.codex_threads import AppServer, recent_threads
from breglib.config import HOME, log
from breglib.keyfiles import key_files

MAX_PLACES = 12
# Not worth listing: temp dirs, agent scratch space, and the folders Codex creates for chats without a project
SKIP = re.compile(
    r"^(/private)?/(tmp|var)/|/scratch-workspaces/|/Library/|"
    r"/\.(claude|codex|breg)(/|$)|/Documents/Codex/\d{4}-"
)


def recent_places(config, binary):
    """[{"path", "at", "repo"}], newest first. Subfolders and worktrees roll up to their repo."""
    used = _claude_folders() if config["harness"] == "claude" else _codex_folders(binary)
    latest = {}
    for folder, at in used.items():
        if SKIP.search(folder) or not os.path.isdir(folder):
            continue
        root = _repository(folder)
        place = root or real(folder)
        if place in (real("~"), "/") or is_inside(place, real(HOME)):
            continue
        latest[place] = (max(at, latest.get(place, (0,))[0]), bool(root))
    rows = [{"path": path, "at": int(at), "repo": repo} for path, (at, repo) in latest.items()]
    rows = [row for row in rows if find_item(config, row["path"]) is None]  # already managed
    return sorted(rows, key=lambda row: -row["at"])[:MAX_PLACES]


def describe_items(config):
    """Live status of each entry: does it exist, its worktrees, the key files in it, and any clone error."""
    described = {}
    home = real("~")
    for item in config["access"]:
        path = real(item["path"])
        keys = key_files(item["path"])
        described[item["path"]] = {
            "exists": os.path.isdir(path),
            "repo": os.path.exists(os.path.join(path, ".git")),
            "broad": path in ("/", "/Users", "/Volumes") or is_inside(home, path),
            "worktrees": worktrees(path),
            "keys": keys,
            "unlisted": bool(item.get("on")) and keys is None and not is_readable(path),
            "problem": repo_status.get(path, ""),
        }
    return described


def _repository(folder):
    """Main checkout of the repo this folder belongs to. Worktrees resolve to it too."""
    command = ["git", "-C", folder, "rev-parse", "--path-format=absolute", "--git-common-dir"]
    try:
        result = subprocess.run(command, capture_output=True, text=True, timeout=5)
    except (OSError, subprocess.TimeoutExpired):
        return None
    common = result.stdout.strip()
    return real(os.path.dirname(common)) if result.returncode == 0 and common.endswith("/.git") else None


def _claude_folders():
    """Asks the conversations themselves. The list of projects in ~/.claude.json isn't always there."""
    folders = {}
    for transcript in glob.glob(glob.escape(CLAUDE_PROJECTS) + "/*/*.jsonl"):
        folder = started_in(transcript)
        if folder:
            folders[folder] = max(os.path.getmtime(transcript), folders.get(folder, 0))
    return folders


def _codex_folders(binary):
    folders = {}
    try:
        with AppServer(binary, 20) as server:
            for thread in recent_threads(server):
                folders[thread["cwd"]] = max(thread["updatedAt"], folders.get(thread["cwd"], 0))
    except (OSError, RuntimeError, ValueError) as error:
        log("Couldn't list Codex's projects: %s" % error)
    return folders
