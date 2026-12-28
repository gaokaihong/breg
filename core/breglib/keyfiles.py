"""Files that look like keys: blocked by default, even inside an open folder.

They're matched by name, so the lock covers a file the moment it exists and nothing has to be scanned before a reply.
The user can let single files through (`unlocked` in the config). The scan here only feeds the list in the UI.
"""

import os
import shutil
import subprocess
import tempfile
import time
from fnmatch import fnmatchcase

from breglib import process
from breglib.access import allows, is_readable, real, worktrees
from breglib.config import log, read_json, run_path, write_json

# Wildcards as in the shell (* and [ab]); case doesn't matter. Keep it to names that rarely mean anything else: every
# match is a file our agent can't look at.
NAMES = ["*.env", ".env.*", ".envrc"]
NAMES += ["*.pem", "*.key", "*.p8", "*.p12", "*.pfx", "*.ppk", "*.jks", "*.keystore", "*.kdbx", "*.ovpn"]
NAMES += ["id_rsa", "id_dsa", "id_ecdsa", "id_ecdsa_sk", "id_ed25519", "id_ed25519_sk"]
NAMES += ["auth.json", "credentials", "*credentials*.json", "client_secret*.json", "service[-_]account*.json"]
NAMES += ["secrets.json", "secrets.yml", "secrets.yaml", "secrets.toml"]
NAMES += [".netrc", "_netrc", ".npmrc", ".pypirc", ".pgpass", ".git-credentials", ".htpasswd"]

# Git keeps every version of every file, so with its folder readable a closed folder or a deleted .env can still be dug
# out with "git show". File names, commit titles and server addresses are in there as well, so all of it is closed. The
# last two are what Git's storage looks like from the inside, for wherever it isn't called .git: bare repositories, or
# large files kept apart. Which branch we're on is the one thing worth knowing, and BREG tells the agent that itself.
VERSIONS = ["*.git", ".bare", ".hg", ".svn", ".jj", "objects/pack", "objects/[0-9a-f][0-9a-f]"]

MAX_LISTED = 200
SCAN_SECONDS = 600


def _in_version_storage(path):
    # A key exception must never override the lock's separate rule for version storage. Codex would
    # otherwise receive a copy outside the repository, and Claude an explicit exception inside it.
    name = path.lower() + "/"
    return any(fnmatchcase(name, "*/%s/*" % pattern) for pattern in VERSIONS)


def unlocked_files(config, scope):
    """Files the user let through, as long as they're still inside the open folders. We must be able to read them too,
    or redact couldn't tell what to keep out of the answer."""
    paths = {real(path) for path in config["unlocked"]}
    return sorted(
        path
        for path in paths
        if not _in_version_storage(path) and os.path.isfile(path) and is_readable(path) and allows(scope, path)
    )


def copy_out(paths):
    """Codex can't reopen a single file under a blocked pattern, so it gets copies for as long as one run takes.

    Returns {original: copy}. Pair with clear_copies.
    """
    clear_copies()
    if not paths:
        return {}
    folder = os.path.realpath(run_path("unlocked"))
    os.mkdir(folder, 0o700)
    copies = {path: os.path.join(folder, "%d_%s" % (i, os.path.basename(path))) for i, path in enumerate(paths, 1)}
    for path, copy in copies.items():
        shutil.copyfile(path, copy)
    return copies


def clear_copies():
    shutil.rmtree(run_path("unlocked"), ignore_errors=True)


# ---------- The list for the UI ----------


def key_files(place):
    """What the last scan found in this place, or None if it hasn't been scanned yet."""
    return _index().get(place, {}).get("files")


def places_to_scan(config, max_age=None):
    """Open places never scanned, plus those scanned longer than max_age seconds ago."""
    index = _index()

    def is_due(place):
        return place not in index or (max_age is not None and time.time() - index[place]["at"] > max_age)

    places = [item["path"] for item in config["access"] if item.get("on")]
    return [place for place in places if is_due(place) and os.path.isdir(real(place)) and is_readable(real(place))]


def scan(config, places):
    """Look for key files by name. Can take half a minute on a big folder, so this runs in the background."""
    index = {item["path"]: _index()[item["path"]] for item in config["access"] if item["path"] in _index()}
    for place in places:
        root = real(place)
        files = _find([root] + [tree["path"] for tree in worktrees(root)])
        index[place] = {"at": int(time.time()), "files": files[:MAX_LISTED]}
        log("%s: %d files look like keys" % (place, len(files)))
    write_json(run_path("keyfiles.json"), index)
    _cache.update(index=index)


_cache = {}


def _index():
    if "index" not in _cache:
        index = read_json(run_path("keyfiles.json"), {})
        for entry in index.values():  # an earlier release can have listed files we must leave closed
            entry["files"] = [p for p in entry["files"] if not _in_version_storage(p)]
        _cache["index"] = index
    return _cache["index"]


def _find(roots):
    tests = [part for name in NAMES for part in ("-o", "-iname", name)][1:]
    command = ["/usr/bin/nice", "/usr/bin/find", "-x", *roots, "-type", "f", "(", *tests, ")", "-print0"]
    with tempfile.TemporaryFile() as output:
        finder = process.start(command, stdout=output, stderr=subprocess.DEVNULL)
        try:
            finder.wait(SCAN_SECONDS)
        except subprocess.TimeoutExpired:
            pass  # list what we have; the rest is blocked all the same
        finally:
            process.stop(finder)
        output.seek(0)
        found = output.read().decode("utf-8", "surrogateescape").split("\0")[:-1]
    return sorted(set(path for path in found if path.isprintable() and not _in_version_storage(path)))
