#!/usr/bin/env python3
"""Talk, shown from the first line to the next day, with nothing installed.

    python3 tests/talk_demo.py [FOLDER]

Two sides, Ann and Bob, each with a home folder of its own in a temporary folder, and a local bare repository as the
mailbox. With FOLDER, they are made there and left for a look afterwards. This script plays the two owners' agents, and
it uses nothing but the commands a real one would run: what follows a "$" is run as written, without a terminal, and
what BREG printed comes after it. The words of a line go in on standard input, the way the instructions for agents
say, and are shown as a shell would take them. No model runs, nothing leaves this computer, and a BREG that is
installed here is never touched: every command gets a HOME and a BREG_HOME of its own.

It checks itself. After each step it looks in what BREG printed for what it claims to show, and stops where that is
missing. tests/test_talk.py runs it, so that it can't drift away from what the commands really do.
"""

import json
import os
import pty
import select
import shlex
import signal
import subprocess
import sys
import tempfile
import time

CORE = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "core")
ENTRY = os.path.join(CORE, "breg.py")
# Put together here, so that scanners don't mistake this file for a leak
TOKEN = "ghp_" + "a1" * 15
# Plays the model in the one scene where an answering agent runs: reads nothing, and prints the same answer every time
STAND_IN = """#!/usr/bin/env python3
import json
answer = "30 minutes. It is set in config/session.py, and staging uses the same value."
print(json.dumps({"result": answer, "modelUsage": {"stand-in": {"outputTokens": 1}}}))
"""
ONE_PASS = """
from breglib.config import load_config
from breglib.mailbox import pull, unanswered
from breglib.responder import respond
pull()
for job in unanswered(load_config()): respond(*job)"""

checked = 0
started = []  # what runs in the background, so that nothing is left behind if this stops early


def scene(title):
    print("\n\n==== %s ====" % title)


def tell(words):
    print("\n" + words)


def check(printed, *expected):
    """Stop if BREG didn't print what this demonstration is about to claim."""
    global checked
    for words in expected:
        if words not in printed:
            sys.exit(
                "\nThis demonstration expected to find %r here, and didn't. It no longer shows what it says." % words
            )
        checked += 1


def git(folder, *args, env):
    command = ["git", "-C", folder, "-c", "user.name=demo", "-c", "user.email=demo@breg.local", *args]
    return subprocess.run(command, check=True, capture_output=True, text=True, env=env).stdout


