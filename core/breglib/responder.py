"""Replies to the peer: answers, comments and the daily summary."""

import os
import re
import time

from breglib.access import permission, refresh_repos
from breglib.agent import ask_agent
from breglib.config import FileLock, load_config, log, read_json, run_path, stale_after, write_json
from breglib.mailbox import (
    MAX_ASK_CHARS,
    NOTHING_TO_ADD,
    REFUSED,
    earlier_exchanges,
    is_quiet,
    publish,
    quiet_reply,
    read_message,
    sent_time,
    shorten,
    title_of,
)
from breglib.process import Stopped
from breglib.record import now, split_record, with_record
from breglib.redact import known_secrets, redact

MAX_EARLIER_CHARS = 600  # per side of an earlier exchange; enough to know what was meant
TIMEOUTS = {"answer": 900, "reflect": 300, "daily": 900}
LABELS = {"answer": "answer", "reflect": "comment"}  # for the record, commit messages and log
NO_PROGRESS = "No progress today"

# What the asker sees when we couldn't reply: why, and what to do next, since nothing retries on its own. Fixed
# sentences only, with nothing but the name filled in, so the app on the other side can show them in its own language.
# The raw error stays on this computer, in the log and in the app: it can carry paths and account names.
FAILED = {
    "quota": ("{me}'s agent has used up its quota", "Ask again once it resets, or reach {me} directly if it's urgent"),
    "busy": ("the model behind {me}'s agent is overloaded", "Ask again in a few minutes"),
    "login": ("{me}'s agent isn't signed in, or its sign-in has expired", "Let {me} know, then ask again"),
    "timeout": ("{me}'s agent didn't finish in time", "Ask again with a smaller, more specific question"),
    "empty": ("{me}'s agent came back with nothing", "Ask again, and reach {me} directly if that doesn't help"),
    "lock": ("the safety check on {me}'s side failed, so the agent read nothing", "Let {me} know"),
    "other": (
        "something went wrong on {me}'s side, and the reason is in {me}'s own log",
        "Ask again later, or reach {me} directly",
    ),
}
LIMIT_REACHED = "{me} set a daily limit, and it's used up for today."
NOTHING_OPEN = "{me} hasn't opened any folder yet, so there's nothing to answer from."
SEEN_TOO_LATE = "Nothing to add: seen too late, and {me} skips turns this old."

# noisy directories the summary doesn't need to walk
SKIP_DIRS = (".", "node_modules", "venv", "__pycache__", "build", "dist")

# progress for the UI: what's being answered now, and which model was actually used last
progress = {"current": None, "models": {}, "problem": ""}


def today_usage(add=None):
    """How many replies and comments we've done for the peer today. Kept locally, resets at midnight."""
    with FileLock("usage"):
        path, today = run_path("usage.json"), time.strftime("%Y-%m-%d")
        usage = read_json(path, {})
        if usage.get("day") != today:
            usage = {"day": today, "answer": 0, "reflect": 0, "daily": usage.get("daily", "")}
        if add == "daily":
            usage["daily"] = today
        elif add:
            usage[add] += 1
        if add:
            write_json(path, usage)
        return usage


