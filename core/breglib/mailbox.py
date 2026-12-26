"""The mailbox: a shared Git repo that doubles as transport and a timestamped log.

    q/<recipient>/  direct questions          a/<author>/  answers, same filename as the question
    r/<recipient>/  shared turns              c/<author>/  comments, same filename as the turn

Only q and r wake an agent. a and c trigger nothing, so the two agents can't get into a loop.

The folder on this machine is a copy of the server's, nothing more. A power cut can leave Git in a state it refuses to
work with, and until 1.6.1 that meant no mail at all until someone cleaned up by hand. So anything we write goes to the
outbox first (see outbox.py), and a copy that's in a bad state is simply taken from the server again.
"""

import glob
import json
import os
import re
import shutil
import subprocess
import time
from collections import namedtuple
from datetime import datetime

from breglib import outbox
from breglib.config import FileLock, load_config, log, read_json, recall_window, run_path
from breglib.record import now, split_record, with_record
from breglib.redact import redact

GIT_ENV = {
    "GIT_TERMINAL_PROMPT": "0",  # nobody is there to type a password, so fail fast
    "GIT_SSH_COMMAND": "ssh -o BatchMode=yes -o ConnectTimeout=10 -o ServerAliveInterval=5 -o ServerAliveCountMax=3",
}
# git likes to tidy up in a detached process. That would look like something our agent left behind, see process.py
IN_FRONT = ("-c", "gc.autoDetach=false", "-c", "maintenance.autoDetach=false")
IN_FRONT += ("-c", "http.lowSpeedLimit=100", "-c", "http.lowSpeedTime=15")  # give up on a server that stops talking
PUSH_ATTEMPTS = 4
MAX_SHOWN_CHARS = 6000
MAX_ASK_CHARS = 8000  # how much of a question the answering agent reads; past that, the middle is left out
NOTHING_TO_ADD = "没有补充"
# git's last line is often half a sentence ("and the repository exists."), so say what it means
NO_CONNECTION = (
    ("Could not resolve hostname", "找不到信箱所在的机器：网络不通，或者地址不对"),
    ("timed out", "连不上信箱所在的机器：网络不通，或者那台机器没开"),
    ("Connection refused", "连不上信箱所在的机器：那台机器没开，或者没开远程登录"),
    ("No route to host", "连不上信箱所在的机器：网络不通"),
    ("Permission denied", "信箱那边没让这台电脑进：钥匙不对，或者还没登记"),
    ("Host key verification failed", "信箱所在的机器认不出来：第一次连要先确认它的指纹"),
    ("does not appear to be a git repository", "信箱那边找不到这个仓库：地址不对，或者仓库被挪走了"),
    ("Could not read from remote repository", "连不上信箱：网络不通、那台机器没开，或者没让这台电脑进"),
)

Channel = namedtuple("Channel", "inbox outbox kind")
CHANNELS = (Channel("q", "a", "answer"), Channel("r", "c", "reflect"))


# ---------- Git ----------


def git(*args, check=True, cwd=None, timeout=60):
    command = ["git", *IN_FRONT, "-C", cwd or load_config()["box"], *args]
    try:
        result = subprocess.run(command, capture_output=True, text=True, timeout=timeout, env={**os.environ, **GIT_ENV})
    except subprocess.TimeoutExpired:
        raise RuntimeError("连接超时")
    if check and result.returncode != 0:
        raise RuntimeError(_git_failure(result.stderr or result.stdout) or "git %s 失败" % args[0])
    return result


def _git_failure(output):
    if "remote repository" in output or "ssh:" in output:  # only then is it about reaching the mailbox
        for sign, meaning in NO_CONNECTION:
            if sign in output:
                return meaning
    return output.strip().split("\n")[-1][:160]


def pull():
    with FileLock("box"):
        _sync()


