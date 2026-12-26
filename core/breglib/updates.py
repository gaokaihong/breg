"""Updates. By default we only notify and a human clicks install, so push access to the repo doesn't mean code
execution on someone's computer. Installing automatically gives that up, which is why it's opt-in.

The installer keeps the previous version and goes back to it if the new one doesn't start.
"""

import os
import subprocess
import time

from breglib.config import HOME, FileLock, read_json, run_path, write_json
from breglib.mailbox import git

SOURCE_DIR = os.path.join(HOME, "src")
_installer = None


def update_status():
    """{news: [one line per commit], at: last check, failed: version that didn't start and was rolled back}"""
    return read_json(run_path("update.json"), {})


def check_updates():
    """What's new, one line per commit."""
    if not os.path.isdir(os.path.join(SOURCE_DIR, ".git")):
        return []
    git("fetch", "-q", "origin", cwd=SOURCE_DIR)
    news = git("log", "--format=%s", "HEAD..origin/main", cwd=SOURCE_DIR).stdout.splitlines()
    status = {"news": news, "at": int(time.time())}
    if not news and update_status().get("failed"):
        status["failed"] = update_status()["failed"]  # keep saying so until something newer comes out
    write_json(run_path("update.json"), status)
    return news


def is_installing():
    """No new agent runs meanwhile: the installer is about to restart us, and the run would be cut short."""
    if _installer is not None and _installer.poll() is None:
        return True
    try:
        with FileLock("install", wait=False):
            return False
    except BlockingIOError:
        return True


def _start_over():
    """The repository may be replaced by a new one at the same address, or have its history rewritten. The two then have
    no commit in common, Git won't merge them, and nobody would ever get an update again. That isn't a change made on
    this computer, so follow it. What we had stays in a branch; edits that aren't committed are never overwritten."""

    def ask(*command):
        return git(*command, cwd=SOURCE_DIR, check=False).stdout.strip()

    if ask("merge-base", "HEAD", "origin/main") or ask("status", "--porcelain"):
        return False
    git("branch", "-f", "before-the-new-history", "HEAD", cwd=SOURCE_DIR)
    return git("reset", "-q", "--hard", "origin/main", cwd=SOURCE_DIR, check=False).returncode == 0


def apply_updates():
    # The menu and daemon can both request an update. Pass the same lock to the installer so it outlives
    # either caller, including a service restart. Never wait and then install the same version twice.
    try:
        with FileLock("install", wait=False) as lock:
            return _apply_updates(lock)
    except BlockingIOError:
        return "Installing"


def _apply_updates(lock):
    global _installer
    if not check_updates():
        return "Up to date"
    merged = git("merge", "--ff-only", "origin/main", cwd=SOURCE_DIR, check=False).returncode == 0
    if not merged and not _start_over():
        return "The source on this computer has been changed, so the update wasn't merged"
    write_json(run_path("update.json"), {"news": [], "at": int(time.time())})
    with open(run_path("update.log"), "w") as output:
        # The installer restarts the app and the daemon, so run it detached or it would kill itself
        _installer = subprocess.Popen(
            ["/bin/zsh", os.path.join(SOURCE_DIR, "install.sh"), "--update"],
            stdin=subprocess.DEVNULL,
            stdout=output,
            stderr=subprocess.STDOUT,
            start_new_session=True,
            pass_fds=(lock,),
        )
    return "Installing"