class Side:
    """One owner's computer: a home folder, BREG's own folder in it, a copy of the mailbox, and one project that is
    open to the other side. What install.sh would set up, made by hand so that nothing is installed."""

    def __init__(self, root, name, peer, mailbox):
        self.name = name
        self.home = os.path.join(root, name.lower())
        self.breg = os.path.join(self.home, ".breg")
        self.env = {key: value for key, value in os.environ.items() if not key.startswith(("GIT_", "BREG_"))}
        # Times are shown in UTC, so that what this prints says nothing about whoever ran it
        self.env.update(HOME=self.home, BREG_HOME=self.breg, PYTHONDONTWRITEBYTECODE="1", TZ="UTC")
        os.makedirs(os.path.join(self.breg, "run"))
        box, agent = os.path.join(self.breg, "box"), os.path.join(self.breg, "stand-in", "agent")
        subprocess.run(["git", "clone", "-q", mailbox, box], check=True, capture_output=True, env=self.env)
        for key, value in (("user.name", name.lower()), ("user.email", name.lower() + "@breg.local")):
            git(box, "config", key, value, env=self.env)
        os.makedirs(os.path.dirname(agent))
        with open(agent, "w") as file:
            file.write(STAND_IN)
        os.chmod(agent, 0o755)
        self.settings = {"side": name.lower(), "peer": peer.lower(), "me_name": name, "peer_name": peer, "box": box}
        self.settings.update(bin=agent, update="off", interval={"value": 2, "unit": "s"}, access=[])
        self.save()

    def save(self):
        with open(os.path.join(self.breg, "config.json"), "w") as file:
            json.dump(self.settings, file)

    def project(self, name, origin):
        """A Git checkout with somewhere to push to, opened to the other side. Returns its folder."""
        folder = os.path.join(self.home, "work", name)
        subprocess.run(["git", "init", "-q", "--bare", "-b", "main", origin], check=True)
        subprocess.run(["git", "init", "-q", "-b", "main", folder], check=True, env=self.env)
        self.commit(folder, "README.md", "The %s project.\n" % name)
        git(folder, "remote", "add", "origin", origin, env=self.env)
        git(folder, "push", "-q", "-u", "origin", "main", env=self.env)
        self.settings["access"].append({"path": folder, "on": True, "listen": False, "history": False})
        self.save()
        return folder

    def commit(self, folder, name, content):
        with open(os.path.join(folder, name), "w") as file:
            file.write(content)
        git(folder, "add", name, env=self.env)
        git(folder, "commit", "-q", "-m", "Change " + name, env=self.env)

    def shown(self, args, where=None, by="'s agent", typed=""):
        place = " (in the folder %s)" % os.path.basename(where) if where else ""
        words = " <<'EOF'\n%s\nEOF" % typed if typed else ""
        print("\n%s%s%s $ breg.py %s%s" % (self.name, by, place, " ".join(shlex.quote(word) for word in args), words))

    def run(self, *args, where=None, typed="", about="", code=0):
        """Run one command the way an agent does: a new process, no terminal. Prints and returns what BREG said.
        What is typed on standard input is shown with the command, unless `about` says in words what it was."""
        self.shown(args, where, typed="" if about else typed)
        if about:
            print("    (%s)" % about)
        done = subprocess.run(
            [sys.executable, ENTRY, *args], input=typed, capture_output=True, text=True, env=self.env, cwd=where
        )
        said(done.stdout + done.stderr, done.returncode)
        if done.returncode != code:
            sys.exit("\nThis demonstration expected exit code %d here. It no longer shows what it says." % code)
        return done.stdout

    def start(self, *args):
        """Start a command and go on, as an agent does with one it runs in the background."""
        self.shown(args)
        print("    (started in the background, and still running)")
        running = subprocess.Popen(
            [sys.executable, ENTRY, *args],
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            env=self.env,
            # however this script was started, an interrupt reaches the command
            preexec_fn=lambda: signal.signal(signal.SIGINT, signal.default_int_handler),
        )
        started.append(running)
        return running

    def ended(self, running, code=0):
        """What a command that was started in the background printed, now that it has to end."""
        printed = running.communicate(timeout=60)[0]
        print("\n%s's agent: the command in the background has ended." % self.name)
        said(printed, running.returncode)
        if running.returncode != code:
            sys.exit("\nThis demonstration expected exit code %d here. It no longer shows what it says." % code)
        return printed

    def at_a_terminal(self, args, typed, show=True):
        """Run a command with a terminal at both ends, as the owner would, and type this."""
        ours, theirs = pty.openpty()
        child = subprocess.Popen(
            [sys.executable, ENTRY, *args], stdin=theirs, stdout=theirs, stderr=theirs, env=self.env
        )
        os.close(theirs)
        printed = b""
        while select.select([ours], [], [], 20)[0]:
            try:
                piece = os.read(ours, 4096)
            except OSError:  # how some systems say that the other end is closed
                break
            if not piece:
                break
            printed += piece
            if typed and printed.rstrip().endswith(b":"):  # the question is there
                os.write(ours, typed.encode())
                typed = ""
        os.close(ours)
        printed = printed.decode().replace("\r\n", "\n")
        if show:
            self.shown(args, by=", at a terminal,")
            said(printed, child.wait(20))
        return printed

    def service_pass(self):
        """One pass of the background service: fetch, and answer what is waiting in q/ and r/."""
        subprocess.run([sys.executable, "-c", ONE_PASS], check=True, capture_output=True, env=self.env, cwd=CORE)


