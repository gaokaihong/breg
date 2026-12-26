"""Running agent binaries so that they really stop.

Goal: once the owner takes permission back, nothing that run started keeps working, and nothing it wrote goes out.

Killing the process group is not enough. A program leaves its group by calling setsid, forking twice, or handing work
to an already running tmux. On 2026-12-26 we started background work in nine ways and killed the group: six of the
nine still finished their job. So after the group we also sweep what macOS itself counts as ours. Every process
carries the id of the launchd job it descends from (its "coalition") and can't shed it. Work handed to launchd or
LaunchServices (`launchctl submit`, `open`) starts under someone else's id and can't be swept, so lock.py refuses it
up front.

When reviewing, please don't:
- sweep unless we run as our own launchd job. Started from a terminal, our coalition is the terminal's, which means
  everything else the user has open there.
- sweep anything that was there before the run started. The installer that updates and restarts us lives in the same
  coalition, and we'd kill it halfway through. So every run first notes who's already there.
- decide what's ours by name, or by any test of our own making. While working this out, a wrong test matched every
  program on the machine and killed hundreds of them. Ask the system, look before killing, and cap the count.
"""

import contextlib
import ctypes
import os
import signal
import subprocess
import threading
import time

from breglib.config import log, read_json, run_path, write_json

SERVICE = "app.breg.serve"
CHECK_SECONDS = 1  # how long a run may go on after the owner takes permission back
SWEEP_ROUNDS = 20
MAX_STRAYS = 50  # far more than a run leaves behind; past this we have misjudged what's ours
NOTE = "agent_running.json"

_PIDINFO_BSD, _PIDINFO_COALITION = 3, 20  # sys/proc_info.h
_registry = threading.Lock()
_running = {}  # what we started: {process: who was there before it, None for our own small commands}
_quitting = False
_survivors = set()  # what a sweep couldn't stop, see still_running


class Failed(RuntimeError):
    """A run that gave no answer. `reason` is a word the peer may see; the message is for this computer only, since raw
    output can carry paths and account names."""

    def __init__(self, reason, message):
        super().__init__(message)
        self.reason = reason


class Stopped(RuntimeError):
    """The owner took permission back mid-run. Not a failure: nothing goes out and the item stays unanswered."""


def start(command, *, before=None, **options):
    # Workers launch both the agent and short helpers. The daemon's main thread must see even a child
    # still being created when it receives SIGTERM. It exits without waiting for worker finally blocks.
    with _registry:
        if _quitting:
            raise Stopped("the daemon is quitting")
        child = subprocess.Popen(command, start_new_session=True, **options)
        _running[child] = before
        return child


def stop(process):
    """Installed through npm, an agent is a thin launcher around the real program, so stop the whole group."""
    with _registry:
        if process not in _running:  # a timer, shutdown and the worker can all notice the same exit
            return
        with contextlib.suppress(ProcessLookupError, PermissionError):
            os.killpg(process.pid, signal.SIGKILL)
        process.wait()
        before = _running.pop(process)
        if before is not None:
            sweep(before)


def run(command, timeout, input=None, **options):
    """Like subprocess.run with captured text output, for small commands of our own."""
    return _run(command, timeout, input, None, options)


def run_agent(command, timeout, allowed, input=None, **options):
    """Run an agent for as long as `allowed()` says yes, then make sure nothing of it is left."""
    if not allowed():
        raise Stopped("before it started")
    with _on_record() as before:
        return _run(command, timeout, input, allowed, options, before)


def _run(command, timeout, input, allowed, options, before=None):
    pipe = subprocess.PIPE
    stdin = subprocess.DEVNULL if input is None else pipe
    process = start(command, before=before, stdin=stdin, stdout=pipe, stderr=pipe, text=True, **options)
    deadline = time.monotonic() + timeout
    try:
        while True:
            left = deadline - time.monotonic()
            try:
                stdout, stderr = process.communicate(input, timeout=max(0.1, min(CHECK_SECONDS, left)))
                break
            except subprocess.TimeoutExpired:
                input = None  # handed over in the first round
            if allowed and not allowed():
                raise Stopped("while it was running")
            if time.monotonic() >= deadline:
                raise Failed("timeout", "The agent didn't finish in time")
            if process.poll() is not None:  # done, but something it left behind still holds our pipes
                stop(process)
    finally:
        stop(process)
    if _quitting:  # stop_all cut it short. Not a failed run, or the peer would hear "no answer" and never get one
        raise Stopped("the daemon is quitting")
    return subprocess.CompletedProcess(command, process.returncode, stdout, stderr)


