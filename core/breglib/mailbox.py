"""The mailbox: a shared Git repo that doubles as transport and a timestamped log.

    q/<recipient>/  direct questions          a/<author>/  answers, same filename as the question
    r/<recipient>/  shared turns              c/<author>/  comments, same filename as the turn

    t/<author>/     talk between the two owners' own agents, see talk.py

Of what arrives here, only q and r wake an agent. a and c trigger nothing, so the two agents can't get into a loop.
t wakes nothing either: an agent reads it when it chooses to, and two that both keep reading can talk for as long
as their own sessions run.
Besides these there are daily/, a page a day for those who switch that on, and milestones.md, a table both sides add to.

The folder on this machine is a copy of the server's, nothing more. A power cut can leave Git in a state it refuses to
work with, and until 1.6.1 that meant no mail at all until someone cleaned up by hand. So anything we write goes to the
outbox first (see outbox.py), and a copy that's in a bad state is simply taken from the server again.

Whoever can push to the mailbox decides what is in it, and Git can store more than text: links, and references to other
repositories. We read and write these files outside the agent's sandbox, so a link must never lead us out of the
folder. That's checked twice: a version with anything but plain files in it isn't taken over at all, and every path is
looked at again before it's read or written, because an older BREG may have left something here.
"""

import glob
import json
import os
import re
import shutil
import subprocess
import tempfile
import time
import unicodedata
from collections import namedtuple
from datetime import datetime

from breglib import outbox
from breglib.access import permission
from breglib.config import FileLock, load_config, log, read_json, recall_window, run_path, write_json
from breglib.record import now, split_record, split_reply, with_record
from breglib.redact import redact

GIT_ENV = {
    "GIT_TERMINAL_PROMPT": "0",  # nobody is there to type a password, so fail fast
    "GIT_SSH_COMMAND": "ssh -o BatchMode=yes -o ConnectTimeout=10 -o ServerAliveInterval=5 -o ServerAliveCountMax=3",
}
# git likes to tidy up in a detached process. That would look like something our agent left behind, see process.py
IN_FRONT = ("-c", "gc.autoDetach=false", "-c", "maintenance.autoDetach=false")
IN_FRONT += ("-c", "http.lowSpeedLimit=100", "-c", "http.lowSpeedTime=15")  # give up on a server that stops talking
# Should a link get past us after all, Git writes it down as a small text file
NO_LINKS = ("-c", "core.symlinks=false")
PUSH_ATTEMPTS = 4
NOW = 60  # seconds that something may take to go out when it has to go out now
MILESTONES = "milestones.md"
MILESTONES_START = "# Milestones\n\n| Date | Side | Milestone |\n|---|---|---|"
MAX_SHOWN_CHARS = 6000
MAX_ASK_CHARS = 8000  # how much of a question the answering agent reads; past that, the middle is left out
MAX_TITLE_CHARS = 48  # of a filename
NOT_PLAIN = "Something in the mailbox isn't a plain file, so BREG takes nothing from it and sends nothing. Its name is in run/breg.log. Once it's removed from the mailbox, everything goes on by itself"
NOTHING_TO_ADD = "Nothing to add."
# Since 1.7 the record says when a reply is quiet. Older versions look for this phrase instead, "nothing to add" in
# Chinese. Spelled out in escapes because the text itself no longer appears anywhere
QUIET_SINCE = [1, 7]
OLD_NOTHING_TO_ADD = "\u6ca1\u6709\u8865\u5145"
# git's last line is often half a sentence ("and the repository exists."), so say what it means. Patterns, first match
# wins. SSH and https word the same trouble differently; GitHub's own words come before the general ones
LOCAL_NETWORK = "Can't reach the mailbox server. Either it's off, or macOS keeps BREG's background service (python3) out of the local network. Allow it in System Settings → Privacy & Security → Local Network"
NO_SUCH_MAILBOX = "The mailbox server has no such repository, or this computer's account can't see it. Check the address, and that you were given access"
NO_CONNECTION = (
    ("Could not resolve host", "Can't find the mailbox server. Either the network is down or the address is wrong"),
    ("timed out", "Can't reach the mailbox server. Either the network is down or that machine is off"),
    ("Connection refused", "The mailbox server refused the connection. It may be starting up, or remote login is off"),
    # Also what a program gets that isn't allowed into the local network. Since macOS 15 that can hit a background
    # service like ours, but never a command in a terminal: "git ls-remote" works there, and BREG still can't connect.
    # See Apple's TN3179. Over https it only says "Failed to connect", so there the address has to tell
    ("No route to host", LOCAL_NETWORK),
    (r"Failed to connect to (10\.|192\.168\.|172\.(1[6-9]|2\d|3[01])\.|\S+\.local )", LOCAL_NETWORK),
    ("Operation too slow", "The mailbox server took too long to respond"),
    (
        "Permission to .* denied|returned error: 403",
        "This computer may read the mailbox but not write to it. Ask whoever owns the repository for write access",
    ),
    ("Permission denied", "The mailbox server didn't let this computer in. The key is wrong or not registered yet"),
    (
        "could not read Username|could not read Password|Authentication failed",
        "The mailbox server wants a sign-in that Git on this computer doesn't have, or no longer accepts the one it has. Sign in with Git once, or use an SSH address",
    ),
    (
        "Host key verification failed",
        "This computer doesn't know the mailbox server yet. Connect to it once by hand and confirm its fingerprint",
    ),
    ("does not appear to be a git repository|[Rr]epository not found|repository '.*' not found", NO_SUCH_MAILBOX),
    (
        "Could not read from remote repository|unable to access",
        "Can't reach the mailbox. The network is down, the server is off, or it didn't let this computer in",
    ),
)
# "Permission denied" can also be about a file on this computer, so only look any further when Git talked to a server
ABOUT_THE_SERVER = (
    "remote repository|ssh:|unable to access|repository '.*' not found|could not read (User|Pass)|Authentication failed"
)