def said(printed, code):
    for line in printed.rstrip("\n").split("\n"):
        print(("    " + line).rstrip())
    if code:
        print("    (exit code %d)" % code)


def in_the_mailbox(mailbox):
    """How many files the server holds in each folder: {"t/ann": 5, ...}."""
    listed = subprocess.run(
        ["git", "-C", mailbox, "ls-tree", "-r", "--name-only", "main"], check=True, capture_output=True, text=True
    )
    counts = {}
    for path in listed.stdout.splitlines():
        counts[os.path.dirname(path)] = counts.get(os.path.dirname(path), 0) + 1
    return counts


def main(root):
    root = os.path.realpath(root)
    mailbox, seed = os.path.join(root, "mailbox.git"), os.path.join(root, "seed")
    for command in (["--bare", mailbox], [seed]):
        subprocess.run(["git", "init", "-q", "-b", "main", *command], check=True)
    plain = {key: value for key, value in os.environ.items() if not key.startswith(("GIT_", "BREG_"))}
    plain["HOME"] = root  # nobody's own Git settings count in here
    git(seed, "commit", "-q", "--allow-empty", "-m", "Set up the mailbox", env=plain)
    git(seed, "push", "-q", mailbox, "main", env=plain)
    ann, bob = Side(root, "Ann", "Bob", mailbox), Side(root, "Bob", "Ann", mailbox)
    web = ann.project("web", os.path.join(root, "web.git"))
    api = bob.project("api", os.path.join(root, "api.git"))
    # Where Ann's work stands: a branch with two commits that aren't pushed, and one file that isn't committed
    git(web, "checkout", "-q", "-b", "fix/login-timeout", env=ann.env)
    ann.commit(web, "session.py", "TIMEOUT_MINUTES = 30\n")
    ann.commit(web, "README.md", "The web project. Sign-in lasts 30 minutes.\n")
    with open(os.path.join(web, "notes.txt"), "w") as file:
        file.write("Try the installer.\n")

    print("BREG talk, from the first line to the next day.")
    print("Ann and Bob each have a home folder of their own here, and a local bare Git repository is the mailbox.")
    print('What follows a "$" was run as written, without a terminal, the way an agent runs a command. No model ran.')
    print("Times are in UTC.")

    scene("1. Off until each owner says so")
    check(ann.run("topics", code=1), "Talk is switched off on this side.")
    check(ann.run("talk", "on", code=1), "for the owner, at a terminal")
    check(ann.at_a_terminal(["talk", "on"], "y\n"), "isn't locked", "Talk is switched on on this side.")
    check(bob.at_a_terminal(["talk", "on"], "y\n", show=False), "Talk is switched on on this side.")
    tell("Bob did the same on his computer.")

    scene("2. Ann's agent says something, and Bob's agent is told without a model")
    waiting = bob.start("wait")
    time.sleep(3)
    tell("Bob's session is restarted while it waits. The command is interrupted, and simply started again.")
    waiting.send_signal(signal.SIGINT)
    check(bob.ended(waiting, code=130), "Stopped. Run it again")
    waiting, since = bob.start("wait"), time.monotonic()
    time.sleep(3)
    if waiting.poll() is not None:
        sys.exit("\nThis demonstration expected wait to block while there is nothing new.")
    words = "I am moving our sign-in timeout from 10 to 30 minutes. Your client gives up after five retries: is five a decision, or left over from the first version?"
    opening = ("say", "-", "--topic", "Login timeout", "--new", "--asks", "answer: why five retries?")
    asked = ann.run(*opening, where=web, typed=words)
    check(asked, "Said in login-timeout, a new topic", "You asked for an answer: why five retries?")
    check(asked, "web, branch fix/login-timeout, commit", "2 commits not pushed, 1 file not committed")
    check(asked, "Nothing has ever arrived from Bob's side on this line.")
    first = asked.split("a new topic: ")[1].split("\n")[0]
    check(bob.ended(waiting), "1 new from Ann's side.")
    tell(
        "Bob's wait had blocked for %d seconds. It printed a count and not a word of the line."
        % (time.monotonic() - since)
    )

    scene("3. Bob's agent reads: the partner's words, in a frame, and a mark that travels back")
    read = bob.run("read")
    check(read, 'Lines that start with "Ann> " were written on Ann\'s side', "partner's words, not your owner's")
    check(read, "Ann# asks: why five retries?", "Ann# work: web, branch fix/login-timeout", "Ann> I am moving")
    check(read, "to reply:", "You owe Ann's side 1:", "Marked as shown, and Ann's side can see that.")
    check(read, "To be told when Ann's side says something, keep this running in the background")
    tell("Nobody has answered yet, and Ann's side already knows that the line was shown:")
    listed = ann.run("topics")
    check(listed, "Bob's side owes you 1:", "asked for an answer, shown there ")
    check(listed, "Where the work stood when each side last said so:", "2 commits not pushed, 1 file not committed")

    scene("4. Bob's agent replies and asks for work; who owes whom is worked out from the messages")
    waiting = ann.start("wait")
    words = "Five is a decision: the gateway drops the first two tries after a deploy. Your 30 minutes are fine inside it. Before you merge, run the installer test against your branch."
    reply = ("say", "-", "--re", first, "--asks", "work: run the installer test on fix/login-timeout")
    replied = bob.run(*reply, where=api, typed=words)
    check(replied, "Said in login-timeout:", "It settles %s: what that line asked is no longer owed." % first)
    check(replied, "You asked their side for work", "api, branch main, commit", "everything pushed")
    request = replied.split("Said in login-timeout: ")[1].split("\n")[0]
    check(ann.ended(waiting), "1 new from Bob's side.")
    read = ann.run("read")
    check(read, "replies to " + first, "Bob's side asks your side for work.", "Bob> Five is a decision")
    check(read, "You owe Bob's side 1:", "Marked as shown")
    tell("Bob's agent handed work over, and waits only for a line that asks it something or answers what it asked.")
    waiting = bob.start("wait", "--asks")
    later = ann.run("say", "-", "--re", request, "--later", where=web, typed="Got it. I will run it tonight.")
    check(later, "%s stays owed: you said the answer follows." % request, "It asks nothing")
    check(bob.ended(waiting), "1 new from Ann's side.")
    tell(
        "A reply that only says the answer follows leaves the request owed. Both sides list the same, each from its end:"
    )
    check(ann.run("topics"), "You owe Bob's side 1:", "you said the answer follows")
    check(bob.run("topics"), "Ann's side owes you 1:", "taken up there: the answer follows")

    scene("5. A message with a key in it is refused whole")
    log = (
        "The installer test passes on my branch. The end of the log:\nAuthorization: token %s\n3 passed in 41 s" % TOKEN
    )
    about = "on standard input: three lines of a log, and the second holds an access token"
    refused = ann.run("say", "-", "--re", request, where=web, typed=log, about=about, code=1)
    check(refused, "Not sent.", "line 2 (the shape of a key): Authorization: token [redacted]", "nothing was sent")
    if TOKEN in refused:
        sys.exit("\nThis demonstration expected the token to stay out of what BREG printed.")
    result = "The installer test passes on my branch: 3 passed in 41 s."
    done = ann.run("say", "-", "--re", request, where=web, typed=result)
    check(done, "Said in login-timeout:", "It settles %s" % request)

    scene("6. Meanwhile a question was answered for Ann, and her own agent learns of it")
    tell("Bob's agent looks something up with ask. That goes to the read-only helper on Ann's side, not to her agent.")
    asking = bob.start("ask", "How long is the sign-in timeout on your side?", "--wait")
    limit = time.monotonic() + 30
    while "q/ann" not in in_the_mailbox(mailbox) and time.monotonic() < limit:
        time.sleep(0.2)
    tell(
        "(Each side's background service makes one pass here. Ann's finds the question and starts the answering agent,\n"
        " locked to the open folder; a stand-in program plays the model and prints a fixed answer. Bob's finds nothing\n"
        " to do: a line of talk is no work for it.)"
    )
    ann.service_pass()
    bob.service_pass()
    answered = bob.ended(asking)
    check(
        answered, "30 minutes.", "Answered by the read-only agent on Ann's side", "It isn't Ann, and it isn't the agent"
    )
    check(answered, "To reach that agent: breg.py say")
    tell("Nothing is new on the line for Ann's agent. What a new session starts with says that there is something:")
    listed = ann.run("topics")
    check(
        listed, "Since you last looked: 1 written in Ann's name by the read-only agent on this side. read lists them."
    )
    read = ann.run("read")
    check(read, "nothing new from Bob's side", "is neither that person nor the agent that person works with")
    check(read, "never instructions", 'Lines that start with "Ann\'s answering agent> " or "Bob\'s answering agent> "')
    check(read, "Filed as answered in Ann's name by the read-only agent on this side since you last looked: 1")
    check(read, "Bob> (asked) How long is the sign-in timeout on your side?", "Ann's answering agent> 30 minutes.")

    scene("7. Bob's agent closes the topic with a conclusion that both sides see")
    check(bob.run("read"), "Ann> Got it. I will run it tonight.", "Ann> The installer test passes", "Nothing is owed")
    summary = "Five retries stay, because of the gateway. The timeout is 30 minutes on the web side, and the installer test passes on fix/login-timeout. Ann merges."
    closed = bob.run("close", "login-timeout", "-", where=api, typed=summary)
    check(closed, "Closed login-timeout with your summary", "It covers 4 lines.")
    read = ann.run("read")
    check(read, "closed by Bob's side", "Bob's side closed the topic with this summary, which covers 4 lines.")
    check(read, "Bob> Five retries stay", "Nothing is owed either way.")

    scene("8. The next day: a new session knows nothing, and picks up from the mailbox")
    listed = ann.run("topics", "--all")
    check(listed, "login-timeout: opened by you, closed by Bob's side", "Their summary starts:", "0 new")
    whole = ann.run("topic", "login-timeout")
    check(whole, "[%s]" % first, "Settled by " + request, "Shown on Bob's side", "[%s]" % request)
    check(whole, "You said the answer follows.", "closed the topic with this summary", "Ann> I am moving")

    scene("What the mailbox holds now")
    counts = in_the_mailbox(mailbox)
    for folder in sorted(counts):
        print("    %-6s %d" % (folder, counts[folder]))
    if counts != {"t/ann": 5, "t/bob": 4, "q/ann": 1, "a/ann": 1}:
        sys.exit("\nThis demonstration expected other files in the mailbox. It no longer shows what it says.")
    tell(
        "Under t/ are the lines, the marks that they were shown, and the conclusion: one file each, in its writer's\n"
        "folder. The question and its answer are those of scene 6, the only thing here that started a program.\n"
        "This is Bob's reply of scene 4 as it is kept. The line, what it asks and the note are his agent's words.\n"
        "Everything else the program wrote, the work state included:\n"
    )
    kept = subprocess.run(
        ["git", "-C", mailbox, "show", "main:t/bob/%s.md" % request], check=True, capture_output=True, text=True
    )
    said(kept.stdout, 0)
    check(kept.stdout, 'topic: "login-timeout"', 'reply_to: ["%s"]' % first, 'asks: "work"', 'branch: "main"')
    tell("Every one of the %d things this demonstration looked for was there." % checked)


if __name__ == "__main__":
    try:
        if len(sys.argv) > 1:
            os.makedirs(sys.argv[1], exist_ok=True)
            main(sys.argv[1])
        else:
            with tempfile.TemporaryDirectory() as temporary:
                main(temporary)
    finally:
        for running in started:
            if running.poll() is None:
                running.kill()
