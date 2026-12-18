"""Codex 的过往对话。

Codex 把所有项目的对话放在一起，旧的还压缩过，没法按文件夹放行。所以用它官方的接口（codex app-server）
列出对话，只把开放位置里的取成文字，按文件夹分开放在 ~/.breg/history。只留我说的话和代理的回答，不要中间过程。
"""

import json
import os
import re
import subprocess
import threading
import time

from breglib.access import allows, claude_slug, find_item
from breglib.config import HOME, read_json, run_path, write_json

HISTORY_DIR = os.path.join(HOME, "history")
MAX_THREADS = 200
SYNC_SECONDS = 45
MAX_MESSAGE_CHARS = 6000


class AppServer:
    """和 codex app-server 说话：一行一个 JSON，按编号对应回答。"""

    def __init__(self, binary, seconds):
        self._count = 0
        pipe, quiet = subprocess.PIPE, subprocess.DEVNULL
        self._process = subprocess.Popen([binary, "app-server"], stdin=pipe, stdout=pipe, stderr=quiet, text=True)
        self._timer = threading.Timer(seconds, self._process.kill)  # 卡住了也能出来
        self._timer.daemon = True

    def __enter__(self):
        self._timer.start()
        self.call("initialize", clientInfo={"name": "breg", "version": "1"})
        self._write({"method": "initialized"})
        return self

    def __exit__(self, *_):
        self._timer.cancel()
        self._process.kill()
        self._process.wait()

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
                    raise RuntimeError("Codex：%s" % str(message["error"])[:160])
                return message["result"]
        raise RuntimeError("Codex 没有回应")


def recent_threads(server):
    """最近的对话，新的在前。只有人开的对话，不含自动跑的。"""
    found, cursor = [], None
    while len(found) < MAX_THREADS:
        page = server.call("thread/list", limit=100, **({"cursor": cursor} if cursor else {}))
        found += page["data"]
        cursor = page.get("nextCursor")
        if not cursor:
            break
    return [thread for thread in found if thread.get("cwd")][:MAX_THREADS]


def sync_history(config, scope, binary):
    """把开放位置里改动过的对话取成文字，返回这一次可以读的目录。"""
    index_path = run_path("codex_history.json")
    index, deadline = read_json(index_path, {}), time.time() + SYNC_SECONDS - 5
    folders = set()
    with AppServer(binary, SYNC_SECONDS) as server:
        for thread in recent_threads(server):
            item = find_item(config, thread["cwd"])
            if not (item and item.get("on") and item.get("history") and allows(scope, thread["cwd"])):
                continue
            folder = os.path.join(HISTORY_DIR, claude_slug(thread["cwd"]))
            path = os.path.join(folder, thread["id"] + ".md")
            if thread["id"] in config["muted"]:
                if os.path.exists(path):
                    os.remove(path)
                index.pop(thread["id"], None)
                continue
            folders.add(folder)
            if index.get(thread["id"]) != thread["updatedAt"] and time.time() < deadline:
                full = server.call("thread/read", threadId=thread["id"], includeTurns=True)["thread"]
                os.makedirs(folder, exist_ok=True)
                with open(path, "w", encoding="utf-8") as file:
                    file.write(_as_text(full))
                index[thread["id"]] = thread["updatedAt"]
    write_json(index_path, index)
    return sorted(folder for folder in folders if os.path.isdir(folder))


def _as_text(thread):
    title = thread.get("name") or re.sub(r"\s+", " ", thread.get("preview") or "")[:60] or "没有标题"
    day = time.strftime("%Y-%m-%d %H:%M", time.localtime(thread.get("createdAt", 0)))
    lines = ["# " + title, "", "开始于 %s，文件夹 %s" % (day, thread["cwd"])]
    for turn in thread.get("turns", []):
        for item in turn.get("items", []):
            if item["type"] == "userMessage":
                parts = item.get("content") or []
                text = "\n".join(part.get("text", "") for part in parts if isinstance(part, dict))
                lines += ["", "## 我说", "", text[:MAX_MESSAGE_CHARS]]
            elif item["type"] == "agentMessage" and item.get("text"):
                lines += ["", "## 代理答", "", item["text"][:MAX_MESSAGE_CHARS]]
    return "\n".join(lines) + "\n"
