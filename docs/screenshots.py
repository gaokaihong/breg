"""Renders the UI with sample data: python3 docs/screenshots.py OUTPUT_DIR. Never touches real settings or
exchanges."""

import json
import os
import subprocess
import sys
import tempfile
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WEB = "/Users/ann/work/web"
EFFORTS = ["low", "medium", "high", "xhigh", "max"]


def stamp(at):
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(at))


def conversation(key, minutes, kind, ask, reply, new=False, direction="out"):
    item = {"id": key, "dir": direction, "kind": kind, "title": ask, "ask": ask, "reply": reply, "quiet": False}
    at = int(time.time()) - minutes * 60
    asked = {
        "sent_at": stamp(at),
        "conversation": "Login redesign",
        "project": "web",
        "agent": "codex",
        "model": "gpt-6",
    }
    replied = {"answered_at": stamp(at + 12), "seconds": 12, "agent": "claude", "model": "claude-opus", "effort": "low"}
    return {**item, "new": new, "at": at, "ask_record": asked, "reply_record": replied}


THREADS = [
    conversation(
        "1",
        2,
        "reflect",
        "Switch sign-in to text-message codes only",
        "**Decided:** last week we agreed to keep passwords and use text messages for recovery only.\nMy view: check first whether users abroad get those messages at all.",
        True,
    ),
    conversation(
        "2",
        26,
        "answer",
        "What timeout do you use for the API?",
        "**10 seconds, with two retries.**\n- **Decided:** anything over 10 seconds counts as a failure.\n- **Not on record:** whether large uploads are an exception. Ask Bob.",
    ),
    conversation(
        "3", 95, "answer", "When does the new version ship?", "Thursday. Two tests still have to run.", direction="in"
    ),
]
STATE = {
    "at": int(time.time()),
    "version": "1.0.0",
    "link": "ok",
    "presence": {"at": int(time.time()), "on": True, "accept": True},
    "used": {"answer": 3, "reflect": 12},
    "threads": THREADS,
    "unread": 1,
    "hooks": True,
    "models": [{"id": name.lower(), "name": name, "efforts": EFFORTS} for name in ("Opus", "Sonnet", "Haiku")],
    "actual": {"answer": "claude-opus"},
    "sessions": [
        {"id": "s1", "title": "Login redesign", "cwd": WEB, "place": WEB, "at": int(time.time()) - 240},
        {"id": "s2", "title": "Clean up test data", "cwd": WEB, "place": WEB, "at": int(time.time()) - 1700},
    ],
    "access": {
        WEB: {
            "exists": True,
            "repo": True,
            "worktrees": [{"path": "/Users/ann/trees/login", "branch": "login"}],
            "keys": [WEB + "/.env", WEB + "/deploy/staging/server.pem", "/Users/ann/trees/login/.env"],
        },
        "/Users/ann/specs": {"exists": True, "repo": False, "worktrees": []},
        "/Users/ann/.breg/repos/ann_api": {"exists": True, "repo": True, "worktrees": []},
    },
    "places": [
        {"path": "/Users/ann/work/mobile", "at": int(time.time()) - 7200, "repo": True},
        {"path": "/Users/ann/Documents/trip", "at": int(time.time()) - 190000, "repo": False},
    ],
}
CONFIG = {"me_name": "Ann", "peer_name": "Bob", "connected": True, "mode": "after", "muted": ["s2"]}
CONFIG["unlocked"] = [WEB + "/deploy/staging/server.pem"]
OPEN = {"on": True, "listen": True, "history": True}
CONFIG["access"] = [
    {**OPEN, "path": WEB},
    {**OPEN, "path": "/Users/ann/specs", "listen": False},
    {**OPEN, "path": "/Users/ann/.breg/repos/ann_api", "url": "https://github.com/ann/api", "listen": False},
    {"path": WEB + "/customers", "on": False},
]
CONFIG["answer"] = {"model": "opus", "effort": "medium"}
CONFIG["reflect"] = {"model": "opus", "effort": "low"}

with tempfile.TemporaryDirectory() as temp:
    for name, data in (("config", CONFIG), ("state", STATE)):
        with open(os.path.join(temp, name + ".json"), "w", encoding="utf-8") as file:
            json.dump(data, file, ensure_ascii=False)
    subprocess.run(["ditto", "-x", "-k", os.path.join(ROOT, "dist", "BREG.zip"), temp], check=True)
    binary = os.path.join(temp, "BREG.app", "Contents", "MacOS", "BREG")
    os.makedirs(sys.argv[1], exist_ok=True)
    subprocess.run([binary, "--snapshot", sys.argv[1]], check=True, env={**os.environ, "BREG_HOME": temp})
