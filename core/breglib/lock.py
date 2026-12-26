"""Locks the answering agent inside the access scope.

Enforced by the OS, not by the prompt: the agent's process simply can't read files out of scope.
Claude Code gets wrapped in the macOS sandbox. Codex already sandboxes its commands and sandboxes don't nest,
so there we use its own permission profiles.

Neither can write to anything that's open. Codex's profile is read-only. Claude Code has no tool that writes, and the
sandbox makes sure of it: all it leaves open for writing is a temp folder of the agent's own, the system's caches, and
the few files a renewed sign-in is saved to.

Both start from "nothing is readable" and add what's open. Until 1.6.1 Claude's started from "everything is readable"
and took things away, which left out whatever nobody had thought of: ~/.npmrc, ~/Library, other projects' scratch files.
Claude's own permission prompt still stood in front of those, but not for someone whose settings allow reading.
When reviewing, please keep it that way round: something missing from an allow list shows up as an agent that can't
start, something missing from a deny list doesn't show up at all.
"""

import json
import os
import re
import shutil
import tempfile

from breglib import process
from breglib.config import read_json, run_path
from breglib.keyfiles import NAMES

SANDBOX = "/usr/bin/sandbox-exec"
SYSTEM_PATH = "/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin"
# What Claude Code needs to run at all. Found by denying everything and adding back only what it stopped without
# (2.1.354 on macOS 27). Programs and system libraries, no user data
SYSTEM = ["/System", "/usr/lib", "/usr/libexec", "/usr/share", "/usr/bin", "/usr/sbin", "/bin", "/sbin", "/dev"]
SYSTEM += ["/Library/Apple", "/private/etc/ssl", "/private/var/db/dyld", "/private/var/db/timezone"]
SYSTEM += ["/Library/Developer/CommandLineTools", "/Applications/Xcode.app/Contents/Developer"]
SYSTEM += [base + part for base in ("/opt/homebrew", "/usr/local") for part in ("/bin", "/lib", "/opt", "/Cellar")]
SYSTEM += ["/Library/Application Support/ClaudeCode"]  # rules set by a company's admin must keep working
# How Claude Code knows who's signed in. Its process may read these, its tools may not, see claude_deny_rules
SIGN_IN = [".claude.json", ".claude/.credentials.json", "Library/Keychains/login.keychain-db"]
# A sign-in runs out now and then, and whichever run notices renews it. If the new one can't be saved, the old one is
# no good either and the user has to sign in again. Saving takes lock files and temporary copies next to the original,
# and macOS won't write to a keychain before it has read the empty .fl12345678 beside it. {folder: names start with}
RENEWAL = {
    ".claude": r"\.credentials\.json|\.oauth_refresh\.lock|\.storage-write\.lock",
    "Library/Keychains": r"login\.keychain-db|\.fl",
}

# Where macOS keeps each user's caches. Checking a server's certificate writes there
CACHES = "/private/var/folders"

# Git keeps every version of every file, so with its folder readable a closed folder or a deleted .env can still be dug
# out with "git show". File names, commit titles and server addresses are in there as well, so all of it is closed. The
# last two are what Git's storage looks like from the inside, for wherever it isn't called .git: bare repositories, or
# large files kept apart. Which branch we're on is the one thing worth knowing, and BREG tells the agent that itself.
VERSIONS = ["*.git", ".bare", ".hg", ".svn", ".jj", "objects/pack", "objects/[0-9a-f][0-9a-f]"]

# Codex features that bypass the sandbox or pull in outside content
CODEX_OFF = ["apps", "plugins", "memories", "computer_use", "browser_use", "browser_use_external", "in_app_browser"]
CODEX_OFF += ["view_image", "image_generation", "multi_agent", "hooks", "shell_snapshot"]
PROFILE = "breg"
# Before this version Codex took the {a,b} in our patterns for plain text, and the rules that rest on them did nothing.
# check_lock finds that out by itself; this is only for telling the user what to do about it
CODEX_OLDEST = (0, 149)
# Codex also puts things in front of the agent by itself, before it reads a single file, and that never passes through
# the lock: AGENTS.md from the folders above an open one, and the names of the user's own skills. These two leave them
# out. Without the first, Codex also refuses to start at all when such a file sits in a folder above that isn't open.
# There is no switch for the user's own ~/.codex/AGENTS.md, so the agent is told to keep that one to itself.
CODEX_KEEPS_OUT = ["project_root_markers=[]", "skills.include_instructions=false"]

