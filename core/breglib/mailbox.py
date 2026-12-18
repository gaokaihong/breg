"""信箱：一个共用的 Git 仓库，既是通道，也是带时间的记录。

    q/<收件人>/  点名问的问题        a/<答的人>/  回答，文件名和问题相同
    r/<收件人>/  旁听送来的一轮内容   c/<评的人>/  评论，文件名和送件相同

只有 q 和 r 会叫醒代理，a 和 c 不触发任何东西，所以两个代理聊不起来。
"""

import glob
import json
import os
import re
import subprocess
import time
from collections import namedtuple

from breglib.config import FileLock, load_config, read_json, run_path
from breglib.record import now, split_record, with_record

GIT_ENV = {
    "GIT_TERMINAL_PROMPT": "0",  # 后台没人能输密码，连不上就直接报错
    "GIT_SSH_COMMAND": "ssh -o BatchMode=yes -o ConnectTimeout=10",
}
PUSH_ATTEMPTS = 4
MAX_SHOWN_CHARS = 6000
NOTHING_TO_ADD = "没有补充"

Channel = namedtuple("Channel", "inbox outbox kind")
CHANNELS = (Channel("q", "a", "answer"), Channel("r", "c", "reflect"))


# ---------- Git ----------


def git(*args, check=True, cwd=None, timeout=60):
    command = ["git", "-C", cwd or load_config()["box"], *args]
    try:
        result = subprocess.run(command, capture_output=True, text=True, timeout=timeout, env={**os.environ, **GIT_ENV})
    except subprocess.TimeoutExpired:
        raise RuntimeError("连接超时")
    if check and result.returncode != 0:
        lines = (result.stderr or result.stdout).strip().split("\n")
        raise RuntimeError(lines[-1][:160] or "git %s 失败" % args[0])
    return result


def _pull_unlocked():
    git("pull", "--rebase", "--quiet", "origin", "main")


def pull():
    with FileLock("box"):
        _pull_unlocked()


def publish(files, message):
    """写入、提交、推送。files 是 {相对路径: 内容}。对方刚好也在推时，合并后重试。"""
    box = load_config()["box"]
    with FileLock("box"):
        _pull_unlocked()
        for relative_path, text in files.items():
            path = os.path.join(box, relative_path)
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "w", encoding="utf-8") as file:
                file.write(text.rstrip("\n") + "\n")
        git("add", "--", *files)
        if git("diff", "--cached", "--quiet", check=False).returncode == 0:
            return
        git("commit", "-q", "-m", message)
        for _ in range(PUSH_ATTEMPTS):
            if git("push", "-q", "origin", "HEAD:main", check=False).returncode == 0:
                return
            _pull_unlocked()
        raise RuntimeError("推送没成")


def remote_refs(peer):
    """只问版本号，不取内容，几秒问一次也不费事。返回 {引用名: 版本号}。"""
    output = git("ls-remote", "origin", "refs/heads/main", "refs/presence/" + peer).stdout
    rows = (line.split("\t") for line in output.splitlines() if "\t" in line)
    return {ref: sha for sha, ref in rows}


# ---------- 在线状态 ----------


def push_presence(config):
    """告诉对方我这边开没开。放在单独的引用里，不进往来记录。"""
    status = {"at": int(time.time()), "on": config["connected"], "accept": config["accept"]}
    with FileLock("box"):
        tree = subprocess.run(
            ["git", "-C", config["box"], "mktree"], input="", capture_output=True, text=True
        ).stdout.strip()
        commit = git("commit-tree", tree, "-m", json.dumps(status)).stdout.strip()
        git("push", "-q", "-f", "origin", "%s:refs/presence/%s" % (commit, config["side"]))


def read_presence(peer):
    ref = "refs/presence/" + peer
    with FileLock("box"):
        git("fetch", "-q", "origin", "+%s:%s" % (ref, ref))
    try:
        return json.loads(git("log", "-1", "--format=%B", ref).stdout)
    except ValueError:
        return None


# ---------- 文件名：20261218-153000_几个字的题目.md ----------