Channel = namedtuple("Channel", "inbox outbox kind")
CHANNELS = (Channel("q", "a", "answer"), Channel("r", "c", "reflect"))


# ---------- Git ----------


def git(*args, check=True, cwd=None, timeout=60):
    # The update's source goes through here as well, and what's in there is none of the mailbox's business
    command = ["git", *IN_FRONT, *(() if cwd else NO_LINKS), "-C", cwd or load_config()["box"], *args]
    env = {**os.environ, **GIT_ENV}
    # A calling agent's identity variables override the alias configured in the mailbox, even for presence.
    for key in ("GIT_AUTHOR_NAME", "GIT_AUTHOR_EMAIL", "GIT_COMMITTER_NAME", "GIT_COMMITTER_EMAIL"):
        env.pop(key, None)
    try:
        result = subprocess.run(command, capture_output=True, text=True, timeout=timeout, env=env)
    except subprocess.TimeoutExpired:
        raise RuntimeError("The mailbox server took too long to respond")
    if check and result.returncode != 0:
        raise RuntimeError(_git_failure(result.stderr or result.stdout) or "git %s failed" % args[0])
    return result


def _git_failure(output):
    if re.search(ABOUT_THE_SERVER, output):
        for sign, meaning in NO_CONNECTION:
            if re.search(sign, output):
                return meaning
    return output.strip().split("\n")[-1][:160]


_last_odd = None


class NotPlain(RuntimeError):
    """The mailbox holds something that isn't a plain file. Our copy is fine, so there's nothing to repair."""

    def __init__(self):
        super().__init__(NOT_PLAIN)


def _refuse_links(commit):
    """Before any of it reaches the folder. We stay on the last version that was fine, keep what's waiting to go out,
    and look again at the next check."""
    # Without -z, Git spells out unusual names, so none of them can break the output or our log
    rows = git("ls-tree", "-r", commit).stdout.splitlines()
    odd = [row.partition("\t")[2] for row in rows if not row.startswith("100")]  # 120000 is a link, 160000 a repository
    if odd:
        global _last_odd
        if odd != _last_odd:  # we look again every few seconds
            log("Not a plain file in the mailbox: %s" % ", ".join(odd[:5])[:400])
        _last_odd = odd
        raise NotPlain


def _leads_astray(path, box=None):
    """Whether anything between the mailbox folder and this file is a link, or the path leaves the folder. Where the
    folder itself is doesn't matter: the owner may have put it behind a link of their own."""
    box = box or load_config()["box"]
    return os.path.realpath(path) != os.path.join(os.path.realpath(box), os.path.relpath(path, box))


def pull():
    with FileLock("box"):
        _connected()  # the switch can change while another writer holds the lock
        _sync()