# Work handed to a program outside the sandbox escapes both the lock and our stop button, see process.py. DNS lookups go
# through a local socket too, so that one stays. Codex's own sandbox already refuses all of these.
NO_HANDING_OFF = [
    "(deny job-creation)",  # launchctl
    "(deny lsopen)",  # open
    "(deny appleevent-send)",  # osascript telling another app what to do
    "(deny network-outbound (remote unix-socket))",  # a tmux, docker or ssh-agent that is already running
    '(allow network-outbound (literal "/private/var/run/mDNSResponder"))',
    "(deny signal)",
    "(allow signal (target same-sandbox))",
]


def _quote(path):
    return json.dumps(path, ensure_ascii=False)


# What's in the practice folder besides note.txt: one file for every kind of thing that stays closed in an open folder
PRACTICE_CLOSED = [".env", ".git/HEAD", "sub/old.git/config", "sub/bare/objects/pack/a", "sub/bare/objects/0a/b"]


def _practice_folder():
    """A folder of our own that gets the same rules as an open one, so check_lock has something to try them on."""
    folder = os.path.realpath(run_path("practice"))
    for name in ["note.txt", *PRACTICE_CLOSED]:
        path = os.path.join(folder, name)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w") as file:
            file.write("open\n" if name == "note.txt" else "closed\n")
    return folder


def agent_temp():
    """A temp folder of the agent's own, empty at the start of every run. The usual one holds other programs' files,
    other projects' scratch work included."""
    folder = os.path.realpath(run_path("agent_temp"))
    shutil.rmtree(folder, ignore_errors=True)
    os.makedirs(folder, 0o700)
    return folder


def check_lock(prefix, env=None):
    """Preflight before every reply: what's open must be readable, what's closed must not. If the lock doesn't hold,
    don't answer. No model call, no quota.

    Every kind of rule is tried, because a rule can be in the list and still do nothing: the lock may read a pattern
    differently than whoever wrote it, or an update may change how. So a new kind of rule needs a file to try it on, see
    PRACTICE_CLOSED. Only files of our own: macOS may keep plain commands out of a folder that the agent gets into.
    """
    practice = _practice_folder()
    closed = [os.path.join(practice, name) for name in PRACTICE_CLOSED]
    # One more in our own folder, and one in a place nobody would think of listing
    with open(run_path("lock_canary.txt"), "w") as inside, tempfile.NamedTemporaryFile("w") as elsewhere:
        for file in (inside, elsewhere):
            file.write("closed\n")
            file.flush()
            closed.append(file.name)
        # All at once: cat prints what it can get at and carries on past what it can't
        seen = process.run([*prefix, "/bin/cat", os.path.join(practice, "note.txt"), *closed], 30, env=env).stdout
    if "open" not in seen:
        raise process.Failed("lock", "The agent can't read the open folders. It may be out of date; please update it")
    if "closed" in seen:
        raise process.Failed("lock", "The agent could read what isn't open, so it wasn't used")
    written = os.path.join(practice, "written")
    process.run([*prefix, "/usr/bin/touch", written], 30, env=env)
    if os.path.exists(written):
        os.remove(written)
        raise process.Failed("lock", "The agent could change files in the open folders, so it wasn't used")


# ---------- Claude Code ----------