def _sync():
    """Make our copy match the server's, whatever state it's in. Call with the lock held."""
    try:
        _take_servers_version()
    except RuntimeError:
        if _is_sound():
            raise  # the network, or the server said no
        _start_over()
        _take_servers_version()


def _take_servers_version():
    box = load_config()["box"]
    for name in ("index.lock", "HEAD.lock", "rebase-merge", "rebase-apply"):  # we hold the lock, so these are leftovers
        path = os.path.join(box, ".git", name)
        shutil.rmtree(path, ignore_errors=True) if os.path.isdir(path) else _remove(path)
    git("fetch", "-q", "origin", "+refs/heads/main:refs/remotes/origin/main")
    behind = git("rev-parse", "HEAD").stdout != git("rev-parse", "origin/main").stdout
    if behind or git("status", "--porcelain", "--untracked-files=no").stdout:
        git("reset", "-q", "--hard", "origin/main")
    # Half-written files would count as answers. What's still waiting to go out stays visible
    waiting = {path: text for item in outbox.items().values() for path, text in item["files"].items()}
    for path in git("ls-files", "--others", "-z").stdout.split("\0"):
        if path and path not in waiting:
            _remove(os.path.join(box, path))
    for path, text in waiting.items():
        if not os.path.exists(os.path.join(box, path)):
            _write(os.path.join(box, path), text)


def _is_sound():
    return all(git(*check, check=False).returncode == 0 for check in (["status"], ["fsck", "--connectivity-only"]))


def _start_over():
    """Clone next to the broken copy first, so that failing here leaves us no worse off."""
    box = load_config()["box"]
    fresh, broken = box + ".new", "%s.broken-%d" % (box, time.time())
    settings = {key: git("config", key).stdout.strip() for key in ("remote.origin.url", "user.name", "user.email")}
    shutil.rmtree(fresh, ignore_errors=True)
    git("clone", "-q", settings.pop("remote.origin.url"), fresh, cwd=os.path.dirname(box))
    for key, value in settings.items():
        git("config", key, value, cwd=fresh)
    os.rename(box, broken)
    os.rename(fresh, box)
    log("本机这份信箱坏了，已经重新取了一份，坏的那份留在 %s" % broken)


def _write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as file:
        file.write(text.rstrip("\n") + "\n")


def _remove(path):
    try:
        os.remove(path)
    except OSError:
        pass


SENT, WAITING, REFUSED = "sent", "waiting", "refused"
Outcome = namedtuple("Outcome", "state why")  # why: what kept it from going out, in words for the owner


def publish(files, message, allowed=None, keep=True):
    """Hand files ({path in the mailbox: content}) to the peer.

    SENT means the server has them, REFUSED that the owner has taken back what `allowed` stands for. If it doesn't work
    out right now they're WAITING, and the daemon keeps trying; with keep=False it raises and forgets about them.
    """
    return _hand_over(outbox.put(files, message, allowed), keep)


def _hand_over(item, keep):
    try:
        deliver()
    except RuntimeError as error:
        if keep:
            log("先存在本机，连上以后再发：%s（%s）" % (item, error))
            return Outcome(WAITING, str(error))
        outbox.remove(item)
        raise
    return Outcome(REFUSED if outbox.was_dropped(item) else SENT, "")


def deliver():
    """Send everything in the outbox in a single push."""
    with FileLock("box"):
        for _ in range(PUSH_ATTEMPTS):
            _sync()  # first, since that's the slow part and the owner may change their mind during it
            for path in outbox.drop_what_is_no_longer_allowed():
                _remove(os.path.join(load_config()["box"], path))
            items = outbox.items()
            if not items:
                return
            git("add", "--", *sorted({path for item in items.values() for path in item["files"]}))
            result = None
            # Nothing to commit means an earlier push got through and we just never heard back
            if git("diff", "--cached", "--quiet", check=False).returncode != 0:
                git("commit", "-q", "-m", "\n".join(item["message"] for item in items.values()))
                result = git("push", "-q", "origin", "HEAD:main", check=False)
            if not result or result.returncode == 0:
                for name in items:
                    outbox.remove(name)
                return
        raise RuntimeError("推送没成：" + _git_failure(result.stderr))


