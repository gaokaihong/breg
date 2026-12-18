"""替我回对方：回答提问、给旁听评论、写每日小结。"""

import os
import time

from breglib.agent import ask_agent
from breglib.config import FileLock, load_config, log, read_json, run_path, write_json
from breglib.mailbox import NOTHING_TO_ADD, publish, read_text, title_of
from breglib.redact import redact

MAX_INPUT_CHARS = 8000
MIN_REFLECT_CHARS = 30  # 太短的话（比如“继续”）不值得评
TIMEOUTS = {"answer": 900, "reflect": 300, "daily": 900}
LABELS = {"answer": "答", "reflect": "评"}
NO_PROGRESS = "没有新的推进"

# 小结不去翻的大目录，免得每次扫半天
SKIP_DIRS = (".", "node_modules", "_env", "_models", "_写标", "mvp-test", "hermes")

# 给界面看的进展：正在回哪一条，最近一次实际用了哪个模型
progress = {"current": None, "models": {}}


def today_usage(add=None):
    """今天替对方答了、评了几条。记在本机，到第二天清零。"""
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
    """回对方的一条。没答成也要回一句，不让对方干等。"""
    kind, label, started = channel.kind, LABELS[channel.kind], time.time()
    body, model = _compose(name, read_text(path) or "", kind)
    config = load_config()
    if not config["connected"]:
        log("中途断开，没有发出：%s" % name)
        return
    seconds = int(time.time() - started)
    header = "> %s｜%s｜%s｜%d 秒" % (config["me_name"], time.strftime("%Y-%m-%d %H:%M %z"), model or "-", seconds)
    reply_path = "%s/%s/%s" % (channel.outbox, config["side"], name)
    publish({reply_path: header + "\n\n" + body}, "%s：%s" % (label, title_of(name)))


def _compose(name, text, kind):
    """返回 (正文, 实际用的模型)。"""
    config, label = load_config(), LABELS[kind]
    used = today_usage()[kind]
    if used >= config["caps"][kind]:
        return "今天替你%s了 %d 条，到了 %s 这边设的上限。" % (label, used, config["me_name"]), ""
    if len(text) < (MIN_REFLECT_CHARS if kind == "reflect" else 1):
        return NOTHING_TO_ADD + "。", ""

    progress["current"] = {"kind": kind, "title": title_of(name), "since": int(time.time())}
    tag = "turn" if kind == "reflect" else "question"
    try:
        answer, model = ask_agent(kind, "<%s>\n%s\n</%s>" % (tag, text[:MAX_INPUT_CHARS], tag), TIMEOUTS[kind])
    except Exception as error:  # 代理可能超时、没登录、没额度，原因记日志
        log("没%s成 %s：%s" % (label, name, str(error)[:200]))
        return "这一条没%s成，已记下转 %s。" % (label, config["me_name"]), ""
    finally:
        progress["current"] = None
    today_usage(add=kind)
    progress["models"][kind] = model
    log("已%s %s（%s）" % (label, name, model))
    return redact(answer, config), model


def send_daily_summary():
    """把近一天改动过的记录写成一页小结。没有新推进就不发。"""
    config = load_config()
    files = _recent_notes(config)
    if not files:
        log("今天没有改动过的记录，不发小结")
        return
    today = time.strftime("%Y-%m-%d")
    prompt = "今天是 %s。近一天改动过的记录（新的在前）：\n%s" % (today, "\n".join(files))
    try:
        summary, _ = ask_agent("daily", prompt, TIMEOUTS["daily"])
    except Exception as error:
        log("小结没写成：%s" % str(error)[:200])
        return
    if NO_PROGRESS in summary[:40]:
        log("今天没有新的推进，不发小结")
    elif load_config()["connected"]:
        page = "# %s %s\n\n%s" % (today, config["me_name"], redact(summary, config))
        publish({"daily/%s_%s.md" % (today, config["side"]): page}, "小结：" + today)
        log("已发小结")


def _recent_notes(config, hours=24, max_depth=5, limit=40):
    newer_than, found = time.time() - hours * 3600, []
    for base in config["add_dirs"] + [config["workdir"]]:
        base = os.path.expanduser(base)
        for folder, subfolders, names in os.walk(base):
            if folder[len(base) :].count(os.sep) >= max_depth:
                subfolders[:] = []
            subfolders[:] = [d for d in subfolders if not d.startswith(SKIP_DIRS)]
            for name in names:
                path = os.path.join(folder, name)
                if name.endswith(".md") and os.path.getmtime(path) > newer_than:
                    found.append(path)
    return sorted(set(found), key=os.path.getmtime, reverse=True)[:limit]
