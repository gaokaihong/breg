"""Locks the answering agent inside the access scope.

Enforced by the OS, not by the prompt: the agent's process simply can't read files out of scope.
Claude Code gets wrapped in the macOS sandbox. Codex already sandboxes its commands and sandboxes don't nest,
so there we use its own permission profiles.
"""

import json
import os
import re

from breglib import process
from breglib.config import run_path
from breglib.keyfiles import NAMES

SANDBOX = "/usr/bin/sandbox-exec"
# Dotfiles in $HOME are mostly tool config, so allow them, then deny the ones holding secrets or other projects'
# history
PRIVATE = [".ssh", ".aws", ".gnupg", ".kube", ".docker", ".netrc", ".config/gh", ".codex", ".breg", ".zsh_history"]
PRIVATE += [".bash_history", ".claude/projects", ".claude/history.jsonl", ".claude/file-history", ".claude/plans"]
PRIVATE += [".claude/paste-cache", ".claude/shell-snapshots", ".claude/todos", ".claude/tasks"]

# Codex features that bypass the sandbox or pull in outside content
CODEX_OFF = ["apps", "plugins", "memories", "computer_use", "browser_use", "browser_use_external", "in_app_browser"]
CODEX_OFF += ["view_image", "image_generation", "multi_agent", "hooks", "shell_snapshot"]
PROFILE = "breg"

# Work handed to a program outside the sandbox escapes both the lock and our stop button, see process.py. DNS lookups go
# through a local socket too, so that one stays. Codex's own sandbox already refuses all of these.
NO_HANDING_OFF = [
    "(deny job-creation)",  # launchctl
    "(deny lsopen)",  # open
    "(deny appleevent-send)",  # osascript telling another app what to do
    "(deny network-outbound (remote unix-socket))",  # a tmux, docker or ssh-agent that is already running
    '(allow network-outbound (literal "/private/var/run/mDNSResponder"))',
    "(deny signal)",
    "(allow signal (target same-sandbox))",
]


def _quote(path):
    return json.dumps(path, ensure_ascii=False)


def _practice_folder():
    """A folder of our own that gets the same rules as an open one, so check_lock has a key file to try."""
    folder = os.path.realpath(run_path("practice"))
    os.makedirs(folder, exist_ok=True)
    for name in ("note.txt", ".env"):
        with open(os.path.join(folder, name), "w") as file:
            file.write("practice\n")
    return folder


def check_lock(prefix, agent):
    """Preflight before every reply: what's open must be readable, what's closed must not. If the lock doesn't hold,
    don't answer. No model call, no quota.

    Only tries files of our own: macOS may keep plain commands out of a folder that the agent itself gets into.
    """
    outside, practice = run_path("lock_canary.txt"), _practice_folder()
    with open(outside, "w") as file:
        file.write("canary\n")

    def can(*command):
        return process.run([*prefix, *command], 30).returncode == 0

    if not can("/bin/cat", practice + "/note.txt"):
        raise process.Failed("lock", "%s 读不到开放的文件夹，可能版本太旧，请更新 %s" % (agent, agent))
    if can("/bin/cat", outside) or can("/bin/cat", practice + "/.env"):
        raise process.Failed("lock", "%s 没有锁在开放范围里，这一条不答" % agent)


# ---------- Claude Code ----------


