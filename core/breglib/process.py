"""Running agent binaries with a time limit that holds.

Installed through npm, an agent is a thin launcher around the real program. Killing only the launcher leaves the real
one running: it keeps our pipes open, so we'd wait forever, and keeps spending quota. Each run gets its own process
group, and we stop the whole group.
"""

import os
import signal
import subprocess


class Failed(RuntimeError):
    """A run that gave no answer. `reason` is a word the peer may see; the message is for our own log only, since raw
    output can carry paths and account names."""

    def __init__(self, reason, message):
        super().__init__(message)
        self.reason = reason


def start(command, **options):
    return subprocess.Popen(command, start_new_session=True, **options)


def stop(process):
    try:
        os.killpg(process.pid, signal.SIGKILL)
    except (ProcessLookupError, PermissionError):  # already gone
        pass
    process.wait()


def run(command, timeout, input=None, **options):
    """Like subprocess.run with captured text output."""
    pipe = subprocess.PIPE
    stdin = subprocess.DEVNULL if input is None else pipe
    process = start(command, stdin=stdin, stdout=pipe, stderr=pipe, text=True, **options)
    try:
        stdout, stderr = process.communicate(input, timeout=timeout)
    except subprocess.TimeoutExpired:
        raise Failed("timeout", "代理超过 %d 分钟没有答完" % max(1, timeout // 60))
    finally:
        stop(process)
    return subprocess.CompletedProcess(command, process.returncode, stdout, stderr)
