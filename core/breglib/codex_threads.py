"""Past Codex conversations.

Codex stores every project's conversations together, and compresses old ones, so there's no folder to allow-list.
Instead we go through the official API (codex app-server), export only what's in scope as plain text, and keep it
per folder under ~/.breg/history. Just the user's messages and the agent's replies, no intermediate steps.
"""

import glob
import hashlib
import json
import os
import re
import subprocess
import threading
import time

from breglib import process
from breglib.access import allows, claude_slug, find_item
from breglib.config import HOME, read_json, run_path, write_json
from breglib.lock import agent_path

HISTORY_DIR = os.path.join(os.path.realpath(HOME), "history")
MAX_THREADS = 200
SYNC_SECONDS = 45
MAX_MESSAGE_CHARS = 6000


class AppServer:
    """Minimal codex app-server client: one JSON object per line, responses matched by id."""

    def __init__(self, binary, seconds, options=()):
        self._count = 0
        pipe, quiet = subprocess.PIPE, subprocess.DEVNULL
        command, env = [binary, "app-server", *options], {**os.environ, "PATH": agent_path(binary)}
        self._process = process.start(command, stdin=pipe, stdout=pipe, stderr=quiet, text=True, env=env)
        self._timer = threading.Timer(seconds, process.stop, [self._process])  # so a hang can't block us forever
        self._timer.daemon = True

    def __enter__(self):
        try:
            self._timer.start()
            self.call("initialize", clientInfo={"name": "breg", "version": "1"})
            self._write({"method": "initialized"})
            return self
        except BaseException:
            # A failed __enter__ gets no automatic __exit__. Don't leave the helper until its timer fires.
            self.__exit__()
            raise

    def __exit__(self, *_):
        self._timer.cancel()
        process.stop(self._process)

    def _write(self, message):
        self._process.stdin.write(json.dumps(message) + "\n")
        self._process.stdin.flush()

    def call(self, method, **params):
        self._count += 1
        self._write({"id": self._count, "method": method, "params": params})
        for line in self._process.stdout:
            message = json.loads(line)
            if message.get("id") == self._count and "method" not in message:
                if "error" in message:
                    raise RuntimeError("Codex: %s" % str(message["error"])[:160])
                return message["result"]
        raise RuntimeError("Codex didn't respond")


def installed_skills(binary, folder, options=()):
    """The skills Codex knows of in this folder: {path: is it on}. The user's own ones are always among them."""
    with AppServer(binary, SYNC_SECONDS, options) as server:
        found = server.call("skills/list", cwds=[folder])["data"]
    return {skill["path"]: skill["enabled"] for place in found for skill in place["skills"]}


def recent_threads(server):
    """Recent conversations, newest first. Interactive ones only, no automated runs."""
    found, cursor = [], None
    while len(found) < MAX_THREADS:
        page = server.call("thread/list", limit=100, **({"cursor": cursor} if cursor else {}))
        found += page["data"]
        cursor = page.get("nextCursor")
        if not cursor:
            break
    return [thread for thread in found if thread.get("cwd")][:MAX_THREADS]


def sync_history(config, scope, binary):
    """Export in-scope conversations that changed since last time. Returns the folders readable for this reply.

    Every other export is thrown out: muted since, its place closed, gone from Codex's list. The lock goes by folder, so
    a file that stayed behind would still be readable.
    """
    index_path = run_path("codex_history.json")
    index, deadline = read_json(index_path, {}), time.time() + SYNC_SECONDS - 5
    # A matching updatedAt from an older export can still include intermediate commentary.
    if not index.get("_answers_only"):
        index = {}
    exports = {}
    with AppServer(binary, SYNC_SECONDS) as server:
        for thread in recent_threads(server):
            name, place = thread["id"], thread["cwd"]
            item = find_item(config, place)
            is_open = item and item.get("on") and item.get("history") and allows(scope, place)
            if name in config["muted"] or not is_open:
                continue
            path = os.path.join(HISTORY_DIR, _folder_name(place), name + ".md")
            is_current = index.get(name) == thread["updatedAt"] and os.path.exists(path)
            if not is_current and time.time() < deadline:
                full = server.call("thread/read", threadId=name, includeTurns=True)["thread"]
                os.makedirs(os.path.dirname(path), exist_ok=True)
                with open(path, "w", encoding="utf-8") as file:
                    file.write(_as_text(full))
                index[name] = thread["updatedAt"]
            if name in index:  # timed out before converting this one? Keep it out of the readable folder
                exports[path] = name
    for path in glob.glob(glob.escape(HISTORY_DIR) + "/*/*.md"):
        if path not in exports:
            os.remove(path)
    write_json(index_path, {"_answers_only": True, **{name: index[name] for name in exports.values()}})
    return sorted({os.path.dirname(path) for path in exports if os.path.exists(path)})


def thread_started_in(transcript):
    """The folder a Codex conversation was started in, or None if it doesn't say. The first line describes the whole
    thread. Later lines name the folder of the moment."""
    try:
        with open(transcript, encoding="utf-8") as file:
            first = json.loads(file.readline())
        return first["payload"]["cwd"] or None if first["type"] == "session_meta" else None
    except (OSError, ValueError, KeyError, TypeError):
        return None


def _folder_name(place):
    """Readable, and unlike claude_slug by itself never the same for two places."""
    return "%s-%s" % (claude_slug(place), hashlib.sha256(place.encode()).hexdigest()[:8])


def _as_text(thread):
    title = thread.get("name") or re.sub(r"\s+", " ", thread.get("preview") or "")[:60] or "Untitled"
    day = time.strftime("%Y-%m-%d %H:%M", time.localtime(thread.get("createdAt", 0)))
    lines = ["# " + title, "", "Started %s in %s" % (day, thread["cwd"])]
    for turn in thread.get("turns", []):
        for item in turn.get("items", []):
            if item["type"] == "userMessage":
                parts = item.get("content") or []
                text = "\n".join(part.get("text", "") for part in parts if isinstance(part, dict))
                lines += ["", "## User", "", text[:MAX_MESSAGE_CHARS]]
            # Partial and final answers are both reply text. Older clients did not set a phase.
            elif item["type"] == "agentMessage" and item.get("text") and item.get("phase") != "commentary":
                lines += ["", "## Agent", "", item["text"][:MAX_MESSAGE_CHARS]]
    return "\n".join(lines) + "\n"