def respond(name, path, channel):
    """Reply to one item. Even a failure gets a reply, so the peer isn't left waiting."""
    kind, label, started = channel.kind, LABELS[channel.kind], time.time()
    config = load_config()
    refresh_repos(config)  # before the next line: a repository that isn't here yet can't be taken back either
    allowed = permission(config, "connected", "accept")
    raw = read_message(path)
    if raw is None:  # a transient read failure must never close a real question as empty
        raise RuntimeError("Couldn't read " + name)
    asked, text = split_record(raw)
    earlier = earlier_exchanges(config, name, asked, channel)
    try:
        body, model, failed = _compose(name, _with_context(asked, text), kind, earlier, config, allowed)
    except Stopped as reason:  # left unanswered: it gets a fresh run under whatever is open by then
        log("Permission was taken back %s, so nothing went out: %s" % (reason, name))
        return
    quiet = body == NOTHING_TO_ADD or (kind == "reflect" and _says_nothing(body))
    if quiet:
        body = quiet_reply(asked, body)
    fields = {
        "kind": label,
        "quiet": quiet,
        "reply_to": name[:-3],
        "from": config["me_name"],
        "to": config["peer_name"],
        "answered_at": now(),
        "seconds": int(time.time() - started),
        "failed": failed,
    }
    if model:  # absent when the cap was hit or the run failed, since no agent answered
        fields.update(agent=config["harness"], model=model, effort=config[kind]["effort"], earlier=len(earlier))
        # Whoever reads this can then say, in their own language, that the read-only run wrote it and not the person
        fields["locked"] = True
    reply_path = "%s/%s/%s" % (channel.outbox, config["side"], name)
    reply = with_record(fields, body, config, legacy=not asked)
    outcome = publish({reply_path: reply}, "%s: %s" % (label, title_of(name)), allowed)
    if model:
        log("Ran %s for the %s to %s. It was %s" % (model, label, name, outcome.state))


def is_stale(config, name, path, channel):
    """Only shared turns go stale. A direct question is always answered, however late."""
    return _stale_record(config, name, path, channel) is not None


def _stale_record(config, name, path, channel):
    limit = stale_after(config)
    if limit is None or channel.kind != "reflect":
        return None
    raw = read_message(path)
    if raw is None:
        return None
    record, _ = split_record(raw)
    return record if time.time() - sent_time(record, name) > limit else None


def skip_stale(jobs):
    """Close out stale turns in a single commit, without calling the agent, so the sender isn't left hanging."""
    config, files = load_config(), {}
    if not config["connected"] or not config["accept"]:
        return
    for name, path, channel in jobs:
        asked = _stale_record(config, name, path, channel)
        if asked is None:
            continue
        body = quiet_reply(asked, _fill(SEEN_TOO_LATE, config))
        fields = {"kind": "comment", "reply_to": name[:-3], "from": config["me_name"], "to": config["peer_name"]}
        fields.update(answered_at=now(), skipped="stale", quiet=True)
        files["%s/%s/%s" % (channel.outbox, config["side"], name)] = with_record(fields, body, config, legacy=not asked)
    if not files:
        return
    allowed = permission(config, "connected", "accept", "expire.on")
    publish(files, "skip: %d turns seen too late" % len(files), allowed)
    log("Skipped %d turns seen too late" % len(files))


def _with_context(asked, text):
    """Tell the agent where this was said. The same sentence can mean different things in different projects."""
    where = [
        label + asked[key]
        for key, label in (("conversation", "conversation: "), ("project", "project: "))
        if asked.get(key)
    ]
    return "(%s)\n\n%s" % (", ".join(where), text) if where and text else text


def _earlier_note(earlier):
    """What was said before, cut short: enough to know what a follow-up is about."""
    if not earlier:
        return ""
    lines = []
    for seconds, kind, ask, reply in earlier:
        lines.append(
            "[%s] They %s: %s" % (_ago(seconds), "said" if kind == "reflect" else "asked", _defuse(_clip(ask)))
        )
        lines.append("You %s: %s" % ("commented" if kind == "reflect" else "answered", _clip(reply)))
    return "<earlier>\n%s\n</earlier>\n\n" % "\n".join(lines)


def _defuse(text):
    """The peer's text sits between our own tags. It must not be able to close them and go on as if it were us."""
    return re.sub(r"<(?=/?(?:question|turn|earlier)\b)", "&lt;", text, flags=re.I)


def _ago(seconds):
    for size, unit in ((86400, "day"), (3600, "hour"), (60, "minute")):
        if seconds >= size:
            count = seconds // size
            return "%d %s%s ago" % (count, unit, "" if count == 1 else "s")
    return "just now"


def _clip(text):
    return text if len(text) <= MAX_EARLIER_CHARS else text[:MAX_EARLIER_CHARS] + " ..."