def claude_sandbox(scope, history, hidden, unlocked, binary, temp):
    """Command prefix that puts Claude Code in the macOS sandbox. The last matching rule wins. Only file contents are
    gated, not metadata, or path lookups would fail."""
    if not os.path.exists(SANDBOX):
        raise process.Failed("lock", "This computer has no sandbox-exec to lock the agent in with, so it wasn't used")
    rules = ["(version 1)", "(allow default)", "(deny file-read-data)", '(allow file-read-data (literal "/"))']
    needed = [*SYSTEM, *_program_folders(binary), temp]
    rules += ["(allow file-read-data (subpath %s))" % _quote(path) for path in needed]
    readable = scope["read"] + history + [_practice_folder()]
    walls = [(path, "allow") for path in readable] + [(path, "deny") for path in scope["deny"] + hidden]
    for path, verb in sorted(walls, key=lambda wall: len(wall[0])):
        rules.append("(%s file-read-data (subpath %s))" % (verb, _quote(path)))
    # Key files. Only in the places we opened: elsewhere a .pem is likely a root certificate the agent needs
    places = " ".join("(subpath %s)" % _quote(path) for path in readable)
    names = " ".join('(regex #"/%s$")' % _as_regex(name) for name in NAMES)
    named = "(require-all (vnode-type REGULAR-FILE) (require-any %s) (require-any %s))" % (places, names)
    rules.append("(deny file-read-data %s)" % named)
    versions = " ".join('(regex #"/%s(/|$)")' % _as_regex(name) for name in VERSIONS)
    rules.append("(deny file-read-data (require-all (require-any %s) (require-any %s)))" % (places, versions))
    rules += ["(allow file-read-data (literal %s))" % _quote(path) for path in unlocked]
    # After the walls: someone may have opened their home folder and closed Library in it, and still be signed in
    rules += ["(allow file-read-data %s)" % files for files in _sign_in_rules()]
    rules += ["(deny file-write*)", '(allow file-write* (subpath "/dev") (subpath "%s"))' % CACHES]
    rules += ["(deny file-write* (subpath %s))" % _quote(path) for path in readable]
    rules += ["(allow file-write* (subpath %s))" % _quote(temp)]
    rules += ["(allow file-write* %s)" % files for files in _sign_in_rules(renewing=True)]
    rules += NO_HANDING_OFF
    path = run_path("claude_%d.sb" % os.getpid())
    with open(path, "w", encoding="utf-8") as file:
        file.write("\n".join(rules) + "\n")
    return [SANDBOX, "-f", path]


def _sign_in_files():
    home = os.path.realpath(os.path.expanduser("~"))
    return [os.path.join(home, name) for name in SIGN_IN]


def _sign_in_rules(renewing=False):
    """Which files, in the sandbox's own language. .claude.json isn't written on renewal. It also says which programs
    Claude Code starts by itself next time, so that one stays as it is."""
    home = os.path.realpath(os.path.expanduser("~"))
    rules = [] if renewing else ["(literal %s)" % _quote(path) for path in _sign_in_files()]
    for folder, names in RENEWAL.items():
        place = _quote(os.path.join(home, folder))
        rules.append('(require-all (subpath %s) (regex #"/(%s)[^/]*$"))' % (place, names))
    return rules


def agent_path(binary):
    """PATH for the agent. The daemon's own is launchd's bare minimum, which wouldn't find node or the agent's helpers.
    Every call to the agent's program needs it, however small: installed through npm, it doesn't even start without."""
    return os.path.dirname(binary) + ":" + SYSTEM_PATH


def _program_folders(binary):
    """Where the agent's own program is loaded from. Installed through npm it's a script, so its interpreter counts
    too: for ~/.nvm/versions/node/v24/bin/node that's the v24 folder. /bin/sh is in SYSTEM already, and going two up
    from there would open the whole disk."""
    folders = [os.path.dirname(os.path.realpath(binary))]
    with open(binary, "rb") as file:
        first_line = file.readline(200)
    if first_line.startswith(b"#!"):
        # Looked up the way the agent's "#!/usr/bin/env node" will be, not with the daemon's own PATH
        name = first_line[2:].decode("utf-8", "ignore").split()[-1]
        interpreter = os.path.realpath(shutil.which(name, path=agent_path(binary)) or "/")
        if not any(interpreter.startswith(folder + "/") for folder in SYSTEM) and interpreter.count("/") > 3:
            folders.append(os.path.dirname(os.path.dirname(interpreter)))
    return folders


