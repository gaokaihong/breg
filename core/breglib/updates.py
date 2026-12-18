"""更新。只提示有没有新版本，人点了才装：谁能推代码，不等于谁能在别人电脑上跑代码。"""

import os
import subprocess
import time

from breglib.config import HOME, run_path, write_json
from breglib.mailbox import git

SOURCE_DIR = os.path.join(HOME, "src")


def check_updates():
    """返回新版本改了什么，一条一行。"""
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
        # 安装会重启挂件和后台，所以放到独立进程里，不会把自己也停掉
        subprocess.Popen(
            ["/bin/zsh", os.path.join(SOURCE_DIR, "install.sh"), "--update"],
            stdin=subprocess.DEVNULL,
            stdout=output,
            stderr=subprocess.STDOUT,
            start_new_session=True,
        )
    return "正在安装"
