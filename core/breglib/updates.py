"""Updates. By default we only notify and a human clicks install, so push access to the repo doesn't mean code
execution on someone's computer. Installing automatically gives that up, which is why it's opt-in.

The installer keeps the previous version and goes back to it if the new one doesn't start.

Only what continues the version running here counts as an update. A server that is behind, or has another history, looks
just like one with news if you only ask what we don't have yet, and would put an old version over a newer one.
"""

import os
import re
import subprocess
import time

from breglib.config import HOME, FileLock, read_json, run_path, write_json
from breglib.mailbox import git

SOURCE_DIR = os.path.join(HOME, "src")
NOT_A_CONTINUATION = "The source repository doesn't continue the version that runs here, so it isn't offered as an update. To switch to it anyway, run python3 ~/.breg/core/breg.py update switch"
CONTINUES = ("merge-base", "--is-ancestor")
_installer = None


def update_status():
    """{news: [one line per commit], at: last check, failed: version that didn't start and was rolled back,
    apart: whether the server has something that doesn't continue what runs here}"""
    return read_json(run_path("update.json"), {})


def check_updates():
    """What's new, one line per commit."""
    if not os.path.isdir(os.path.join(SOURCE_DIR, ".git")):
        return []
    git("fetch", "-q", "origin", cwd=SOURCE_DIR)
    # A clone or fast-forward can finish even when the installer never starts. Count from the running
    # copy. Legacy installs lack this record. After an explicit rollback, wait for a newer source commit.
    failed = update_status().get("failed")
    revision = read_json(os.path.join(HOME, "core", "revision.json"), "")
    if not (isinstance(revision, str) and re.fullmatch("[0-9a-f]{40,64}", revision)):
        revision = "HEAD"
    known = git("cat-file", "-e", revision, cwd=SOURCE_DIR, check=False).returncode == 0
    news = []
    if known:
        commits = ("HEAD" if failed else revision) + "..origin/main"
        news = git("log", "--format=%s", commits, cwd=SOURCE_DIR).stdout.splitlines()
    status = {"news": news, "at": int(time.time())}
    # Ask only when there is something: a server that is merely behind has nothing for us, and that's fine
    if not known or (news and git(*CONTINUES, revision, "origin/main", cwd=SOURCE_DIR, check=False).returncode):
        status.update(news=[], apart=True)
        news = []
    if not news and failed:
        status["failed"] = failed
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


def _advance():
    """The repository may be replaced by a new one at the same address, or have its history rewritten. The two then have
    no commit in common, Git won't merge them, and nobody would ever get an update again. That isn't a change made on
    this computer, so follow it once the owner has said so. What we had stays in a branch; edits that aren't committed
    are never overwritten."""

    result = git("merge", "--ff-only", "--no-overwrite-ignore", "origin/main", cwd=SOURCE_DIR, check=False)
    if result.returncode == 0:
        return True
    # Exit 1 means unrelated histories. An error must never be mistaken for permission to replace a checkout.
    if git("merge-base", "HEAD", "origin/main", cwd=SOURCE_DIR, check=False).returncode != 1:
        return False
    # Even reset --keep can replace an ignored file. Count every untracked path before switching histories.
    if git("ls-files", "--others", "--directory", cwd=SOURCE_DIR).stdout:
        return False
    git("branch", "-f", "before-the-new-history", "HEAD", cwd=SOURCE_DIR)
    return git("reset", "-q", "--keep", "origin/main", cwd=SOURCE_DIR, check=False).returncode == 0


def apply_updates(switch=False):
    """`switch` is the owner saying that they want what's on the server although it doesn't continue what runs here."""
    # The menu and daemon can both request an update. Pass the same lock to the installer so it outlives
    # either caller, including a service restart. Never wait and then install the same version twice.
    try:
        with FileLock("install", wait=False) as lock:
            return _apply_updates(lock, switch)
    except BlockingIOError:
        return "Installing"


def _apply_updates(lock, switch):
    global _installer
    if not check_updates():
        if not update_status().get("apart"):
            return "Up to date"
        if not switch:
            return NOT_A_CONTINUATION
    # A fast-forward can preserve local edits but then install them. Check both update paths and override
    # status.showUntrackedFiles so a user's display preference can't hide a file we would replace.
    status = git("status", "--porcelain", "--untracked-files=normal", cwd=SOURCE_DIR, check=False)
    if status.returncode:
        return "Couldn't check local changes, so the update wasn't merged"
    if status.stdout or not _advance():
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
