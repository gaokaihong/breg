"""What we've written but the mailbox server doesn't have yet. One file per item, kept until the server confirms it.

Goal: once something is in here it doesn't get lost, sent twice or answered twice, whatever comes in between: no network,
a crash, a power cut, the lid closed halfway through a push. The mailbox folder is only a copy of the server's and can be
thrown away at any time. This folder can't.

An item that carries an answer also carries the permission it was made under, and is dropped if the owner has taken
that back by the time it can go out.
"""

import os
import time

from breglib.access import Permission
from breglib.config import log, read_json, run_path, write_json


def put(files, message, allowed=None, until=None):
    """files is {path in the mailbox: content}. Returns the item's id. `until` is for what must go out now or not at all:
    past that time it's dropped, even if whoever put it here was killed before cleaning up."""
    item = "%d-%d-%s" % (time.time_ns(), os.getpid(), os.path.basename(next(iter(files)))[:60])
    under = allowed.save() if allowed else None
    write_json(
        _path(item), {"files": files, "message": message, "under": under, "until": until, "at": int(time.time())}
    )
    return item


def items():
    """{id: item}, oldest first."""
    folder = _folder()
    files = ((name[:-5], name) for name in os.listdir(folder) if name.endswith(".json"))
    waiting = {}
    for item_id, name in sorted(files):
        item = read_json(os.path.join(folder, name), None)
        if item:
            waiting[item_id] = item
    return waiting


def paths():
    """Every path in the mailbox that something in here is waiting to fill."""
    return {path for item in items().values() for path in item["files"]}


def remove(item):
    try:
        os.remove(_path(item))
    except FileNotFoundError:
        pass


def drop_what_is_no_longer_allowed(batch):
    """Drop revoked entries and return the affected paths. Another entry may still use that path."""
    changed = set()
    for name, item in list(batch.items()):
        is_late = item.get("until") and time.time() > item["until"]
        if is_late or (item["under"] and not Permission.load(item["under"])()):
            why = "This couldn't go out in time" if is_late else "Permission was taken back before this went out"
            log("%s, so it won't: %s" % (why, name))
            remove(name)
            del batch[name]
            changed.update(item["files"])
    return changed


def pending(item):
    # An unreadable queue file hasn't been acknowledged. Do not confuse it with a missing file.
    try:
        os.stat(_path(item))
    except FileNotFoundError:
        return False
    return True


def _folder():
    folder = run_path("outbox")
    os.makedirs(folder, exist_ok=True)
    return folder


def _path(item):
    return os.path.join(_folder(), item + ".json")
