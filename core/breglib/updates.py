"""Updates. We only notify; a human clicks install. Push access to the repo must never mean code execution on
someone's Mac."""

import os
import subprocess
import time

from breglib.config import HOME, run_path, write_json
from breglib.mailbox import git

SOURCE_DIR = os.path.join(HOME, "src")


def check_updates():
    """What's new, one line per commit."""
    if not os.path.isdir(os.path.join(SOURCE_DIR, ".git")):
        return []
    git("fetch", "-q", "origin", cwd=SOURCE_DIR)
    news = git("log", "--format=%s", "HEAD..origin/main", cwd=SOURCE_DIR).stdout.splitlines()
    write_json(run_path("update.json"), {"news": news, "at": int(time.time())})
    return news


def apply_updates():
    if not check_updates():
        return "已经是最新"
    if git("merge", "--ff-only", "origin/main", cwd=SOURCE_DIR, check=False).returncode != 0:
        return "本机改过源码，没有自动合并"
    write_json(run_path("update.json"), {"news": []})
    with open(run_path("update.log"), "w") as output:
        # The installer restarts the app and the daemon, so run it detached or it would kill itself
        subprocess.Popen(
            ["/bin/zsh", os.path.join(SOURCE_DIR, "install.sh"), "--update"],
            stdin=subprocess.DEVNULL,
            stdout=output,
            stderr=subprocess.STDOUT,
            start_new_session=True,
        )
    return "正在安装"