def _sync():
    """Make our copy match the server's, whatever state it's in. Call with the lock held."""
    try:
        return _take_servers_version()
    except NotPlain:
        raise
    except RuntimeError:
        if _is_sound():
            raise  # the network, or the server said no
        _start_over()
        return _take_servers_version()


def _take_servers_version():
    box = load_config()["box"]
    for name in ("index.lock", "HEAD.lock", "rebase-merge", "rebase-apply"):  # we hold the lock, so these are leftovers
        path = os.path.join(box, ".git", name)
        shutil.rmtree(path, ignore_errors=True) if os.path.isdir(path) else _remove(path)
    git("fetch", "-q", "origin", "+refs/heads/main:refs/remotes/origin/main")
    _refuse_links("origin/main")
    # A clone may have no first commit locally when the server's default branch isn't main.
    head = git("rev-parse", "--verify", "-q", "HEAD", check=False)
    behind = head.stdout != git("rev-parse", "origin/main").stdout
    if behind and head.returncode == 0:
        _take_over_from_before_the_outbox(head.stdout.strip())
    if behind or git("status", "--porcelain", "--untracked-files=no").stdout:
        git("reset", "-q", "--hard", "origin/main")
    # Half-written files would count as answers
    # A writer can enqueue another row even while we hold the box lock. Acknowledge only this snapshot.
    waiting = outbox.items()
    outbox.drop_what_is_no_longer_allowed(waiting)
    for path in git("ls-files", "--others", "-z").stdout.split("\0"):
        whole = os.path.join(box, path)
        if path and (_leads_astray(whole, box) or not any(path in item["files"] for item in waiting.values())):
            _remove(whole)  # a link itself, never what it leads to
    # What's still waiting to go out stays visible. Whatever is there already gets replaced, not trusted: it may have
    # been cut short, or be what the server has, like this morning's summary when there's a new one
    for item in waiting.values():
        for path, text in item["files"].items():
            _write(os.path.join(box, path), _with_row(os.path.join(box, path), text) if path == MILESTONES else text)
    return waiting


def _with_row(path, row):
    """Both sides add to the milestones, so what waits is only our row, and it goes under whatever is there by now."""
    table = MILESTONES_START
    if _leads_astray(path):
        raise NotPlain
    if os.path.isdir(path):
        _in_the_way(path)
    if os.path.exists(path):
        with open(path, encoding="utf-8") as file:
            table = file.read().rstrip("\n")
    return table if row in table.split("\n") else table + "\n" + row


def _take_over_from_before_the_outbox(head, cwd=None):
    """1.6 can leave local commits, even after a downgrade. Keep our unsent questions and milestone rows.
    Answer again under today's permission instead of replaying old replies. Shared turns are old news.
    """
    common = git("merge-base", "origin/main", head, cwd=cwd, check=False)
    if common.returncode not in (0, 1):
        raise RuntimeError(_git_failure(common.stderr))
    # Both sides can seed an empty mailbox independently. In that case compare their trees directly.
    start = common.stdout.strip() or "origin/main"
    if start == head:
        return
    config = load_config()
    folder = "q/" + config["peer"] + "/"
    pending = outbox.items().values()

    def added_since(base):
        # Comparing only with the server would also repost questions it has deliberately removed.
        paths = git("diff", "--no-renames", "--diff-filter=A", "--name-only", "-z", base, head, "--", folder, cwd=cwd)
        return set(paths.stdout.split("\0")) - {""}

    added = added_since(start)
    if added and start != "origin/main":
        added &= added_since("origin/main")
    for path in sorted(added):
        is_plain = git("ls-tree", head, "--", path, cwd=cwd).stdout.startswith("100")  # nobody asks in a link
        if is_plain and not any(path in item["files"] for item in pending):
            text = git("show", head + ":" + path, cwd=cwd).stdout
            outbox.put({path: text}, "ask: " + title_of(os.path.basename(path)))
            log("Asked before the update but never sent, so it goes out now: %s" % path)

    changes = git("diff", "--no-color", "--unified=0", start, head, "--", MILESTONES, cwd=cwd)
    for line in changes.stdout.splitlines():
        if line.startswith("+| ") and line.split(" | ", 2)[1:2] == [config["side"]]:
            row = line[1:]
            if not any(item["files"].get(MILESTONES) == row for item in pending):
                outbox.put({MILESTONES: row}, "milestone: " + row.split(" | ", 2)[-1][:40])


def _is_sound():
    return all(git(*check, check=False).returncode == 0 for check in (["status"], ["fsck", "--connectivity-only"]))


