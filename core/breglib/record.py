"""The header on every exchange: who, when, in which conversation, with which agent.

It's Markdown front matter: readable for people, parseable for tools, ready to trace back or load into a database.

    ---
    kind: "after"
    from: "Ann"
    sent_at: "2026-12-18T14:32:05+08:00"
    conversation: "Login page redesign"
    ---

Only content-related fields. No IP, hostname, username or full path; a project is just its folder name.
"""

import json
import os
import re
import time
from datetime import datetime

from breglib import __version__
from breglib.redact import redact

TAIL_BYTES = 400_000  # transcripts can run to hundreds of MB, so only read the tail


def now():
    """Local time with UTC offset. The two sides may be in different time zones, so wall-clock time alone is
    ambiguous."""
    stamp = time.strftime("%Y-%m-%dT%H:%M:%S%z")
    return stamp[:-2] + ":" + stamp[-2:]


def with_record(fields, body, config, *, legacy=False):
    """Prepend the header. Empty fields are dropped."""
    if legacy:
        # A headerless turn came from 1.0 or 1.1. Those peers strip only this line before testing for silence.
        header = "> %s\uff5c%s\uff5c%s\uff5c%d \u79d2" % (
            fields["from"],
            time.strftime("%Y-%m-%d %H:%M %z"),
            fields.get("model", "-"),
            fields.get("seconds", 0),
        )
        return redact(header + "\n\n" + body.strip(), config)
    fields = {**fields, "breg": __version__}
    lines = ["%s: %s" % (key, json.dumps(value, ensure_ascii=False)) for key, value in fields.items() if value]
    return redact("---\n%s\n---\n\n%s" % ("\n".join(lines), body.strip()), config)


def split_record(text):
    """Split into (record, body). No header means an empty record."""
    match = re.match(r"---\n(.*?)\n---\n?(.*)", text or "", flags=re.S)
    if not match:
        return {}, (text or "").strip()
    fields = {}
    for line in match.group(1).split("\n"):
        key, _, value = line.partition(": ")
        try:
            fields[key] = json.loads(value)
        except (ValueError, RecursionError):  # the second for brackets nested a hundred thousand deep
            fields[key] = value  # accept unquoted values from manual edits
    return fields, match.group(2).strip()


def split_reply(text):
    """Only old replies have a quoted header. A question can quote the very same line as ordinary text."""
    if text and text.startswith("> "):
        line, _, body = text[2:].partition("\n\n")
        match = re.fullmatch(r"([^\uff5c\n]*)\uff5c([^\uff5c\n]+)\uff5c([^\uff5c\n]+)\uff5c(\d{1,12}) \u79d2", line)
        if match and body:
            name, date, model, seconds = match.groups()
            try:
                when = datetime.strptime(date, "%Y-%m-%d %H:%M %z")
            except ValueError:
                return {}, text.strip()
            fields = {"from": name, "answered_at": when.isoformat(), "seconds": int(seconds)}
            if model != "-":  # a limit, an empty turn or a failed run
                fields["model"] = model
            return fields, body.strip()
    return split_record(text)


def describe_turn(payload, harness):
    """From the hook payload, work out which conversation, project and model this turn belongs to."""
    model = payload.get("model")
    tail = None
    if not model:
        tail = _transcript_tail(payload.get("transcript_path"))
        models = re.findall(r'"model":\s*"([^"<]+)"', tail)
        model = models[-1] if models else ""
    return {
        "conversation": conversation_title(payload, harness, tail),
        "project": os.path.basename((payload.get("cwd") or "").rstrip("/")),
        "agent": harness,
        "model": model,
        "session": str(payload.get("session_id") or ""),
        "turn": str(payload.get("turn_id") or payload.get("prompt_id") or ""),
    }


def was_automatic(payload, prompt):
    """Whether this prompt came from a schedule or another session. It reads like the user's own words, but Claude
    Code marks the source in the transcript."""
    start = json.dumps(prompt[:40], ensure_ascii=False)[1:-1]
    for line in reversed(_transcript_tail(payload.get("transcript_path")).splitlines()):
        if start in line:
            source = re.search(r'"promptSource":\s*"(\w+)"', line)
            if source:
                return source.group(1) == "system"
    return False


def conversation_title(payload, harness, tail=None):
    """The conversation title as shown in the client, or an empty string if it has none."""
    session = str(payload.get("session_id") or "")
    if harness == "codex":
        return _codex_title(session)
    tail = _transcript_tail(payload.get("transcript_path")) if tail is None else tail
    titles = re.findall(r'"(?:customTitle|aiTitle)":\s*("(?:[^"\\]|\\.)*")', tail)
    return json.loads(titles[-1]) if titles else ""


def _codex_title(session):
    title = ""
    try:
        with open(os.path.expanduser("~/.codex/session_index.jsonl"), encoding="utf-8") as file:
            for line in file:
                if session and session in line:
                    # An unrelated title can quote the session ID. Only the record's own ID counts.
                    row = json.loads(line)
                    if isinstance(row, dict) and row.get("id") == session:
                        title = row.get("thread_name") or title
    except (OSError, ValueError):
        pass
    return title


def _transcript_tail(path):
    if not path:
        return ""
    try:
        with open(os.path.expanduser(path), "rb") as file:
            file.seek(max(0, os.path.getsize(path) - TAIL_BYTES))
            return file.read().decode("utf-8", errors="ignore")
    except OSError:
        return ""
