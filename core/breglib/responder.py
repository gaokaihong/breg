"""Replies to the peer: answers, comments and the daily summary."""

import os
import re
import time

from breglib.access import permission, reach
from breglib.agent import ask_agent
from breglib.config import FileLock, load_config, log, read_json, run_path, stale_after, write_json
from breglib.mailbox import (
    MAX_ASK_CHARS,
    NOTHING_TO_ADD,
    REFUSED,
    earlier_exchanges,
    publish,
    read_text,
    sent_time,
    shorten,
    title_of,
)
from breglib.process import Stopped
from breglib.record import now, split_record, with_record
from breglib.redact import redact

MAX_EARLIER_CHARS = 600  # per side of an earlier exchange; enough to know what was meant
TIMEOUTS = {"answer": 900, "reflect": 300, "daily": 900}
LABELS = {"answer": "答", "reflect": "评"}
NO_PROGRESS = "没有新的推进"

# What the asker sees when we couldn't reply: why, and what to do next, since nothing retries on its own. Fixed
# sentences only. The raw error stays in our log: it can carry paths and account names.
FAILED = {
    "quota": ("{me} 这边代理的额度用完了", "额度恢复以后请再问一次；急的话直接找 {me}"),
    "busy": ("{me} 这边的模型服务暂时限流", "过几分钟请再问一次"),
    "login": ("{me} 这边的代理没登录，或者登录过期了", "请告诉 {me} 重新登录，之后再问一次"),
    "timeout": ("{me} 这边的代理 {minutes} 分钟内没答完", "请把问题问小一点、具体一点，再问一次"),
    "empty": ("{me} 这边的代理没给出内容", "请再问一次；还不行就找 {me}"),
    "lock": ("{me} 这边的安全检查没过，代理没有去读文件", "请找 {me} 看一下"),
    "other": ("{me} 这边出了别的错，原因在 {me} 自己的日志里", "请过一会儿再问一次，或者直接找 {me}"),
}

# noisy directories the summary doesn't need to walk
SKIP_DIRS = (".", "node_modules", "venv", "__pycache__", "build", "dist")

# progress for the UI: what's being answered now, and which model was actually used last
progress = {"current": None, "models": {}, "problem": ""}


def today_usage(add=None):
    """How many replies and comments we've done for the peer today. Kept locally, resets at midnight."""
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
    """Reply to one item. Even a failure gets a reply, so the peer isn't left waiting."""
    kind, label, started = channel.kind, LABELS[channel.kind], time.time()
    config = load_config()
    allowed = permission(config, "connected", "accept")
    asked, text = split_record(read_text(path))
    earlier = earlier_exchanges(config, name, asked, channel)
    try:
        body, model, failed = _compose(name, _with_context(asked, text), kind, earlier, config, allowed)
    except Stopped as reason:  # left unanswered: it gets a fresh run under whatever is open by then
        log("主人收回了权限（%s），没有发出：%s" % (reason, name))
        return
    fields = {
        "kind": "comment" if kind == "reflect" else "answer",
        "reply_to": name[:-3],
        "from": config["me_name"],
        "to": config["peer_name"],
        "answered_at": now(),
        "seconds": int(time.time() - started),
        "failed": failed,
    }
    if model:  # absent when the cap was hit or the run failed, since no agent answered
        choice = config["reflect" if kind == "reflect" else "answer"]
        fields.update(agent=config["harness"], model=model, effort=choice["effort"], earlier=len(earlier))
    reply_path = "%s/%s/%s" % (channel.outbox, config["side"], name)
    publish({reply_path: with_record(fields, body, config)}, "%s：%s" % (label, title_of(name)), allowed)


def is_stale(config, name, path, channel):
    """Only shared turns go stale. A direct question is always answered, however late."""
    limit = stale_after(config)
    if limit is None or channel.kind != "reflect":
        return False
    record, _ = split_record(read_text(path))
    return time.time() - sent_time(record, name) > limit


def skip_stale(jobs):
    """Close out stale turns in a single commit, without calling the agent, so the sender isn't left hanging."""
    config, files = load_config(), {}
    for name, _, channel in jobs:
        fields = {"kind": "comment", "reply_to": name[:-3], "from": config["me_name"], "to": config["peer_name"]}
        fields.update(answered_at=now(), skipped="stale")
        body = NOTHING_TO_ADD + "：隔得太久才看到，按这边的设置没有再评。"
        files["%s/%s/%s" % (channel.outbox, config["side"], name)] = with_record(fields, body, config)
    publish(files, "跳过 %d 条过期的旁听" % len(files))
    log("跳过 %d 条过期的旁听" % len(files))


def _with_context(asked, text):
    """Tell the agent where this was said. The same sentence can mean different things in different projects."""
    where = [label + asked[key] for key, label in (("conversation", "对话："), ("project", "项目：")) if asked.get(key)]
    return "（%s）\n\n%s" % ("，".join(where), text) if where and text else text


