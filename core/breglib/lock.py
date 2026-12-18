"""Locks the answering agent inside the access scope.

Enforced by the OS, not by the prompt: the agent's process simply can't read files out of scope.
Claude Code gets wrapped in the macOS sandbox. Codex already sandboxes its commands and sandboxes don't nest,
so there we use its own permission profiles.
"""

import json
import os
import re
import subprocess

from breglib.config import run_path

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


def _quote(path):
    return json.dumps(path, ensure_ascii=False)


# ---------- Claude Code ----------


def claude_sandbox(scope, history, hidden, binary):
    """macOS sandbox rules; the last match wins. Only file contents are gated, not metadata, or path lookups
    would fail."""
    home = os.path.realpath(os.path.expanduser("~"))
    rules = ["(version 1)", "(allow default)"]
    rules.append('(deny file-read-data (subpath %s) (subpath "/Volumes") (subpath "/Users"))' % _quote(home))
    rules.append('(allow file-read-data (regex #"^%s/(\\.|Library/)"))' % re.escape(home).replace('"', '\\"'))
    rules.append("(allow file-read-data (subpath %s))" % _quote(os.path.dirname(os.path.realpath(binary))))
    for name in PRIVATE:
        rules.append("(deny file-read-data (subpath %s))" % _quote(os.path.join(home, name)))
    walls = [(path, "allow") for path in scope["read"] + history] + [(path, "deny") for path in scope["deny"] + hidden]
    for path, verb in sorted(walls, key=lambda wall: len(wall[0])):
        rules.append("(%s file-read-data (subpath %s))" % (verb, _quote(path)))
    path = run_path("claude_%d.sb" % os.getpid())
    with open(path, "w", encoding="utf-8") as file:
        file.write("\n".join(rules) + "\n")
    return [SANDBOX, "-f", path] if os.path.exists(SANDBOX) else []


def claude_deny_rules(scope, hidden):
    """Second layer: Claude's own deny rules. Its deny always wins, so a folder reopened inside a closed one is
    left to the sandbox."""
    walls = [path for path in scope["deny"] if not any(p.startswith(path + "/") for p in scope["read"])]
    return ["Read(/%s/**)" % path for path in walls] + ["Read(/%s)" % path for path in hidden]


# ---------- Codex ----------


def codex_permissions(scope, history):
    """Permission profile: nothing is readable by default, open places are allow-listed, no writes, no network."""
    rules = {":root": "deny", ":minimal": "read"}
    rules.update({path: "read" for path in scope["read"] + history})
    rules.update({path: "deny" for path in scope["deny"]})
    table = "{%s}" % ", ".join("%s = %s" % (_quote(key), _quote(value)) for key, value in rules.items())
    options = ['default_permissions="%s"' % PROFILE, "permissions.%s.filesystem=%s" % (PROFILE, table)]
    options += ["permissions.%s.network.enabled=false" % PROFILE]
    return [part for option in options for part in ("-c", option)]


def check_codex_lock(binary, permissions, scope):
    """Preflight before every reply: out of scope must fail, in scope must work. If the lock doesn't hold, don't
    answer. No model call, no quota."""
    canary = run_path("lock_canary.txt")
    with open(canary, "w") as file:
        file.write("canary\n")

    def can(*command):
        full = [binary, "sandbox", *permissions, "-P", PROFILE, *command]
        result = subprocess.run(full, stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=30)
        return result.returncode == 0

    if not can("/bin/ls", scope["read"][0]):
        raise RuntimeError("Codex 读不到开放的文件夹，可能版本太旧，请更新 Codex")
    if can("/bin/cat", canary):
        raise RuntimeError("Codex 没有锁在开放范围里，这一条不答")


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
