"""Config, state files and cross-process locks.

The UI writes config.json and reads state.json. The daemon works from the one and keeps the other current; the two never
talk directly. The UI leaves a note in run/ when something can't wait, and runs breg.py for what the user clicks.
"""

import copy
import fcntl
import json
import os
import threading
import time
from contextlib import suppress

HOME = os.environ.get("BREG_HOME") or os.path.expanduser("~/.breg")
CONFIG_PATH = os.path.join(HOME, "config.json")
STATE_PATH = os.path.join(HOME, "state.json")
RUN_DIR = os.path.join(HOME, "run")
UNINSTALLED = os.path.join(RUN_DIR, "uninstalled")

SECONDS_PER_UNIT = {"s": 1, "m": 60, "h": 3600, "d": 86400, "w": 604800}
MAX_LOG_BYTES = 2_000_000

DEFAULTS = {
    "side": "me",  # our folder name in the mailbox
    "peer": "peer",  # the peer's folder name
    "me_name": "Me",
    "peer_name": "Peer",
    "box": os.path.join(HOME, "box"),  # local clone of the mailbox
    "access": [],  # access scope, see access.py; empty means nothing is open
    "unlocked": [],  # files that look like keys but may be read anyway, see keyfiles.py
    "secret_files": [],  # Bearer tokens found in these files get stripped from outgoing text
    "harness": "claude",  # claude or codex
    "bin": "",  # path to the agent binary; empty means auto-detect
    "connected": True,  # master switch: off means no receiving, sending or sharing
    "accept": True,  # let the peer ask us
    "mode": "ask",  # ask: only when asked; before: as soon as I send; after: once my agent has replied
    "sessions": [],  # conversations switched on one by one, in an open folder that doesn't share the others
    "muted": [],  # conversations switched off one by one: not shared, not searchable
    "inject": True,  # feed incoming comments to our own agent too
    "talk": False,  # the line between the two owners' own agents, see talk.py; the owner switches it on
    "talk_never": [],  # words and phrases that must never be said on that line; a message that has one is refused
    "interval": {"value": 5, "unit": "s"},  # mailbox polling interval
    "expire": {"on": True, "value": 24, "unit": "h"},  # skip shared turns older than this; h, d or w
    "recall": {"on": True, "turns": 3, "value": 24, "unit": "h"},  # pick up where the last few exchanges left off
    "caps": {"answer": 40, "reflect": 80},  # daily caps on replies and comments for the peer
    "answer": {"model": "opus", "effort": "medium"},
    "reflect": {"model": "opus", "effort": "low"},
    "daily": {"on": False, "time": "19:30"},
    "update": "notify",  # off: never check; notify: check and tell; auto: check and install
    "lang": "auto",
    "size": "medium",  # UI size: small, medium or large
}


def load_config():
    """Loads the config with defaults filled in, so settings added by a new version don't break an old file."""
    saved = read_json(CONFIG_PATH, None)
    if not isinstance(saved, dict):
        # Defaults include an open connection. Never use them in place of a lost or unreadable master switch.
        raise RuntimeError("Can't read config.json. Check the settings file before reconnecting")
    config = copy.deepcopy(DEFAULTS)
    for key, value in saved.items():
        if isinstance(value, dict) and isinstance(config.get(key), dict):
            config[key].update(value)
        else:
            config[key] = value
    # A previously started hook can finish after uninstall. Preserve the saved switch for a later repair.
    if os.path.exists(UNINSTALLED):
        config["connected"] = False
    return config


def check_interval(config):
    """Polling interval in seconds, floored at 2."""
    return max(2.0, _seconds(config["interval"]))


def stale_after(config):
    """Max age in seconds for a shared turn to still get a comment, or None for no limit."""
    return _seconds(config["expire"]) if config["expire"]["on"] else None


def recall_window(config):
    """How long before a question an earlier exchange may have been and still go along with it, in seconds."""
    return _seconds(config["recall"])


def _seconds(span):
    return float(span["value"]) * SECONDS_PER_UNIT.get(span["unit"], 1)


def read_json(path, default):
    """Returns the default if the file is missing or corrupt."""
    try:
        with open(path, encoding="utf-8") as file:
            return json.load(file)
    except (OSError, ValueError):
        return default


def write_json(path, data):
    """Write to a temp file, then rename, so readers never see a partial file."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    temp_path = "%s.%d.%d" % (path, os.getpid(), threading.get_ident())
    with open(temp_path, "w", encoding="utf-8") as file:
        json.dump(data, file, ensure_ascii=False, indent=1)
    os.replace(temp_path, path)


def run_path(name):
    """Path for runtime files. These stay on this machine and never go to the mailbox."""
    os.makedirs(RUN_DIR, exist_ok=True)
    return os.path.join(RUN_DIR, name)


def log(message):
    try:
        path = run_path("breg.log")
        if os.path.exists(path) and os.path.getsize(path) > MAX_LOG_BYTES:
            os.replace(path, path + ".1")
        with open(path, "a", encoding="utf-8") as file:
            file.write("%s %s\n" % (time.strftime("%Y-%m-%d %H:%M:%S"), message))
    except OSError:
        # A failed log must not prevent revocation or startup cleanup. Keep private details out of hooks.
        with suppress(OSError):
            os.write(2, b"Couldn't write breg.log\n")


class FileLock:
    """Cross-process lock. The daemon, hooks and CLI all touch the mailbox, so they take turns here."""

    def __init__(self, name, wait=True):
        self._name = name
        self._flags = fcntl.LOCK_EX if wait else fcntl.LOCK_EX | fcntl.LOCK_NB

    def __enter__(self):
        self._file = open(run_path(self._name + ".lock"), "w")
        try:
            fcntl.flock(self._file, self._flags)
        except OSError:
            self._file.close()  # __exit__ won't run when a non-blocking lock is taken
            raise
        return self._file.fileno()  # an installer can inherit this lock across a service restart

    def __exit__(self, *_):
        self._file.close()