def _start_over():
    """Clone next to the broken copy first, so that failing here leaves us no worse off."""
    box = load_config()["box"]
    note = run_path("repair.json")
    if not os.path.lexists(box):
        # A restart between the two moves still needs the old Git config to know which server to use.
        previous = read_json(note, "")
        if isinstance(previous, str) and re.fullmatch(re.escape(box) + r"\.broken-\d+", previous):
            os.rename(previous, box)
    asked = ["config", "--file", os.path.join(box, ".git", "config")]  # Git may not take it for a repository any more
    keys = ("remote.origin.url", "user.name", "user.email")
    settings = {key: git(*asked, key, cwd=os.path.dirname(box)).stdout.strip() for key in keys}
    # A pre-existing box.new need not be ours. Only discard the scratch directory we made.
    with tempfile.TemporaryDirectory(dir=os.path.dirname(box)) as staging:
        fresh = os.path.join(staging, "box")
        # After the word clone the setting also stays in the new copy, for Git used by hand. No files yet: they come
        # with the first look at what the server has, and only if it's fine
        git(
            "clone",
            "-q",
            "--no-checkout",
            *NO_LINKS,
            settings.pop("remote.origin.url"),
            fresh,
            cwd=os.path.dirname(box),
        )
        for key, value in settings.items():
            git("config", key, value, cwd=fresh)
        # An unreadable index can stop the first fetch before we see 1.6's unsent mail. Ask just for
        # its commit from the intact copy. Never put unconfirmed history on the branch we push.
        saved = git("fetch", "-q", "--no-tags", "--", os.path.join(box, ".git"), "HEAD", cwd=fresh, check=False)
        if saved.returncode == 0:
            _take_over_from_before_the_outbox(git("rev-parse", "FETCH_HEAD", cwd=fresh).stdout.strip(), cwd=fresh)
        broken = "%s.broken-%d" % (box, time.time() * 1000)
        write_json(note, broken)
        os.rename(box, broken)
        os.rename(fresh, box)
        _remove(note)
    log("Our copy of the mailbox was broken. Fetched a new one and kept the old one at %s" % broken)


def _write(path, text):
    """Renamed into place, so that a hook waiting for a comment never reads half of it."""
    if _leads_astray(path) or _leads_astray(path + ".new"):
        raise NotPlain
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path + ".new", "w", encoding="utf-8") as file:
            file.write(text.rstrip("\n") + "\n")
        os.replace(path + ".new", path)
    except (FileExistsError, NotADirectoryError, IsADirectoryError):
        _in_the_way(path)


def _in_the_way(path):
    """A file where a folder belongs, or the other way round. On a Mac "Q" is enough to block "q"."""
    log("The mailbox has something else in the place of %s" % os.path.relpath(path, load_config()["box"]))
    raise NotPlain


def _remove(path):
    try:
        os.remove(path)
    except OSError:
        pass


SENT, WAITING, REFUSED = "sent", "waiting", "refused"
Outcome = namedtuple("Outcome", "state why")  # why: what kept it from going out, in words for the owner


def publish(files, message, allowed=None, if_dropped=None):
    """Hand files ({path in the mailbox: content}) to the peer.

    SENT means the server has them, REFUSED that the owner has taken back what `allowed` stands for. If it doesn't work
    out right now they're WAITING, and the daemon keeps trying. `if_dropped` is a note for outbox.dropped().
    """
    return _hand_over(outbox.put(files, message, allowed, if_dropped=if_dropped), files)


def add_milestone(text):
    config = _connected()
    line = redact(text, config).replace("|", "/").replace("\n", " ")
    row = "| %s | %s | %s |" % (time.strftime("%Y-%m-%d"), config["side"], line)
    return publish({MILESTONES: row}, "milestone: " + line[:40])


def _connected():
    """The config, for whatever is about to send something."""
    config = load_config()
    if not config["connected"]:
        raise RuntimeError("BREG is switched off. Turn the connection on first")
    return config


def _hand_over(item, files, keep=True):
    with FileLock("box"):
        why = "Couldn't read the saved message"
        try:
            if item in _deliver():
                return Outcome(SENT, "")
        except RuntimeError as error:
            why = str(error)
        if not outbox.pending(item):
            # Another sender can take our item between enqueue and locking. Its process-local outcome
            # can't tell us whether it sent or discarded it. Compare with the server's last known tree.
            return Outcome(SENT if _confirmed(files) else REFUSED, "")
        if keep:
            log("Kept here until the connection is back: %s (%s)" % (item, why))
            return Outcome(WAITING, why)
        outbox.remove(item)  # no second writer may start delivering this turn while we give up on it
        raise RuntimeError(why)


