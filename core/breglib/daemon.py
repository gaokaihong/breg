"""常驻：按设定的频率看信箱，替我回对方，每秒把状态写给界面。"""

import os
import threading
import time

from breglib import __version__
from breglib.access import migrate, real, refresh_repos
from breglib.agent import available_models, find_binary
from breglib.config import STATE_PATH, FileLock, check_interval, load_config, log, read_json, run_path, write_json
from breglib.hooks import hooks_installed, recent_sessions
from breglib.mailbox import conversations, git, pull, push_presence, read_presence, remote_refs, unanswered
from breglib.places import describe_items, recent_places
from breglib.responder import progress, respond, send_daily_summary, today_usage
from breglib.updates import check_updates

PRESENCE_EVERY = 600  # 十分钟报一次在线
UPDATES_EVERY = 6 * 3600
RETRY_AFTER = 120
MAX_PER_ROUND = 3


class Daemon:
    def __init__(self):
        self.link = {"link": "connecting", "error": "", "checked": 0, "presence": None}
        self.last_check = 0.0
        self.last_update_check = 0.0
        self.presence_sent = (None, 0.0)  # (上次报的内容, 时间)
        self.peer_presence_sha = None
        self.worker = None  # 叫代理要几十秒，放在线程里，界面照常刷新
        self.retry_at = {}
        self.places = []  # 界面里“最近用过”的那些文件夹
        self.chores = {}  # 在后台慢慢做的杂事，同一件不重复起

    def run(self):
        log("后台启动 %s" % __version__)
        migrate()
        self._list_places(load_config())
        while True:
            try:
                self.step(load_config())
            except Exception as error:  # 常驻程序不能因为一次意外就停
                log("循环出错：%r" % error)
            time.sleep(1)

    def step(self, config):
        if config["connected"]:
            if self._is_due(config):
                self._check_mailbox(config)
            if self.link["link"] == "ok" and not self._is_busy():
                self._start_work(config)
            if time.time() - self.last_update_check > UPDATES_EVERY:
                self.last_update_check = time.time()
                threading.Thread(target=self._quietly, args=(check_updates,), daemon=True).start()
        else:
            self._stay_offline(config)
        if self._take_note("poke_places"):  # 界面打开“开放范围”时放的
            self._list_places(config)
        if any(
            item.get("url") and item.get("on") and not os.path.isdir(real(item["path"])) for item in config["access"]
        ):
            self._do_chore("repos", refresh_repos, config)
        self._write_state(config)

    # ---------- 开放范围 ----------

    def _list_places(self, config):
        def update():
            self.places = recent_places(config, find_binary(config))

        self._do_chore("places", update)

    def _do_chore(self, name, target, *args):
        """最多一分钟做一次，免得一直失败时反复重试。"""
        thread, at = self.chores.get(name, (None, 0))
        if (thread and thread.is_alive()) or time.time() - at < (60 if name == "repos" else 2):
            return
        thread = threading.Thread(target=self._quietly, args=(target, *args), daemon=True)
        self.chores[name] = (thread, time.time())
        thread.start()

    @staticmethod
    def _take_note(name):
        path = run_path(name)
        if not os.path.exists(path):
            return False
        os.remove(path)
        return True

    # ---------- 看信箱 ----------

    def _is_due(self, config):
        if self._take_note("poke"):  # 界面点“现在看”时放的
            return True
        return time.time() - self.last_check >= check_interval(config)

    def _check_mailbox(self, config):
        self.last_check = time.time()
        try:
            refs = remote_refs(config["peer"])
            if refs.get("refs/heads/main") != git("rev-parse", "HEAD").stdout.strip():
                pull()
            sha = refs.get("refs/presence/" + config["peer"])
            if sha and sha != self.peer_presence_sha:
                self.link["presence"], self.peer_presence_sha = read_presence(config["peer"]), sha
            self._report_presence(config)
            self.link.update(link="ok", error="", checked=int(time.time()))
        except RuntimeError as error:
            self.link.update(link="error", error=str(error))

    def _report_presence(self, config):
        status = (config["connected"], config["accept"])
        last_status, last_time = self.presence_sent
        if status != last_status or time.time() - last_time > PRESENCE_EVERY:
            push_presence(config)
            self.presence_sent = (status, time.time())

    def _stay_offline(self, config):
        """断开时告诉对方一声，之后不再碰网络。"""
        if self.presence_sent[0] is None or self.presence_sent[0][0]:
            self._quietly(self._report_presence, config)
            self.presence_sent = ((False, config["accept"]), time.time())
        self.peer_presence_sha, self.last_check = None, 0.0
        self.link.update(link="off", error="", presence=None)

    # ---------- 回对方 ----------

    def _is_busy(self):
        return self.worker is not None and self.worker.is_alive()

    def _start_work(self, config):
        jobs = []
        if config["accept"]:
            waiting = (job for job in unanswered(config) if self.retry_at.get(job[0], 0) < time.time())
            jobs = list(waiting)[:MAX_PER_ROUND]
        if jobs:
            self._run_in_background(self._respond_all, jobs)
        elif self._is_summary_time(config):
            today_usage(add="daily")
            self._run_in_background(self._quietly, send_daily_summary)

    def _run_in_background(self, target, *args):
        self.worker = threading.Thread(target=target, args=args, daemon=True)
        self.worker.start()

    def _respond_all(self, jobs):
        for job in jobs:
            try:
                respond(*job)
            except Exception as error:
                self.retry_at[job[0]] = time.time() + RETRY_AFTER
                log("没推上去 %s：%s" % (job[0], error))

    @staticmethod
    def _is_summary_time(config):
        daily = config["daily"]
        is_past = time.strftime("%H:%M") >= daily["time"]
        return daily["on"] and is_past and today_usage()["daily"] != time.strftime("%Y-%m-%d")

    @staticmethod
    def _quietly(target, *args):
        try:
            target(*args)
        except Exception as error:
            log("%s 没成：%s" % (target.__name__, error))

    # ---------- 写给界面 ----------

    def _write_state(self, config):
        threads, unread = conversations(config)
        usage = today_usage()
        state = {
            **self.link,
            "at": int(time.time()),
            "version": __version__,
            "working": progress["current"],
            "actual": progress["models"],
            "used": {"answer": usage["answer"], "reflect": usage["reflect"]},
            "threads": threads,
            "unread": unread,
            "models": available_models(config),
            "sessions": recent_sessions(config),
            "access": describe_items(config),
            "places": self.places,
            "problem": progress["problem"],
            "hooks": hooks_installed(),
            "update": read_json(run_path("update.json"), {}),
        }
        write_json(STATE_PATH, state)


def serve():
    try:
        with FileLock("serve", wait=False):
            Daemon().run()
    except OSError:
        print("已经有一个在跑")