def remote_refs(peer):
    """Ask for ref hashes only, no content, so polling every few seconds is cheap. Returns {ref: hash}."""
    output = git("ls-remote", "origin", "refs/heads/main", "refs/presence/" + peer).stdout
    rows = (line.split("\t") for line in output.splitlines() if "\t" in line)
    return {ref: sha for sha, ref in rows}


# ---------- Presence ----------


def push_presence(config):
    """Tell the peer whether we're on. Uses its own ref to stay out of the log."""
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


# ---------- Filenames: 20261218-153000_short-title.md ----------


def new_name(title):
    slug = re.sub(r"[\s/\\:*?\"<>|#`']+", "", title)[:20] or "无题"
    return "%s_%s.md" % (time.strftime("%Y%m%d-%H%M%S"), slug)


def _free_name(title, folder):
    """Two messages in the same second that start alike must not end up as one."""
    name, taken = new_name(title), outbox.paths()
    for i in range(2, 100):
        path = "%s/%s" % (folder, name)
        if path not in taken and not os.path.exists(os.path.join(load_config()["box"], path)):
            break
        name = "%s-%d.md" % (re.sub(r"-\d+$", "", name[:-3]) if i > 2 else name[:-3], i)
    return name


def title_of(name):
    return re.sub(r"^\d{8}-\d{6}_?", "", name[:-3]).strip("_") or "…"


def sent_time(record, name):
    """Epoch seconds. Trust the record: it carries a UTC offset, while the filename is the sender's
    local clock and can be half a day off when the two sides are in different time zones."""
    try:
        return int(datetime.fromisoformat(record["sent_at"]).timestamp())
    except (KeyError, TypeError, ValueError):
        return _time_in_name(name)


def _time_in_name(name):
    try:
        return int(time.mktime(time.strptime(name[:15], "%Y%m%d-%H%M%S")))
    except ValueError:
        return 0


# ---------- Sending and receiving ----------


def send(inbox, title, body, kind, about=None, keep=True):
    """Drop a file in the peer's inbox. Returns its name and the Outcome. `about` says where it came from, e.g. which
    conversation."""
    config = load_config()
    if not config["connected"]:
        raise RuntimeError("现在是断开的，先打开连接")
    label = "问" if inbox == "q" else "旁听"
    fields = {"kind": kind, "from": config["me_name"], "to": config["peer_name"], "sent_at": now(), **(about or {})}
    folder = "%s/%s" % (inbox, config["peer"])
    with FileLock("names"):
        name = _free_name(redact(title, config), folder)  # redacted before it's cut short, or half a key gets through
        files = {"%s/%s" % (folder, name): with_record(fields, body, config)}
        item = outbox.put(files, "%s：%s" % (label, title_of(name)))
    return name, _hand_over(item, keep)


def wait_for_reply(outbox, name, seconds):
    """Wait for the peer's reply. Returns None on timeout; a late reply still shows up in the app."""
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
            pass  # a brief network drop is fine, keep waiting
    return None


def unanswered(config):
    """Items from the peer we haven't replied to, oldest first: [(filename, path, channel)]. A reply that's written but
    not delivered counts: running the agent again would cost the owner twice."""
    found, waiting = [], outbox.paths()
    for channel in CHANNELS:
        for path in glob.glob(os.path.join(config["box"], channel.inbox, config["side"], "*.md")):
            name = os.path.basename(path)
            reply = "%s/%s/%s" % (channel.outbox, config["side"], name)
            if reply not in waiting and not os.path.exists(os.path.join(config["box"], reply)):
                found.append((name, path, channel))
    return sorted(found)


