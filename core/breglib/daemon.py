"""Long-running daemon: polls the mailbox, replies to the peer, and publishes state for the UI every second."""

import os
import signal
import threading
import time

from breglib import __version__, keyfiles, outbox, process
from breglib.access import migrate, real, refresh_repos
from breglib.agent import available_models, find_binary
from breglib.config import STATE_PATH, FileLock, check_interval, load_config, log, run_path, write_json
from breglib.hooks import hooks_installed, recent_sessions
from breglib.mailbox import conversations, deliver, git, pull, push_presence, read_presence, remote_refs, unanswered
from breglib.places import describe_items, recent_places
from breglib.responder import is_stale, progress, respond, send_daily_summary, skip_stale, today_usage
from breglib.updates import apply_updates, check_updates, is_installing, update_status

PRESENCE_EVERY = 600  # presence heartbeat, 10 minutes
UPDATES_EVERY = 24 * 3600
KEYS_MAX_AGE = 600  # look for key files again when the access page opens, but not more often than this
CHORE_EVERY = {
    "repos": 60,
    "places": 2,
    "keys": 2,
    "check": UPDATES_EVERY,
    "install": 3600,
    "mailbox": 0,
    "deliver": 15,
}
ASLEEP = 10  # seconds. The loop turns once a second, so a longer gap means the machine was asleep
RETRY_AFTER = 120
MAX_PER_ROUND = 3
STILL_RUNNING = "Some programs the agent started didn't stop. Restarting this computer will stop them"