def stop_all():
    """For when the daemon itself is told to quit. Takes the note along: an update is what usually restarts us, and with
    the note still there the next daemon would sweep up the installer."""
    global _quitting
    _quitting = True
    with _registry:
        active = list(_running)
    for process in active:
        stop(process)
    _drop_note()


# ---------- What a run leaves behind ----------


@contextlib.contextmanager
def _on_record():
    """Leave a note while an agent runs, so the next daemon knows whether this one died with a run in its hands, and
    who was there before it."""
    before = set(_strays())
    write_json(run_path(NOTE), {"before": sorted(before)})
    try:
        yield before
    finally:
        _drop_note()


def _drop_note():
    with contextlib.suppress(OSError):
        os.remove(run_path(NOTE))


def sweep_leftovers():
    """Call once on startup. launchd keeps the coalition across restarts, so the last daemon's strays are still ours."""
    note = read_json(run_path(NOTE), None)
    if note:
        log("An agent was still running when we last went down. Stopping it")
        sweep({tuple(item) for item in note["before"]})
        _drop_note()


def sweep(before):
    """Kill what the run left behind, until two looks in a row find nothing: one that keeps forking can slip past a
    single look."""
    quiet, killed = 0, set()
    for _ in range(SWEEP_ROUNDS):
        strays = set(_strays()) - before
        # Count the whole sweep. A series of small batches could otherwise exceed the safety limit.
        count = len(killed | strays)
        if count > MAX_STRAYS:
            if killed:
                log("%d programs look like leftovers in total. Stopped checking at the safety limit" % count)
            else:
                log("%d programs look like leftovers. That can't be right, so none were touched" % count)
            break
        quiet = 0 if strays else quiet + 1
        if quiet == 2:
            break
        for pid, started in strays - killed:
            # The system can reuse a PID between listing it and sending the signal. Require the same
            # nonzero start time immediately before acting. An uncertain match stays on the warning list.
            if not started or _look(pid)[1] != started:
                continue
            with contextlib.suppress(ProcessLookupError, PermissionError):
                os.kill(pid, signal.SIGKILL)
                killed.add((pid, started))
        time.sleep(0.1)
    left = set(_strays()) - before
    _survivors.update(left)
    if killed or left:
        log("Stopped %d programs the agent left behind, %d still running" % (len(killed), len(left)))


def still_running():
    """How many programs we failed to stop, for the UI. Never tell the owner it's all stopped when this isn't 0."""
    _survivors.intersection_update({(pid, _look(pid)[1]) for pid, _ in _survivors})
    return len(_survivors)


def _strays():
    """[(pid, start time)] in our coalition that no longer hang off this daemon. Our own git and find do, so they're
    left alone. The start time tells a reused pid apart."""
    if os.environ.get("XPC_SERVICE_NAME") != SERVICE or os.getppid() != 1:
        return []
    me, seen = os.getpid(), {pid: _look(pid) for pid in _all_pids()}
    mine = _coalition(me)

    def hangs_off_us(pid):
        for _ in range(100):
            if pid == me:
                return True
            pid = seen.get(pid, (0, 0))[0]
            if pid <= 1:
                return False
        return False

    ours = [pid for pid in seen if mine and _coalition(pid) == mine]
    return [(pid, seen[pid][1]) for pid in ours if not hangs_off_us(pid)]


def _libproc():
    library = ctypes.CDLL("/usr/lib/libproc.dylib")
    library.proc_pidinfo.argtypes = [ctypes.c_int, ctypes.c_int, ctypes.c_uint64, ctypes.c_void_p, ctypes.c_int]
    library.proc_listallpids.argtypes = [ctypes.c_void_p, ctypes.c_int]
    return library


def _all_pids():
    library = _libproc()
    buffer = (ctypes.c_int * (library.proc_listallpids(None, 0) + 200))()
    return [pid for pid in buffer[: library.proc_listallpids(buffer, ctypes.sizeof(buffer))] if pid > 1]


def _coalition(pid):
    info = (ctypes.c_uint64 * 5)()
    size = _libproc().proc_pidinfo(pid, _PIDINFO_COALITION, 0, info, ctypes.sizeof(info))
    return info[0] if size == ctypes.sizeof(info) else 0


def _look(pid):
    """(parent, start time in microseconds), or zeros if it's gone."""
    info = (ctypes.c_uint32 * 34)()  # struct proc_bsdinfo; the start time is its last two 64-bit fields
    if _libproc().proc_pidinfo(pid, _PIDINFO_BSD, 0, info, ctypes.sizeof(info)) != ctypes.sizeof(info):
        return 0, 0
    return info[4], (info[30] | info[31] << 32) * 1_000_000 + info[32]
