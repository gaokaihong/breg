"""给界面列出可以开放的位置：代理最近在哪些文件夹里干过活。只列名字和时间，不读内容。"""

import os
import re
import subprocess

from breglib.access import CLAUDE_PROJECTS, claude_slug, find_item, is_inside, real, repo_status, worktrees
from breglib.codex_threads import AppServer, recent_threads
from breglib.config import HOME, log, read_json

MAX_PLACES = 12
# 临时目录、代理自己的草稿区、Codex 给“不属于任何项目的聊天”自动建的文件夹，都不值得列
SKIP = re.compile(
    r"^(/private)?/(tmp|var)/|/scratch-workspaces/|/Library/|"
    r"/\.(claude|codex|breg)(/|$)|/Documents/Codex/\d{4}-"
)


def recent_places(config, binary):
    """[{"path", "at", "repo"}]，新的在前。同一个仓库里的子文件夹和 worktree 归到仓库。"""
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
    rows = [row for row in rows if find_item(config, row["path"]) is None]  # 已经在管的不再列
    return sorted(rows, key=lambda row: -row["at"])[:MAX_PLACES]


def describe_items(config):
    """每个开放项现在的样子：在不在、有几个 worktree、云端仓库取到没有。"""
    described = {}
    for item in config["access"]:
        path = real(item["path"])
        described[item["path"]] = {
            "exists": os.path.isdir(path),
            "repo": os.path.exists(os.path.join(path, ".git")),
            "broad": path in (real("~"), "/", "/Users", "/Volumes") or is_inside(real("~"), path),
            "worktrees": worktrees(path),
            "problem": repo_status.get(path, ""),
        }
    return described


def _repository(folder):
    """所在仓库的主目录。worktree 也归到它的主仓库。"""
    command = ["git", "-C", folder, "rev-parse", "--path-format=absolute", "--git-common-dir"]
    try:
        result = subprocess.run(command, capture_output=True, text=True, timeout=5)
    except (OSError, subprocess.TimeoutExpired):
        return None
    common = result.stdout.strip()
    return real(os.path.dirname(common)) if result.returncode == 0 and common.endswith("/.git") else None


def _claude_folders():
    folders = {}
    for folder in read_json(os.path.expanduser("~/.claude.json"), {}).get("projects", {}):
        try:
            folders[folder] = os.path.getmtime(os.path.join(CLAUDE_PROJECTS, claude_slug(folder)))
        except OSError:
            continue  # 没留下对话的，多半是很久以前的
    return folders


def _codex_folders(binary):
    folders = {}
    try:
        with AppServer(binary, 20) as server:
            for thread in recent_threads(server):
                folders[thread["cwd"]] = max(thread["updatedAt"], folders.get(thread["cwd"], 0))
    except (OSError, RuntimeError, ValueError) as error:
        log("没列出 Codex 的项目：%s" % error)
    return folders