def new_name(title):
    slug = re.sub(r"[\s/\\:*?\"<>|#`']+", "", title)[:20] or "无题"
    return "%s_%s.md" % (time.strftime("%Y%m%d-%H%M%S"), slug)


def title_of(name):
    return re.sub(r"^\d{8}-\d{6}_?", "", name[:-3]).strip("_") or "…"


def sent_at(name):
    try:
        return int(time.mktime(time.strptime(name[:15], "%Y%m%d-%H%M%S")))
    except ValueError:
        return 0


# ---------- 收发 ----------


def send(inbox, title, body, kind, about=None):
    """往对方的收件夹放一个文件，返回文件名。about 是这条话的来历，比如在哪个对话里说的。"""
    config = load_config()
    if not config["connected"]:
        raise RuntimeError("现在是断开的，先打开连接")
    name = new_name(title)
    path = "%s/%s/%s" % (inbox, config["peer"], name)
    label = "问" if inbox == "q" else "旁听"
    fields = {"kind": kind, "from": config["me_name"], "to": config["peer_name"], "sent_at": now(), **(about or {})}
    publish({path: with_record(fields, body, config)}, "%s：%s" % (label, title_of(name)))
    return name


def wait_for_reply(outbox, name, seconds):
    """等对方的回复出现。等不到返回 None，回复以后到了仍会出现在挂件里。"""
    config = load_config()
    path = os.path.join(config["box"], outbox, config["peer"], name)
    deadline = time.time() + seconds
    while time.time() < deadline:
        if os.path.exists(path):
            return read_text(path)
        time.sleep(3)
        try:
            pull()
        except RuntimeError:
            pass  # 断一下网不要紧，接着等
    return None


def unanswered(config):
    """对方发来、我还没回的。返回 [(文件名, 路径, 通道)]，旧的在前。"""
    found = []
    for channel in CHANNELS:
        for path in glob.glob(os.path.join(config["box"], channel.inbox, config["side"], "*.md")):
            name = os.path.basename(path)
            if not os.path.exists(os.path.join(config["box"], channel.outbox, config["side"], name)):
                found.append((name, path, channel))
    return sorted(found)


def read_text(path, limit=None):
    """读正文，去掉注释。文件不在返回 None。"""
    try:
        with open(path, encoding="utf-8", errors="ignore") as file:
            return re.sub(r"<!--.*?-->", "", file.read(), flags=re.S).strip()[:limit]
    except OSError:
        return None


def is_quiet(reply):
    """旁听时没有可说的。这种不提醒，也不交给代理。"""
    return bool(reply) and reply.replace(" ", "").startswith(NOTHING_TO_ADD)


# ---------- 给界面看的往来 ----------


def conversations(config, limit=30, scan=200):
    """把一问一答配成对，新的在前。返回 (列表, 没看过的条数)。"""
    seen = set(read_json(run_path("seen.json"), []))
    entries = []
    for owner, direction in ((config["peer"], "out"), (config["side"], "in")):
        for channel in CHANNELS:
            for path in glob.glob(os.path.join(config["box"], channel.inbox, owner, "*.md")):
                name = os.path.basename(path)
                entries.append((sent_at(name), name, direction, owner, channel, path))
    entries.sort(key=lambda entry: entry[:2], reverse=True)

    items, unread = [], 0
    for at, name, direction, owner, channel, path in entries[:scan]:
        key = "%s/%s/%s" % (channel.outbox, owner, name)
        ask_record, ask = split_record(read_text(path, MAX_SHOWN_CHARS))
        reply_text = read_text(os.path.join(config["box"], key), MAX_SHOWN_CHARS)
        reply_record, reply = split_record(reply_text) if reply_text else ({}, None)
        quiet = is_quiet(reply)
        is_new = direction == "out" and bool(reply) and not quiet and key not in seen
        unread += is_new
        if len(items) < limit:
            items.append(
                {
                    "id": key,
                    "dir": direction,
                    "kind": channel.kind,
                    "title": title_of(name),
                    "at": at,
                    "ask": ask,
                    "reply": reply,
                    "ask_record": ask_record,
                    "reply_record": reply_record,
                    "quiet": quiet,
                    "new": is_new,
                }
            )
    return items, unread
