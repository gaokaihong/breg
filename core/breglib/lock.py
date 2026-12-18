"""把替我回答的代理锁在开放范围里。

靠系统拦，不靠提示词自觉：范围之外的文件，代理所在的进程读不到。
Claude Code 外面套一层 macOS 沙箱；Codex 的命令本来就在它自己的沙箱里跑，再套会冲突，用它自带的权限档。
"""

import json
import os
import re
import subprocess

from breglib.config import run_path

SANDBOX = "/usr/bin/sandbox-exec"
# 家目录里以点开头的多是程序自己要用的，放行；其中存着密钥或别的项目记录的，再单独关掉
PRIVATE = [".ssh", ".aws", ".gnupg", ".kube", ".docker", ".netrc", ".config/gh", ".codex", ".breg", ".zsh_history"]
PRIVATE += [".bash_history", ".claude/projects", ".claude/history.jsonl", ".claude/file-history", ".claude/plans"]
PRIVATE += [".claude/paste-cache", ".claude/shell-snapshots", ".claude/todos", ".claude/tasks"]

# Codex 里绕得过沙箱、或者会带进别处内容的功能
CODEX_OFF = ["apps", "plugins", "memories", "computer_use", "browser_use", "browser_use_external", "in_app_browser"]
CODEX_OFF += ["view_image", "image_generation", "multi_agent", "hooks", "shell_snapshot"]
PROFILE = "breg"


def _quote(path):
    return json.dumps(path, ensure_ascii=False)


# ---------- Claude Code ----------


def claude_sandbox(scope, history, hidden, binary):
    """macOS 沙箱的规则。后写的盖过先写的。只管读内容，不管查文件名，否则连路径都走不通。"""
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
    """Claude 自己的禁读规则，是第二层。它的“禁”不能被里面再打开的一层盖过，那种情况只靠沙箱。"""
    walls = [path for path in scope["deny"] if not any(p.startswith(path + "/") for p in scope["read"])]
    return ["Read(/%s/**)" % path for path in walls] + ["Read(/%s)" % path for path in hidden]


# ---------- Codex ----------


def codex_permissions(scope, history):
    """权限档：默认什么都读不到，只放行开放的位置，不许写，不许联网。"""
    rules = {":root": "deny", ":minimal": "read"}
    rules.update({path: "read" for path in scope["read"] + history})
    rules.update({path: "deny" for path in scope["deny"]})
    table = "{%s}" % ", ".join("%s = %s" % (_quote(key), _quote(value)) for key, value in rules.items())
    options = ['default_permissions="%s"' % PROFILE, "permissions.%s.filesystem=%s" % (PROFILE, table)]
    options += ["permissions.%s.network.enabled=false" % PROFILE]
    return [part for option in options for part in ("-c", option)]


def check_codex_lock(binary, permissions, scope):
    """回答之前先试一次：范围外的读不到，范围内的读得到。没锁住就不回答。不叫模型，不花额度。"""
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
    """个人设置整个不用，免得带进额外的权限和接口；只留下“用哪家的模型、连哪里”。"""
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
