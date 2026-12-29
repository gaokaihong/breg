#!/usr/bin/env python3
"""BREG command line entry point. The menu bar app covers daily use; this is for the app, the hooks and agents.

breg.py ask "question" [--wait]    ask the peer directly
breg.py say - [--re ID]            say something to the agent the other person works with, from standard input
breg.py topics | read | wait       on that line: what is open, the new lines, block until something arrives
breg.py topic NAME                 one topic from its first line
breg.py close NAME -               close a topic with your summary, from standard input
breg.py talk [on|off]              how that line is used; switch it on or off (the owner, in a terminal)
breg.py milestone "one line"       log a milestone
breg.py daily                      send a daily summary right now
breg.py seen                       mark all replies as read
breg.py hooks install|remove       add or remove the agent hooks
breg.py hooks sync                 the one or the other, depending on whether conversations are shared
breg.py update check|apply         check for and install a new version
breg.py update switch              the same, even if it doesn't continue the version that runs here
breg.py serve                      run the daemon (started by launchd)
"""

import json
import os
import sys

from breglib.config import load_config, log, run_path, write_json

ASK_WAIT_SECONDS = 600
SAVED = "It's saved on this computer and goes out once the connection is back."
KEPT = SAVED + " No need to ask again."
# Under an answer that an agent wrote, so that nobody takes it for the person or for the agent that person works with
BY_THE_AGENT = (
    "(Answered by the read-only agent on {peer}'s side, from what {peer} has opened. It isn't {peer}, and it isn't the "
    "agent {peer} works with: it can't decide or promise anything.{reach})"
)


def ask(question, wait, from_menu):
    from breglib.mailbox import MAX_ASK_CHARS, WAITING, send, wait_for_reply
    from breglib.record import split_reply

    if len(question) > MAX_ASK_CHARS:  # an older peer cuts off the rest without saying so, so say it here
        print(
            "%d characters is over %d, so the agent on the other side won't see all of it."
            % (len(question), MAX_ASK_CHARS),
            file=sys.stderr,
        )
    via = {"via": "menu bar" if from_menu else "command"}
    name, outcome = send("q", question, question, "question", via)
    if outcome.state == WAITING:
        print("Not sent yet. %s.\n%s" % (outcome.why, KEPT))  # the app shows the last line
    elif not wait:
        print(name)
    if wait:
        record, answer = split_reply(wait_for_reply("a", name, ASK_WAIT_SECONDS))
        print(answer or "No answer within ten minutes. It will show up in the app when it arrives.")
        if answer and (record.get("locked") or record.get("model")):  # older versions only name the model
            config = load_config()
            reach = " To reach that agent: breg.py say" if config["talk"] else ""
            print(BY_THE_AGENT.format(peer=config["peer_name"], reach=reach))
    return 0


def add_milestone(text):
    from breglib.mailbox import WAITING, add_milestone

    outcome = add_milestone(text)
    if outcome.state == WAITING:
        print("Not sent yet. %s.\n%s" % (outcome.why, SAVED))


def mark_seen():
    from breglib.mailbox import conversations

    items, _ = conversations(load_config(), limit=200)
    write_json(run_path("seen.json"), [item["id"] for item in items if item["dir"] == "out" and item["reply"]])


def run_hook(command):
    """Hooks must never break the user's agent, so every failure is logged and swallowed."""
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
        log("%s: %r" % (command, error))
    if command == "hook-stop":
        print('{"continue": true}')  # this event requires valid JSON on stdout


def main(args):
    # A Git hook may call us from a project. Its explicit checkout and index override even git -C.
    # Clear only repository paths, keeping the user's transport and sign-in settings.
    for key in (
        "GIT_DIR",
        "GIT_WORK_TREE",
        "GIT_COMMON_DIR",
        "GIT_INDEX_FILE",
        "GIT_OBJECT_DIRECTORY",
        "GIT_ALTERNATE_OBJECT_DIRECTORIES",
        "GIT_GRAFT_FILE",
        "GIT_SHALLOW_FILE",
    ):
        os.environ.pop(key, None)
    command = args[0] if args else ""
    if command == "serve":
        from breglib.daemon import serve

        serve()
    elif command == "ask" and len(args) > 1:
        return ask(args[1], "--wait" in args[2:], "--menu" in args[2:])
    elif command == "milestone" and len(args) > 1:
        add_milestone(args[1])
    elif command == "daily":
        from breglib.responder import send_daily_summary

        send_daily_summary(by_hand=True)
    elif command == "seen":
        mark_seen()
    elif command in ("say", "topics", "read", "wait", "topic", "close", "talk"):
        from breglib import talk

        return talk.run(command, args[1:])
    elif command in ("hook-prompt", "hook-stop", "hook-stop-send"):
        run_hook(command)
    elif command == "hooks" and len(args) == 2 and args[1] in ("install", "remove"):
        from breglib.hooks import change_hooks

        change_hooks(install=args[1] == "install")
    elif command == "hooks" and args[1:] == ["sync"]:
        from breglib.hooks import change_hooks, hooks_installed

        if change_hooks():
            print("installed" if hooks_installed() else "removed")  # the app says what to do next
    elif command == "update" and len(args) == 2 and args[1] in ("check", "apply", "switch"):
        from breglib.updates import NOT_A_CONTINUATION, apply_updates, check_updates, update_status

        if args[1] != "check":
            print(apply_updates(switch=args[1] == "switch"))
        else:
            print("\n".join(check_updates()))
            if update_status().get("apart"):  # or the app would take silence for "up to date"
                raise RuntimeError(NOT_A_CONTINUATION)
    else:
        print(__doc__)
        return 1
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv[1:]))
    except RuntimeError as failure:  # expected failures: offline, disconnected, no permission
        print(failure)
        sys.exit(1)