class Daemon:
    def __init__(self):
        self.link = {"link": "connecting", "error": "", "checked": 0, "presence": None}
        self.last_check = None
        self.presence_sent = (None, 0.0)  # (last status sent, when)
        self.peer_presence_sha = None
        self.worker = None  # agent runs take tens of seconds, so use a thread and keep the UI fresh
        self.retry_at = {}
        self.places = []  # "Recently used" folders for the UI
        self.chores = {}  # background chores, at most one of each at a time
        self.last_offer = None
        self.failures = {}  # {chore: what went wrong last time}

    def run(self):
        log("Daemon started, %s" % __version__)
        process.sweep_leftovers()
        signal.signal(signal.SIGTERM, self._quit)  # uninstalling or restarting: no next daemon may come to sweep
        migrate()
        self._list_places(load_config())
        self._write_state(load_config())  # before the first network call: the installer waits for this sign of life
        last_turn = time.time()
        while True:
            if time.time() - last_turn > ASLEEP:  # don't sit out the rest of the interval with yesterday's news
                self.last_check = None
                if self.link["link"] != "off":
                    self.presence_sent = (None, 0.0)
            last_turn = time.time()
            try:
                self.step(load_config())
            except Exception as error:  # one bad iteration must not kill the daemon
                log("Error in the loop: %r" % error)
            time.sleep(1)

    @staticmethod
    def _quit(*_):
        process.stop_all()
        os._exit(0)

    def step(self, config):
        if config["connected"]:
            if self._is_due(config):
                # Not in this loop: a network that hangs would freeze the UI and the switches along with it
                self._do_chore("mailbox", self._check_mailbox, config)
            if self.link["link"] == "ok" and outbox.paths():
                self._do_chore("deliver", deliver)
            if self.link["link"] == "ok" and not self._is_busy() and not is_installing():
                self._start_work(config)
            self._keep_up_to_date(config)
        else:
            self._stay_offline(config)
        is_page_open = self._take_note("poke_places")  # dropped by the UI when the access page opens
        if is_page_open:
            self._list_places(config)
        places = keyfiles.places_to_scan(config, KEYS_MAX_AGE if is_page_open else None)
        if places:
            self._do_chore("keys", keyfiles.scan, config, places)
        if config["connected"] and any(
            item.get("url") and item.get("on") and not os.path.isdir(real(item["path"])) for item in config["access"]
        ):
            self._do_chore("repos", refresh_repos, config)
        self._write_state(config)

    def _keep_up_to_date(self, config):
        if config["update"] == "off":
            return
        self._do_chore("check", check_updates)
        if config["update"] != "auto" or self._is_busy():
            return  # never restart in the middle of a reply
        news = update_status().get("news")
        if news and not is_installing():
            # A failed attempt throttles this release, not the next one that might fix it.
            if news != self.last_offer:
                self.chores.pop("install", None)
                self.last_offer = news
            self._do_chore("install", apply_updates)

    # ---------- Access scope ----------

    def _list_places(self, config):
        def update():
            self.places = recent_places(config, find_binary(config))

        self._do_chore("places", update)

    def _do_chore(self, name, target, *args):
        """Rate-limited, so a chore that keeps failing doesn't spin."""
        thread, at = self.chores.get(name, (None, 0))
        if thread and (thread.is_alive() or time.monotonic() - at < CHORE_EVERY[name]):
            return
        thread = threading.Thread(target=self._quietly, args=(target, *args), daemon=True)
        self.chores[name] = (thread, time.monotonic())
        thread.start()

    @staticmethod
    def _take_note(name):
        path = run_path(name)
        if not os.path.exists(path):
            return False
        os.remove(path)
        return True

    # ---------- Polling ----------

    def _is_due(self, config):
        if self._take_note("poke"):  # dropped by the UI on "Check now"
            return True
        # Wall time dates the mail. Elapsed time must keep moving if the user corrects the clock.
        return self.last_check is None or time.monotonic() - self.last_check >= check_interval(config)

    def _check_mailbox(self, config):
        self.last_check = time.monotonic()
        try:
            # When our copy is broken this is the first thing to fail. pull() then gets a new one
            ours = git("rev-parse", "--verify", "HEAD", check=False)
            refs = {} if ours.returncode else remote_refs(config["peer"])
            # A crash or disconnect can leave a partial or withdrawn answer without moving either commit.
            if self.link["link"] != "ok" or refs.get("refs/heads/main") != ours.stdout.strip():
                pull()
            if not load_config()["connected"]:  # a slow poll may finish after the switch was turned off
                return
            sha = refs.get("refs/presence/" + config["peer"])
            if sha and sha != self.peer_presence_sha:
                self.link["presence"], self.peer_presence_sha = read_presence(config["peer"]), sha
            self._report_presence(config)
            if load_config()["connected"]:
                self.link.update(link="ok", error="", checked=int(time.time()))
        except RuntimeError as error:
            if load_config()["connected"]:
                self.link.update(link="error", error=str(error))

    def _report_presence(self, config):
        status = (config["connected"], config["accept"])
        last_status, last_time = self.presence_sent
        if status != last_status or time.monotonic() - last_time > PRESENCE_EVERY:
            push_presence(config)
            self.presence_sent = (status, time.monotonic())

    def _stay_offline(self, config):
        """Tell the peer once that we're offline, then stay off the network."""
        self.peer_presence_sha, self.last_check = None, None
        self.link.update(link="off", error="", presence=None)
        if self.presence_sent[0] is None or self.presence_sent[0][0]:
            # Share the poll's slot. A late heartbeat must finish first, without blocking state updates.
            self._do_chore("mailbox", self._report_offline, config)

    def _report_offline(self, config):
        try:
            self._report_presence(config)
        finally:
            # Even a failed goodbye is the last network attempt until the owner reconnects.
            self.presence_sent = ((False, config["accept"]), time.monotonic())

    # ---------- Replying ----------

    def _is_busy(self):
        return self.worker is not None and self.worker.is_alive()

    def _start_work(self, config):
        jobs = []
        if config["accept"]:
            jobs = [job for job in unanswered(config) if self.retry_at.get(job[0], 0) < time.monotonic()]
            stale = [job for job in jobs if is_stale(config, *job)]
            if stale:
                self._run_in_background(self._skip_all, stale)
                return
            jobs = jobs[:MAX_PER_ROUND]
        if jobs:
            self._run_in_background(self._respond_all, jobs)
        elif self._is_summary_time(config):
            today_usage(add="daily")
            self._run_in_background(self._quietly, send_daily_summary)

    def _run_in_background(self, target, *args):
        self.worker = threading.Thread(target=target, args=args, daemon=True)
        self.worker.start()

    def _skip_all(self, jobs):
        try:
            skip_stale(jobs)
        except Exception as error:
            self.retry_at.update({job[0]: time.monotonic() + RETRY_AFTER for job in jobs})
            log("Couldn't send: %s" % error)

    def _respond_all(self, jobs):
        for job in jobs:
            try:
                # Earlier replies in this batch can take minutes. Let the next poll collect newly stale turns.
                config = load_config()
                if not config["connected"] or not config["accept"]:
                    return
                if not is_stale(config, *job):
                    respond(*job)
            except Exception as error:
                self.retry_at[job[0]] = time.monotonic() + RETRY_AFTER
                log("Couldn't send %s: %s" % (job[0], error))

    @staticmethod
    def _is_summary_time(config):
        daily = config["daily"]
        is_past = time.strftime("%H:%M") >= daily["time"]
        return daily["on"] and is_past and today_usage()["daily"] != time.strftime("%Y-%m-%d")

    @staticmethod
    def _still_running():
        return STILL_RUNNING if process.still_running() else ""

    def _quietly(self, target, *args):
        """Some of these run every few seconds, so the same failure goes into the log once, not once per try."""
        name, problem = target.__name__, None
        try:
            target(*args)
        except Exception as error:
            problem = str(error)
        if problem is not None and problem != self.failures.get(name):
            log("%s failed: %s" % (name, problem))
        self.failures[name] = problem

    # ---------- State for the UI ----------

    def _write_state(self, config):
        threads, unread = conversations(config)
        usage = today_usage()
        state = {
            **self.link,
            "at": int(time.time()),
            "version": __version__,
            "working": progress["current"],
            "actual": progress["models"],
            "waiting": len(outbox.items()),
            "used": {"answer": usage["answer"], "reflect": usage["reflect"]},
            "threads": threads,
            "unread": unread,
            "models": available_models(config),
            "sessions": recent_sessions(config),
            "access": describe_items(config),
            "places": self.places,
            "problem": progress["problem"],
            "leftover": self._still_running(),
            "hooks": hooks_installed(),
            "update": update_status(),
        }
        write_json(STATE_PATH, state)


def serve():
    try:
        with FileLock("serve", wait=False):
            Daemon().run()
    except OSError:
        print("Already running")