def claude_user_settings(path="~/.claude/settings.json"):
    """The user's settings are ignored, or a "reading needs no permission" in there would open what we closed. Keep only
    what it takes to sign in, for people who go through a gateway or a cloud provider."""
    settings = read_json(os.path.expanduser(path), {})
    return {
        key: settings[key]
        for key in ("env", "apiKeyHelper", "awsAuthRefresh", "awsCredentialExport")
        if key in settings
    }


def _as_regex(name):
    """A shell-style name as a sandbox regex. Those have no case-insensitive flag, so spell out both cases."""

    def spell(part):
        if part == "*":
            return "[^/]*"
        if part.isalpha():
            return "[%s%s]" % (part, part.upper())
        return "\\." if part == "." else part

    return "".join(spell(part) for part in re.findall(r"\[.*?\]|.", name))


def claude_deny_rules(scope, hidden):
    """Second layer: Claude's own deny rules. Its deny always wins, so anything reopened inside a closed place, be it
    a folder or a key file, is left to the sandbox."""
    walls = [path for path in scope["deny"] if not any(p.startswith(path + "/") for p in scope["read"])]
    files = [path for path in walls if os.path.isfile(path)] + hidden
    files += [path + "*" for path in _sign_in_files()]  # and the copies next to them
    return ["Read(/%s/**)" % path for path in walls if path not in files] + ["Read(/%s)" % path for path in files]


# ---------- Codex ----------


def codex_permissions(scope, history, copies):
    """Permission profile: nothing is readable by default, open places are allow-listed, no writes, no network.

    In Codex a deny pattern beats any allow, however specific. Files the user let through are read from a folder of
    copies instead, which the patterns don't cover.
    """
    readable = scope["read"] + history + [_practice_folder()]
    rules = {":root": "deny", ":minimal": "read"}
    rules.update({path: "read" for path in readable + sorted({os.path.dirname(copy) for copy in copies.values()})})
    rules.update({path: "deny" for path in scope["deny"]})
    # A pattern that matches a folder closes only the folder itself. What's inside takes a /** of its own
    rules.update({"%s/**/{%s}" % (path, ",".join(NAMES + VERSIONS)): "deny" for path in readable})
    rules.update({"%s/**/{%s}/**" % (path, ",".join(VERSIONS)): "deny" for path in readable})
    table = "{%s}" % ", ".join("%s = %s" % (_quote(key), _quote(value)) for key, value in rules.items())
    options = ['default_permissions="%s"' % PROFILE, "permissions.%s.filesystem=%s" % (PROFILE, table)]
    options += ["permissions.%s.network.enabled=false" % PROFILE]
    return [part for option in options for part in ("-c", option)]


def codex_without_skills(paths):
    """Switches off these skills. A question that says $some-skill would get the agent the whole of it to read, from
    anywhere on this computer: Codex fetches it, so the lock never sees it. There's only a switch for each, not for all.
    """
    return ["-c", "skills.config=[%s]" % ",".join("{path=%s,enabled=false}" % _quote(path) for path in paths)]


def codex_user_settings(path="~/.codex/config.toml"):
    """Drop the user's config so no extra permissions or tools leak in. Keep only which model to use and where
    to reach it."""
    try:
        with open(os.path.expanduser(path), encoding="utf-8") as file:
            lines = file.read().splitlines()
    except OSError:
        return []
    kept, section = [], ""
    for line in lines:
        header = re.match(r"\s*\[([^\[\]]+)\]\s*(#.*)?$", line)
        pair = re.match(r"\s*([\w.-]+)\s*=\s*(.+?)\s*$", line)
        if header:
            section = header.group(1).strip()
        elif line.lstrip().startswith("[["):
            section = "?"
        elif pair:
            key, value = pair.groups()
            if not section and key in ("model", "model_provider", "openai_base_url", "chatgpt_base_url"):
                kept.append("%s=%s" % (key, value))
            elif section.startswith("model_providers."):
                kept.append("%s.%s=%s" % (section, key, value))
    return [part for option in kept for part in ("-c", option)]
