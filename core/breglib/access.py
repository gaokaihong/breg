"""开放范围：对方那一侧问得到哪些地方、听得到哪些对话。

设置里是一串开放项，每项是一个位置：文件夹、仓库、单独一个 worktree，或者云端仓库在本机的只读副本。
越具体的越优先，所以可以打开整个项目，再单独关掉里面的一层。不在任何一项里的，一律不开放。

    {"path": "/Users/ann/web", "on": true, "listen": true, "history": true}

on       我的代理替我回答时读不读得到
listen   在这里开的对话，对方旁听不旁听
history  这里的过往对话和记忆，回答时能不能查
"""

import json
import os
import re
import subprocess
import time

from breglib.config import CONFIG_PATH, HOME, log, read_json, write_json

CLAUDE_PROJECTS = os.path.expanduser("~/.claude/projects")
REPOS_DIR = os.path.join(HOME, "repos")
WORKTREE_CACHE_SECONDS = 60
REPO_REFRESH_SECONDS = 600

_worktree_cache = {}
repo_status = {}  # {副本路径: 出了什么问题}，给界面看


def real(path):
    return os.path.realpath(os.path.expanduser(path))


def is_inside(path, folder):
    return path == folder or path.startswith(folder.rstrip("/") + "/")


def worktrees(folder):
    """这个仓库另外放在别处的 worktree。只认主仓库：单独开放一个 worktree 时，不连带开放整个仓库。"""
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
    """所有位置，连同各自的开放项：[(路径, 是不是直接选的, 开放项)]。"""
    roots = []
    for item in config["access"]:
        path = real(item["path"])
        roots.append((path, True, item))
        if item.get("on"):
            roots += [(tree["path"], False, item) for tree in worktrees(path)]
    return roots


def find_item(config, folder):
    """这个文件夹归哪一项管。没有就是不开放。"""
    folder = real(folder)
    covering = [root for root in _roots(config) if is_inside(folder, root[0])]
    return max(covering, key=lambda root: (len(root[0]), root[1]))[2] if covering else None


def is_conversation_shared(config, session, folder):
    """这个对话送不送去旁听。单独点过的以点的为准，其余跟着所在的文件夹。"""
    if session in config["muted"]:
        return False
    if session in config["sessions"]:
        return True
    item = find_item(config, folder) if folder else None
    return bool(item and item.get("on") and item.get("listen"))


def reach(config):
    """这一次回答能读到的全部位置。

    read 和 deny 都按路径从短到长排，后面的盖过前面的；history 是过往对话所在的目录。
    """
    read, deny = [], []
    for path, is_chosen, item in _roots(config):
        if item.get("on"):
            if os.path.isdir(path) and path not in read:
                read.append(path)
        elif is_chosen:
            deny.append(path)
    read = [path for path in read if path not in deny]
    # 已经包在别的开放位置里、中间又没隔着关掉的一层，就不用再列
    main = [p for p in read if not any(p != q and is_inside(p, q) and not _is_cut(p, q, deny) for q in read)]
    return {"read": main, "deny": sorted(deny, key=len)}


def _is_cut(path, outer, deny):
    return any(is_inside(path, wall) and is_inside(wall, outer) for wall in deny)


def allows(scope, folder):
    """按 reach 的结果，这个文件夹读不读得到。"""
    folder = real(folder)
    best_read = max((len(p) for p in scope["read"] if is_inside(folder, p)), default=-1)
    best_deny = max((len(p) for p in scope["deny"] if is_inside(folder, p)), default=-1)
    return best_read > best_deny


def claude_slug(path):
    """Claude Code 按文件夹分开存对话和记忆，目录名是把路径里的符号都换成横线。"""
    return re.sub(r"[^A-Za-z0-9]", "-", path)


def claude_history(config, scope):
    """开放位置对应的 Claude 对话目录，以及其中单独关掉的对话。"""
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
    """目录名还原不出路径（横线可能是任何符号），从对话记录的开头读。"""
    for name in sorted(os.listdir(directory)):
        if name.endswith(".jsonl"):
            with open(os.path.join(directory, name), "rb") as file:
                found = re.search(rb'"cwd":\s*("(?:[^"\\]|\\.)*")', file.read(200_000))
            if found:
                folder = json.loads(found.group(1))
                if claude_slug(folder) == os.path.basename(directory):
                    return folder
    return None


# ---------- 云端仓库：在本机留一份只读的副本 ----------


def refresh_repos(config):
    """云端仓库的内容在别人的服务器上，本机代理读不到，所以先取一份下来，过一阵更新一次。"""
    for item in config["access"]:
        if not (item.get("url") and item.get("on")):
            continue
        path = real(item["path"])
        if not is_inside(path, real(REPOS_DIR)):
            continue  # 只动自己建的副本，不碰用户的文件夹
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
            log("云端仓库没取到 %s：%s" % (item["url"], error))


def _git(*args):
    env = {**os.environ, "GIT_TERMINAL_PROMPT": "0", "GIT_ALLOW_PROTOCOL": "https:ssh:file"}
    env.setdefault("GIT_SSH_COMMAND", "ssh -o BatchMode=yes -o ConnectTimeout=15")
    try:
        result = subprocess.run(["git", *args], capture_output=True, text=True, timeout=300, env=env)
    except subprocess.TimeoutExpired:
        raise RuntimeError("取仓库超时")
    if result.returncode != 0:
        raise RuntimeError((result.stderr.strip().split("\n") or [""])[-1][:160] or "取仓库失败")


# ---------- 旧设置 ----------


def migrate():
    """1.2 以前只有一个答题目录，旁听按对话点选。换成开放项：能查的照旧，旁听不自动放宽。"""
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
    log("旧的答题目录已换成开放范围：%s" % [item["path"] for item in raw["access"]])
