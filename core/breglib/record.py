"""每条往来开头的记录：谁、什么时候、在哪个对话里、用了什么代理。

写成 Markdown 的文件头，人能直接读，程序也能解析，以后要追溯或者导进数据库都有依据。

    ---
    kind: "after"
    from: "Ann"
    sent_at: "2026-12-18T14:32:05+08:00"
    conversation: "登录页改版"
    ---

只记和内容有关的。IP、电脑名、用户名、完整路径一律不记，项目只留最后一级文件夹名。
"""

import json
import os
import re
import time

from breglib import __version__
from breglib.redact import redact

TAIL_BYTES = 400_000  # 会话记录可能有几百兆，只看末尾


def now():
    """带时区的时间，精确到秒。两个人不在一个时区，光写钟点会看错。"""
    stamp = time.strftime("%Y-%m-%dT%H:%M:%S%z")
    return stamp[:-2] + ":" + stamp[-2:]


def with_record(fields, body, config):
    """给正文加上文件头。空的项不写。"""
    fields = {**fields, "breg": __version__}
    lines = ["%s: %s" % (key, json.dumps(value, ensure_ascii=False)) for key, value in fields.items() if value]
    return redact("---\n%s\n---\n\n%s" % ("\n".join(lines), body.strip()), config)


def split_record(text):
    """拆成 (记录, 正文)。没有文件头的，记录为空。"""
    match = re.match(r"---\n(.*?)\n---\n?(.*)", text or "", flags=re.S)
    if not match:
        return {}, (text or "").strip()
    fields = {}
    for line in match.group(1).split("\n"):
        key, _, value = line.partition(": ")
        try:
            fields[key] = json.loads(value)
        except ValueError:
            fields[key] = value  # 人手改过、没加引号的也认
    return fields, match.group(2).strip()


def describe_turn(payload, harness):
    """从钩子给的内容里，取出这一轮是在哪个对话、哪个项目、用什么模型说的。"""
    tail = _transcript_tail(payload.get("transcript_path"))
    models = re.findall(r'"model":\s*"([^"<]+)"', tail)
    return {
        "conversation": conversation_title(payload, harness, tail),
        "project": os.path.basename((payload.get("cwd") or "").rstrip("/")),
        "agent": harness,
        "model": payload.get("model") or (models[-1] if models else ""),
        "session": str(payload.get("session_id") or ""),
        "turn": str(payload.get("turn_id") or payload.get("prompt_id") or ""),
    }


def conversation_title(payload, harness, tail=None):
    """对话在客户端里显示的名字。没起名的返回空串。"""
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
                    title = json.loads(line).get("thread_name") or title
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