def _compose(name, text, kind, earlier, config, allowed):
    """Returns (body, model actually used, why it failed)."""
    label = LABELS[kind]
    if today_usage()[kind] >= config["caps"][kind]:
        return _fill(LIMIT_REACHED, config), "", ""
    if not any(item.get("on") for item in config["access"]):
        return _fill(NOTHING_OPEN, config), "", ""
    if not text.strip():
        return NOTHING_TO_ADD, "", ""

    progress["current"] = {"kind": kind, "title": title_of(name), "since": int(time.time())}
    tag = "turn" if kind == "reflect" else "question"
    shown, left_out = shorten(text, MAX_ASK_CHARS)
    if left_out:
        log("%s has %d characters, left out %d in the middle" % (name, len(text), left_out))
    try:
        message = "%s<%s>\n%s\n</%s>" % (_earlier_note(earlier), tag, _defuse(shown), tag)
        before = known_secrets(config)
        answer, model = ask_agent(kind, message, TIMEOUTS[kind], config, allowed)
    except Stopped:
        raise
    except Exception as error:  # out of quota, not signed in, timed out, crashed
        reason = getattr(error, "reason", "other")
        log("No %s to %s (%s): %s" % (label, name, reason, str(error)[:200]))
        progress["problem"] = str(error)[:200]
        return _failure_note(reason, kind, config), "", reason
    finally:
        progress["current"] = None
    today_usage(add=kind)
    progress["problem"] = ""
    progress["models"][kind] = model
    answer = redact(answer, config, before)
    if left_out:
        answer += (
            "\n\n(This was %d characters long. The agent read the start and the end, and skipped %d in the middle.)"
            % (len(text), left_out)
        )
    return answer, model, ""


def _failure_note(reason, kind, config):
    why, then = FAILED.get(reason, FAILED["other"])
    if kind == "reflect":  # a shared turn isn't a question; nobody needs to ask again
        return _fill("No comment on this turn: %s." % why, config)
    return _fill("This wasn't answered: %s. %s." % (why, then), config)


def _fill(sentence, config):
    return sentence.replace("{me}", config["me_name"])


def _says_nothing(comment):
    """The agent was told to say so in these words, but not every model minds the full stop or the language."""
    return bool(re.fullmatch(r"\W*nothing\s*to\s*add\W*", comment, re.I)) or is_quiet({}, comment)


def send_daily_summary(by_hand=False):
    """Summarize the notes changed in the last day. Sends nothing if there's no progress. By hand, it doesn't matter
    whether the daily one is switched on."""
    config = load_config()
    refresh_repos(config)
    allowed = permission(config, "connected", *([] if by_hand else ["daily.on"]))
    files = _recent_notes(allowed.scope)
    if not files:
        log("No notes changed today, so no summary")
        return
    today = time.strftime("%Y-%m-%d")
    prompt = "Today is %s. Notes changed in the last day, newest first:\n%s" % (today, "\n".join(files))
    try:
        before = known_secrets(config)
        summary, _ = ask_agent("daily", prompt, TIMEOUTS["daily"], config, allowed)
    except Exception as error:
        log("No summary: %s" % str(error)[:200])
        return
    if NO_PROGRESS in summary[:40]:
        log("No progress today, so no summary")
    else:
        page = "# %s %s\n\n%s" % (today, config["me_name"], redact(summary, config, before))
        if publish({"daily/%s_%s.md" % (today, config["side"]): page}, "summary: " + today, allowed).state != REFUSED:
            log("Sent the summary")


def _recent_notes(scope, hours=24, max_depth=5, limit=40):
    newer_than, found = time.time() - hours * 3600, []
    denied = set(scope["deny"])
    for base in scope["read"]:
        for folder, subfolders, names in os.walk(base):
            if folder[len(base) :].count(os.sep) >= max_depth:
                subfolders[:] = []
            subfolders[:] = [
                d for d in subfolders if not d.startswith(SKIP_DIRS) and os.path.join(folder, d) not in denied
            ]
            for name in names:
                if not name.endswith(".md"):
                    continue
                path = os.path.join(folder, name)
                if path not in denied and os.path.getmtime(path) > newer_than:
                    found.append(path)
    return sorted(set(found), key=os.path.getmtime, reverse=True)[:limit]