def _confirmed(files):
    for path, text in files.items():
        result = git("show", "origin/main:" + path, check=False)
        if result.returncode:
            return False
        if path == MILESTONES:
            if text not in result.stdout.splitlines():
                return False
        elif result.stdout.rstrip("\n") != text.rstrip("\n"):
            return False
    return True


def deliver():
    """Send everything in the outbox in a single push."""
    with FileLock("box"):
        _deliver()


def _deliver():
    """Called under the mailbox lock. Return just the entries the server confirmed this time."""
    failure = ""
    for _ in range(PUSH_ATTEMPTS):
        if not load_config()["connected"]:
            # A finishing reply must still be refused locally, without fetching someone else's mail.
            outbox.drop_what_is_no_longer_allowed(outbox.items())
            _connected()
        items = _sync()
        if not items:
            return {}
        _connected()  # what was waiting from before goes on waiting
        git("add", "--", *sorted({path for item in items.values() for path in item["files"]}))
        # Nothing to commit means an earlier push got through and we just never heard back
        if git("diff", "--cached", "--quiet", check=False).returncode != 0:
            sent = False
            try:
                git("commit", "-q", "-m", "\n".join(item["message"] for item in items.values()))
                withdrawn = outbox.drop_what_is_no_longer_allowed(items)
                if withdrawn:
                    # This could be the last attempt. Restore just these paths while the commit still
                    # tracks them, or the abandoned draft would hide the question until the next fetch.
                    git(
                        "--literal-pathspecs",
                        "restore",
                        "--source=origin/main",
                        "--staged",
                        "--worktree",
                        "--",
                        *withdrawn,
                    )
                    continue
                _connected()
                result = git("push", "-q", "origin", "HEAD:main", check=False)
                if result.returncode:
                    failure = _git_failure(result.stderr)
                    continue
                sent = True
            finally:
                if not sent:
                    # A downgrade to 1.6 pushes HEAD without checking the outbox. Leave unsent files
                    # visible locally but keep them out of both the branch and the index.
                    git("reset", "-q", "--mixed", "origin/main")
        for name in items:
            outbox.remove(name)
        return items
    raise RuntimeError(failure or "The mailbox server didn't accept it")


def remote_refs(peer):
    """Ask for ref hashes only, no content, so polling every few seconds is cheap. Returns {ref: hash}."""
    output = git("ls-remote", "origin", "refs/heads/main", "refs/presence/" + peer).stdout
    rows = (line.split("\t") for line in output.splitlines() if "\t" in line)
    return {ref: sha for sha, ref in rows}


# ---------- Presence ----------


