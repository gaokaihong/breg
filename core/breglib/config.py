"""设置、状态文件和进程间的锁。

界面只写 config.json、只读 state.json，所有动作都由后台完成，两边不直接通信。
"""

import copy
import fcntl
import json
import os
import threading
import time

HOME = os.environ.get("BREG_HOME") or os.path.expanduser("~/.breg")
CONFIG_PATH = os.path.join(HOME, "config.json")
STATE_PATH = os.path.join(HOME, "state.json")
RUN_DIR = os.path.join(HOME, "run")

SECONDS_PER_UNIT = {"s": 1, "m": 60, "h": 3600, "d": 86400}
MAX_LOG_BYTES = 2_000_000

DEFAULTS = {
    "side": "me",  # 自己在信箱里的目录名
    "peer": "peer",  # 对方的目录名
    "me_name": "Me",
    "peer_name": "Peer",
    "box": os.path.join(HOME, "box"),  # 信箱的本机副本
    "workdir": os.path.expanduser("~"),  # 代理替我回答时在哪个目录里查
    "add_dirs": [],  # 还允许它读哪些目录
    "secret_files": [],  # 里面的 Bearer 钥匙会从发出的内容里删掉
    "harness": "claude",  # claude 或 codex
    "bin": "",  # 代理命令的路径，空着就自动找
    "connected": True,  # 总开关：断开后不收、不发、不旁听
    "accept": True,  # 允许对方问我
    "mode": "ask",  # ask 我问了才说；before 我一发话；after 等我的代理答完
    "scope": "picked",  # picked 只旁听点选的对话；all 全部
    "sessions": [],  # 点选了的对话
    "inject": True,  # 收到的评论也交给我的代理看
    "interval": {"value": 5, "unit": "s"},  # 多久看一次信箱
    "caps": {"answer": 40, "reflect": 80},  # 每天最多替对方答、评多少条
    "answer": {"model": "opus", "effort": "medium"},
    "reflect": {"model": "opus", "effort": "low"},
    "daily": {"on": False, "time": "19:30"},
    "lang": "auto",
    "size": "medium",  # 界面大小：small、medium、large
}


def load_config():
    """读设置。缺的项用默认值补上，这样新版本加的设置不会让旧配置出错。"""
    config = copy.deepcopy(DEFAULTS)
    for key, value in read_json(CONFIG_PATH, {}).items():
        if isinstance(value, dict) and isinstance(config.get(key), dict):
            config[key].update(value)
        else:
            config[key] = value
    return config


def check_interval(config):
    """多久看一次信箱，换算成秒。最短 2 秒。"""
    interval = config["interval"]
    return max(2.0, float(interval["value"]) * SECONDS_PER_UNIT.get(interval["unit"], 1))


def read_json(path, default):
    """读不到或读坏了都返回默认值。"""
    try:
        with open(path, encoding="utf-8") as file:
            return json.load(file)
    except (OSError, ValueError):
        return default


def write_json(path, data):
    """先写临时文件再改名，读的一方不会读到半截。"""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    temp_path = "%s.%d.%d" % (path, os.getpid(), threading.get_ident())
    with open(temp_path, "w", encoding="utf-8") as file:
        json.dump(data, file, ensure_ascii=False, indent=1)
    os.replace(temp_path, path)


def run_path(name):
    """运行时文件的路径。这些文件只在本机，不进信箱。"""
    os.makedirs(RUN_DIR, exist_ok=True)
    return os.path.join(RUN_DIR, name)


def log(message):
    path = run_path("breg.log")
    if os.path.exists(path) and os.path.getsize(path) > MAX_LOG_BYTES:
        os.replace(path, path + ".1")
    with open(path, "a", encoding="utf-8") as file:
        file.write("%s %s\n" % (time.strftime("%Y-%m-%d %H:%M:%S"), message))


class FileLock:
    """进程之间的锁。后台、钩子、命令行会同时动信箱，靠它排队。"""

    def __init__(self, name, wait=True):
        self._name = name
        self._flags = fcntl.LOCK_EX if wait else fcntl.LOCK_EX | fcntl.LOCK_NB

    def __enter__(self):
        self._file = open(run_path(self._name + ".lock"), "w")
        fcntl.flock(self._file, self._flags)  # 不等的锁拿不到会抛 OSError
        return self

    def __exit__(self, *_):
        self._file.close()