def _earlier_note(earlier):
    """What was said before, cut short: the files are still there if the agent needs the details."""
    if not earlier:
        return ""
    lines = []
    for seconds, kind, ask, reply in earlier:
        lines.append("【%s】对方%s：%s" % (_ago(seconds), "说" if kind == "reflect" else "问", _defuse(_clip(ask))))
        lines.append("你%s：%s" % ("评" if kind == "reflect" else "答", _clip(reply)))
    return "<earlier>\n%s\n</earlier>\n\n" % "\n".join(lines)


def _defuse(text):
    """The peer's text sits between our own tags. It must not be able to close them and go on as if it were us."""
    return re.sub(r"<(?=/?(?:question|turn|earlier)\b)", "＜", text, flags=re.I)


def _ago(seconds):
    for size, unit in ((86400, "天"), (3600, "小时"), (60, "分钟")):
        if seconds >= size:
            return "%d %s前" % (seconds // size, unit)
    return "刚才"


def _clip(text):
    return text if len(text) <= MAX_EARLIER_CHARS else text[:MAX_EARLIER_CHARS] + "……"


def _compose(name, text, kind, earlier, config, allowed):
    """Returns (body, model actually used, why it failed)."""
    label = LABELS[kind]
    used = today_usage()[kind]
    if used >= config["caps"][kind]:
        return "今天替你%s了 %d 条，到了 %s 这边设的上限。" % (label, used, config["me_name"]), "", ""
    if not any(item.get("on") for item in config["access"]):
        return "%s 这边还没有开放任何文件夹，所以答不了。" % config["me_name"], "", ""
    if not text.strip():
        return NOTHING_TO_ADD + "。", "", ""

    progress["current"] = {"kind": kind, "title": title_of(name), "since": int(time.time())}
    tag = "turn" if kind == "reflect" else "question"
    shown, left_out = shorten(text, MAX_ASK_CHARS)
    if left_out:
        log("%s 有 %d 字，中间省略了 %d 字" % (name, len(text), left_out))
    try:
        message = "%s<%s>\n%s\n</%s>" % (_earlier_note(earlier), tag, _defuse(shown), tag)
        answer, model = ask_agent(kind, message, TIMEOUTS[kind], config, allowed)
    except Stopped:
        raise
    except Exception as error:  # out of quota, not signed in, timed out, crashed
        reason = getattr(error, "reason", "other")
        log("没%s成 %s（%s）：%s" % (label, name, reason, str(error)[:200]))
        progress["problem"] = str(error)[:200]
        return _failure_note(reason, kind, config), "", reason
    finally:
        progress["current"] = None
    today_usage(add=kind)
    progress["problem"] = ""
    progress["models"][kind] = model
    log("已%s %s（%s）" % (label, name, model))
    answer = redact(answer, config)
    if left_out:
        answer += "\n\n（这一条有 %d 字，超过 %d 字，中间省略了 %d 字没看。）" % (len(text), MAX_ASK_CHARS, left_out)
    return answer, model, ""


def _failure_note(reason, kind, config):
    why, then = FAILED.get(reason, FAILED["other"])
    words = {"me": config["me_name"], "minutes": max(1, TIMEOUTS[kind] // 60)}
    if kind == "reflect":  # a shared turn isn't a question; nobody needs to ask again
        return "这一轮没评成：%s。" % why.format(**words)
    return "这一条没答成：%s。%s。" % (why.format(**words), then.format(**words))


def send_daily_summary():
    """Summarize the notes changed in the last day. Sends nothing if there's no progress."""
    config = load_config()
    allowed = permission(config, "connected")
    files = _recent_notes(config)
    if not files:
        log("今天没有改动过的记录，不发小结")
        return
    today = time.strftime("%Y-%m-%d")
    prompt = "今天是 %s。近一天改动过的记录（新的在前）：\n%s" % (today, "\n".join(files))
    try:
        summary, _ = ask_agent("daily", prompt, TIMEOUTS["daily"], config, allowed)
    except Exception as error:
        log("小结没写成：%s" % str(error)[:200])
        return
    if NO_PROGRESS in summary[:40]:
        log("今天没有新的推进，不发小结")
    else:
        page = "# %s %s\n\n%s" % (today, config["me_name"], redact(summary, config))
        if publish({"daily/%s_%s.md" % (today, config["side"]): page}, "小结：" + today, allowed).state != REFUSED:
            log("已发小结")


def _recent_notes(config, hours=24, max_depth=5, limit=40):
    newer_than, found, scope = time.time() - hours * 3600, [], reach(config)
    for base in scope["read"]:
        for folder, subfolders, names in os.walk(base):
            if folder[len(base) :].count(os.sep) >= max_depth:
                subfolders[:] = []
            closed = [d for d in subfolders if os.path.join(folder, d) in scope["deny"]]
            subfolders[:] = [d for d in subfolders if not d.startswith(SKIP_DIRS) and d not in closed]
            for name in names:
                path = os.path.join(folder, name)
                if name.endswith(".md") and path not in scope["deny"] and os.path.getmtime(path) > newer_than:
                    found.append(path)
    return sorted(set(found), key=os.path.getmtime, reverse=True)[:limit]