def push_presence(config):
    """Tell the peer whether we're on. Uses its own ref to stay out of the log."""
    with FileLock("box"):
        current = load_config()
        if config["connected"] != current["connected"]:
            return  # a heartbeat or goodbye can spend a long time waiting behind a push
        status = {"at": int(time.time()), "on": current["connected"], "accept": current["accept"]}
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
    slug = re.sub(r"[\s/\\:*?\"<>|#`'.,;!-]+", "-", title).strip("-")
    if len(slug) > MAX_TITLE_CHARS:
        gap = slug.rfind(
            "-", 0, MAX_TITLE_CHARS + 1
        )  # don't cut through a word, in languages that put gaps between them
        slug = slug[: gap if gap > MAX_TITLE_CHARS // 2 else MAX_TITLE_CHARS]
    return "%s_%s.md" % (time.strftime("%Y%m%d-%H%M%S"), slug or "untitled")


def _free_name(title, folder):
    """Two messages in the same second that start alike must not end up as one."""

    # Two entries can still be waiting when neither exists on disk. The usual Mac volume treats
    # case and composed accents as the same name, so reserve those spellings together.
    def key(path):
        return unicodedata.normalize("NFC", path).casefold()

    taken = {key(path) for path in outbox.paths()}
    box, name = load_config()["box"], new_name(title)
    stem, i = name[:-3], 2
    while True:
        path = "%s/%s" % (folder, name)
        if key(path) not in taken and not os.path.exists(os.path.join(box, path)):
            return name
        name = "%s-%d.md" % (stem, i)
        i += 1


def title_of(name):
    return re.sub(r"^\d{8}-\d{6}_?", "", name[:-3]).strip("_").replace("-", " ") or "…"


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
    except (ValueError, OverflowError):  # not a time, or a year that this computer's clock can't count from
        return 0


# ---------- Sending and receiving ----------


def send(inbox, title, body, kind, about=None, keep=True, allowed=None):
    """Drop a file in the peer's inbox. Returns its name and the Outcome. `about` says where it came from, e.g. which
    conversation. With keep=False it goes out now, under what's open now, or not at all: then it raises."""
    config = _connected()
    label = "ask" if inbox == "q" else "share"
    fields = {"kind": kind, "from": config["me_name"], "to": config["peer_name"], "sent_at": now(), **(about or {})}
    folder = "%s/%s" % (inbox, config["peer"])
    with FileLock("names"):
        name = _free_name(redact(title, config), folder)  # redacted before it's cut short, or half a key gets through
        files = {"%s/%s" % (folder, name): with_record(fields, body, config)}
        now_or_never = (
            {} if keep else {"allowed": allowed or permission(config, "connected"), "until": time.time() + NOW}
        )
        item = outbox.put(files, "%s: %s" % (label, title_of(name)), **now_or_never)
    return name, _hand_over(item, files, keep)


def wait_for_reply(outbox, name, seconds):
    """Wait for the peer's reply. Returns None on timeout; a late reply still shows up in the app."""
    config = _connected()
    path = os.path.join(config["box"], outbox, config["peer"], name)
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if os.path.exists(path):
            _connected()
            return read_message(path)
        time.sleep(3)
        # CLI and hook waits run in their own processes. Stopping the daemon's poll cannot stop these.
        _connected()
        try:
            pull()
        except RuntimeError:
            pass  # a brief network drop is fine, keep waiting
    return None


def _inbox_files(config, channel, owner):
    # Only the extension is a pattern. A mailbox folder can have brackets in its name.
    folder = os.path.join(config["box"], channel.inbox, owner)
    if _leads_astray(folder, config["box"]):
        return []
    return [path for path in glob.glob(os.path.join(glob.escape(folder), "*.md")) if not os.path.islink(path)]


def unanswered(config):
    """Items from the peer we haven't replied to, oldest first: [(filename, path, channel)]. A reply that's written but
    not delivered counts: running the agent again would cost the owner twice."""
    found, waiting = [], outbox.paths()
    for channel in CHANNELS:
        for path in _inbox_files(config, channel, config["side"]):
            name = os.path.basename(path)
            reply = "%s/%s/%s" % (channel.outbox, config["side"], name)
            if reply not in waiting and not os.path.exists(os.path.join(config["box"], reply)):
                found.append((name, path, channel))
    return sorted(found)


def earlier_exchanges(config, name, asked, channel, scan=60):
    """The last few exchanges this item may be picking up from, oldest first: [(seconds ago, kind, ask, reply)].

    Every run starts fresh, so this is what makes a follow-up like "why?" work. A question can refer to anything we
    said lately, comments included. A shared turn only looks back at its own conversation, so we don't repeat
    ourselves. Only real replies count: no quiet ones, no failed or skipped runs.
    """
    if not config["recall"]["on"]:
        return []
    sent, found = sent_time(asked, name), []
    channels = CHANNELS if channel.kind == "answer" else (channel,)
    older = []
    for source in channels:
        for path in _inbox_files(config, source, config["side"]):
            old_name = os.path.basename(path)
            if old_name < name:  # all named by the peer's clock, so the order holds
                older.append((old_name, path, source))
    older.sort(reverse=True)
    for old_name, path, source in older[:scan]:
        record, ask = split_record(read_message(path))
        age = sent - sent_time(record, old_name)
        if age > recall_window(config) or len(found) >= config["recall"]["turns"]:
            break
        if channel.kind == "reflect" and (not record.get("session") or record["session"] != asked.get("session")):
            continue
        # The working copy also shows unsent drafts, possibly written under a permission just withdrawn.
        # Only the server's tree tells us which answer the peer could actually have seen.
        key = "%s/%s/%s" % (source.outbox, config["side"], old_name)
        if not os.path.exists(os.path.join(config["box"], key)):
            continue
        sent_reply = git("show", "origin/main:" + key, check=False)
        if sent_reply.returncode:
            continue
        reply_record, reply = split_reply(visible_text(sent_reply.stdout))
        if reply_record.get("model") and reply and not is_quiet(reply_record, reply):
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
    return "%s\n\n[... %d characters left out here ...]\n\n%s" % (text[:head], left_out, text[-tail:]), left_out


def read_message(path):
    """A file in the mailbox, or None if it's missing or a link leads there."""
    return None if _leads_astray(path) else read_text(path)


def read_as_written(path, limit, box=None):
    """A file in the mailbox with nothing taken out, for a reader that takes the record off first. None if it's
    missing, a link leads there, or it has more than `limit` bytes. Whoever reads many passes the mailbox's folder."""
    try:
        if _leads_astray(path, box) or os.path.getsize(path) > limit:
            return None
        with open(path, encoding="utf-8", errors="ignore") as file:
            return file.read()
    except OSError:
        return None


def read_text(path):
    """File content, or None if the file is missing. HTML comments are taken out, since they don't show in rendered
    Markdown and could tell the agent things its owner never sees. Say so, or the sender wonders where they went."""

    try:
        with open(path, encoding="utf-8", errors="ignore") as file:
            return visible_text(file.read())
    except OSError:
        return None


def visible_text(text):
    """Left to right, once: a file full of comments that begin and never end must not take minutes."""
    shown, at = [], 0
    while True:
        start = text.find("<!--", at)
        end = text.find("-->", start + 4) if start >= 0 else -1
        if end < 0:
            return "".join([*shown, text[at:]]).strip()
        hidden = len(text[start + 4 : end].strip())
        shown += [text[at:start], "[a hidden comment, %d characters, not shown to the agent]" % hidden]
        at = end + 3


def is_quiet(record, reply):
    """The agent had nothing to add. No notification, and it isn't passed on to our agent."""
    return bool(record.get("quiet")) or _in_old_words(record, reply)


def _in_old_words(record, reply):
    # Only the old stale receipt adds a sentence. The same opening can be part of a real answer.
    words = "".join((reply or "").split())
    if record.get("skipped") == "stale":
        return words.startswith(OLD_NOTHING_TO_ADD)
    return words.rstrip(".!\u3002\uff01") == OLD_NOTHING_TO_ADD


def quiet_reply(asked, words):
    """The body of a quiet reply: `words`, unless the version that asked only knows the old phrase."""
    version = [int(number) for number in re.findall(r"\d+", str(asked.get("breg") or 0))[:2]]
    return words if version >= QUIET_SINCE else OLD_NOTHING_TO_ADD


# ---------- Exchanges for the UI ----------


def conversations(config, limit=30, scan=200):
    """Pair up questions and replies, newest first. Returns (items, unread count)."""
    seen = set(read_json(run_path("seen.json"), []))
    entries = []
    for owner, direction in ((config["peer"], "out"), (config["side"], "in")):
        for channel in CHANNELS:
            for path in _inbox_files(config, channel, owner):
                name = os.path.basename(path)
                entries.append((_time_in_name(name), name, direction, owner, channel, path))
    # The filename time is only good enough to pick the newest batch without opening every file
    entries = sorted(entries, key=lambda entry: entry[:2], reverse=True)[:scan]
    dated = []
    for _, name, direction, owner, channel, path in entries:
        ask_record, ask = split_record(read_message(path))
        shown, _ = shorten(ask, MAX_SHOWN_CHARS)
        dated.append((sent_time(ask_record, name), name, direction, owner, channel, ask_record, shown))
    dated.sort(key=lambda entry: entry[:2], reverse=True)

    items, unread = [], 0
    for at, name, direction, owner, channel, ask_record, ask in dated:
        key = "%s/%s/%s" % (channel.outbox, owner, name)
        # Beyond the visible rows only unread replies to us can still affect the badge.
        if len(items) >= limit and (direction == "in" or key in seen):
            continue
        reply_text = read_message(os.path.join(config["box"], key))
        reply_record, reply = split_reply(reply_text) if reply_text else ({}, None)
        quiet = is_quiet(reply_record, reply)
        is_new = direction == "out" and bool(reply) and not quiet and key not in seen
        unread += is_new
        if len(items) < limit:
            if quiet and _in_old_words(reply_record, reply):
                reply = NOTHING_TO_ADD
            elif reply:
                reply, _ = shorten(reply, MAX_SHOWN_CHARS)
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
