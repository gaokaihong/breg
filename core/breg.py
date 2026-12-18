#!/usr/bin/env python3
"""BREG 命令行入口。平时用菜单栏挂件就够，这里是给挂件、钩子和代理调用的。

breg.py ask "问题" [--wait]        点名问对方一句
breg.py milestone "一句话"         记一条里程碑
breg.py daily                      现在就发一页小结
breg.py seen                       把收到的回复都标成看过
breg.py hooks install|remove       装、卸旁听用的钩子
breg.py update check|apply         看有没有新版本、安装
breg.py serve                      常驻后台（由系统自启）
"""

import json
import os
import sys
import time

from breglib.config import load_config, log, run_path, write_json
from breglib.redact import redact

ASK_WAIT_SECONDS = 600


def ask(question, wait, from_menu):
    from breglib.mailbox import send, wait_for_reply
    from breglib.record import split_record

    via = {"via": "menu bar"} if from_menu else {"via": "command"}
    name = send("q", question, question, "question", via)
    if not wait:
        print(name)
        return 0
    _, answer = split_record(wait_for_reply("a", name, ASK_WAIT_SECONDS))
    print(answer or "十分钟内没等到，到了会出现在挂件里。")
    return 0


def add_milestone(text):
    from breglib.mailbox import publish, pull, read_text

    pull()
    config = load_config()
    rows = (
        read_text(os.path.join(config["box"], "milestones.md"))
        or "# 里程碑\n\n| 日期 | 哪一侧 | 里程碑 |\n|---|---|---|"
    )
    line = redact(text, config).replace("|", "／").replace("\n", " ")
    row = "| %s | %s | %s |" % (time.strftime("%Y-%m-%d"), config["side"], line)
    publish({"milestones.md": rows + "\n" + row}, "里程碑：" + line[:40])


def mark_seen():
    from breglib.mailbox import conversations

    items, _ = conversations(load_config(), limit=200)
    write_json(run_path("seen.json"), [item["id"] for item in items if item["dir"] == "out" and item["reply"]])


def run_hook(command):
    """钩子出什么问题都不能影响用户的代理，只记日志。"""
    from breglib import hooks

    raw = sys.stdin.read()
    try:
        if command == "hook-stop":
            hooks.run_detached(raw)
        elif command == "hook-stop-send":
            hooks.on_stop(json.loads(raw))
        else:
            comments = hooks.on_prompt(json.loads(raw))
            if comments:
                print(hooks.context_output(comments, load_config()["peer_name"]))
    except Exception as error:
        log("%s：%r" % (command, error))
    if command == "hook-stop":
        print('{"continue": true}')  # 这个事件要求输出合法的 JSON


def main(args):
    command = args[0] if args else ""
    if command == "serve":
        from breglib.daemon import serve

        serve()
    elif command == "ask" and len(args) > 1:
        return ask(args[1], "--wait" in args, "--menu" in args)
    elif command == "milestone" and len(args) > 1:
        add_milestone(args[1])
    elif command == "daily":
        from breglib.responder import send_daily_summary

        send_daily_summary()
    elif command == "seen":
        mark_seen()
    elif command.startswith("hook-"):
        run_hook(command)
    elif command == "hooks" and len(args) > 1:
        from breglib.hooks import change_hooks

        change_hooks(install=args[1] == "install")
    elif command == "update" and len(args) > 1:
        from breglib.updates import apply_updates, check_updates

        print("\n".join(check_updates()) if args[1] == "check" else apply_updates())
    else:
        print(__doc__)
        return 1
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv[1:]))
    except RuntimeError as failure:  # 预料之中的失败：断网、断开、没权限
        print(failure)
        sys.exit(1)