def claude_sandbox(scope, history, hidden, unlocked, binary):
    """Command prefix that puts Claude Code in the macOS sandbox. The last matching rule wins. Only file contents are
    gated, not metadata, or path lookups would fail."""
    if not os.path.exists(SANDBOX):
        raise process.Failed("lock", "这台 Mac 上没有 sandbox-exec，锁不住开放范围，这一条不答")
    home = os.path.realpath(os.path.expanduser("~"))
    rules = ["(version 1)", "(allow default)"]
    rules.append('(deny file-read-data (subpath %s) (subpath "/Volumes") (subpath "/Users"))' % _quote(home))
    rules.append('(allow file-read-data (regex #"^%s/(\\.|Library/)"))' % re.escape(home).replace('"', '\\"'))
    rules.append("(allow file-read-data (subpath %s))" % _quote(os.path.dirname(os.path.realpath(binary))))
    for name in PRIVATE:
        rules.append("(deny file-read-data (subpath %s))" % _quote(os.path.join(home, name)))
    readable = scope["read"] + history + [_practice_folder()]
    walls = [(path, "allow") for path in readable] + [(path, "deny") for path in scope["deny"] + hidden]
    for path, verb in sorted(walls, key=lambda wall: len(wall[0])):
        rules.append("(%s file-read-data (subpath %s))" % (verb, _quote(path)))
    # Key files. Only in the places we opened: elsewhere a .pem is likely a root certificate the agent needs
    places = " ".join("(subpath %s)" % _quote(path) for path in readable)
    names = " ".join('(regex #"/%s$")' % _as_regex(name) for name in NAMES)
    named = "(require-all (vnode-type REGULAR-FILE) (require-any %s) (require-any %s))" % (places, names)
    rules.append("(deny file-read-data %s)" % named)
    rules += ["(allow file-read-data (literal %s))" % _quote(path) for path in unlocked]
    rules += NO_HANDING_OFF
    path = run_path("claude_%d.sb" % os.getpid())
    with open(path, "w", encoding="utf-8") as file:
        file.write("\n".join(rules) + "\n")
    return [SANDBOX, "-f", path]


def _as_regex(name):
    """A shell-style name as a sandbox regex. Those have no case-insensitive flag, so spell out both cases."""

    def spell(part):
        if part == "*":
            return "[^/]*"
        if part.isalpha():
            return "[%s%s]" % (part, part.upper())
        return "\\." if part == "." else part

    return "".join(spell(part) for part in re.findall(r"\[.*?\]|.", name))


def claude_deny_rules(scope, hidden):
    """Second layer: Claude's own deny rules. Its deny always wins, so anything reopened inside a closed place, be it
    a folder or a key file, is left to the sandbox."""
    walls = [path for path in scope["deny"] if not any(p.startswith(path + "/") for p in scope["read"])]
    files = [path for path in walls if os.path.isfile(path)] + hidden
    return ["Read(/%s/**)" % path for path in walls if path not in files] + ["Read(/%s)" % path for path in files]


# ---------- Codex ----------


def codex_permissions(scope, history, copies):
    """Permission profile: nothing is readable by default, open places are allow-listed, no writes, no network.

    In Codex a deny pattern beats any allow, however specific. Files the user let through are read from a folder of
    copies instead, which the patterns don't cover.
    """
    readable = scope["read"] + history + [_practice_folder()]
    rules = {":root": "deny", ":minimal": "read"}
    rules.update({path: "read" for path in readable + sorted({os.path.dirname(copy) for copy in copies.values()})})
    rules.update({path: "deny" for path in scope["deny"]})
    rules.update({"%s/**/{%s}" % (path, ",".join(NAMES)): "deny" for path in readable})
    table = "{%s}" % ", ".join("%s = %s" % (_quote(key), _quote(value)) for key, value in rules.items())
    options = ['default_permissions="%s"' % PROFILE, "permissions.%s.filesystem=%s" % (PROFILE, table)]
    options += ["permissions.%s.network.enabled=false" % PROFILE]
    return [part for option in options for part in ("-c", option)]


def codex_user_settings(path="~/.codex/config.toml"):
    """Drop the user's config so no extra permissions or tools leak in. Keep only which model to use and where
    to reach it."""
    try:
        with open(os.path.expanduser(path), encoding="utf-8") as file:
            lines = file.read().splitlines()
    except OSError:
        return []
    kept, section = [], ""
    for line in lines:
        header = re.match(r"\s*\[([^\[\]]+)\]\s*(#.*)?$", line)
        pair = re.match(r"\s*([\w.-]+)\s*=\s*(.+?)\s*$", line)
        if header:
            section = header.group(1).strip()
        elif line.lstrip().startswith("[["):
            section = "?"
        elif pair:
            key, value = pair.groups()
            if not section and key in ("model", "model_provider", "openai_base_url", "chatgpt_base_url"):
                kept.append("%s=%s" % (key, value))
            elif section.startswith("model_providers."):
                kept.append("%s.%s=%s" % (section, key, value))
    return [part for option in kept for part in ("-c", option)]