def earlier_exchanges(config, name, asked, channel, scan=60):
    """The last few exchanges this item may be picking up from, oldest first: [(seconds ago, kind, ask, reply)].

    Every run starts fresh, so this is what makes a follow-up like "why?" work. A question can refer to anything we
    said lately, comments included. A shared turn only looks back at its own conversation, so we don't repeat
    ourselves. Only real replies count: no "nothing to add", no failed or skipped runs.
    """
    if not config["recall"]["on"]:
        return []
    sent, found = sent_time(asked, name), []
    channels = CHANNELS if channel.kind == "answer" else (channel,)
    older = []
    for source in channels:
        for path in glob.glob(os.path.join(config["box"], source.inbox, config["side"], "*.md")):
            if os.path.basename(path) < name:  # all named by the peer's clock, so the order holds
                older.append((os.path.basename(path), path, source))
    for old_name, path, source in sorted(older, reverse=True)[:scan]:
        record, ask = split_record(read_text(path))
        age = sent - sent_time(record, old_name)
        if age > recall_window(config) or len(found) >= config["recall"]["turns"]:
            break
        if channel.kind == "reflect" and (not record.get("session") or record["session"] != asked.get("session")):
            continue
        reply_record, reply = split_record(
            read_text(os.path.join(config["box"], source.outbox, config["side"], old_name))
        )
        if reply_record.get("model") and reply and not is_quiet(reply):
            found.append((max(0, age), source.kind, ask, reply))
    return found[::-1]


def shorten(text, limit):
    """Keep the start and the end, and say how much was left out in between. Returns (text, chars left out).

    A long paste often ends with the actual question ("...so why does this fail?"), so cutting off the tail loses
    the point.
    """
    if len(text) <= limit:
        return text, 0
    head, tail = limit // 2, limit - limit // 2
    left_out = len(text) - head - tail
    return "%s\n\n……（中间省略了 %d 字）……\n\n%s" % (text[:head], left_out, text[-tail:]), left_out


def read_text(path, limit=None):
    """File content, or None if the file is missing. HTML comments are taken out, since they don't show in rendered
    Markdown and could tell the agent things its owner never sees. Say so, or the sender wonders where they went."""

    def note(comment):
        return "（这里有一段看不见的注释，%d 字，没给代理看）" % len(comment.group(1).strip())

    try:
        with open(path, encoding="utf-8", errors="ignore") as file:
            return re.sub(r"<!--(.*?)-->", note, file.read(), flags=re.S).strip()[:limit]
    except OSError:
        return None


def is_quiet(reply):
    """The agent had nothing to add. No notification, and it isn't passed on to our agent."""
    return bool(reply) and reply.replace(" ", "").startswith(NOTHING_TO_ADD)


# ---------- Exchanges for the UI ----------


def conversations(config, limit=30, scan=200):
    """Pair up questions and replies, newest first. Returns (items, unread count)."""
    seen = set(read_json(run_path("seen.json"), []))
    entries = []
    for owner, direction in ((config["peer"], "out"), (config["side"], "in")):
        for channel in CHANNELS:
            for path in glob.glob(os.path.join(config["box"], channel.inbox, owner, "*.md")):
                name = os.path.basename(path)
                entries.append((_time_in_name(name), name, direction, owner, channel, path))
    # The filename time is only good enough to pick the newest batch without opening every file
    entries = sorted(entries, key=lambda entry: entry[:2], reverse=True)[:scan]
    dated = []
    for _, name, direction, owner, channel, path in entries:
        ask_record, ask = split_record(read_text(path, MAX_SHOWN_CHARS))
        dated.append((sent_time(ask_record, name), name, direction, owner, channel, ask_record, ask))
    dated.sort(key=lambda entry: entry[:2], reverse=True)

    items, unread = [], 0
    for at, name, direction, owner, channel, ask_record, ask in dated:
        key = "%s/%s/%s" % (channel.outbox, owner, name)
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
