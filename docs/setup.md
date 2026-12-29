# Setup guide

English · [Chinese](setup.zh-CN.md)

Why BREG works the way it does, how to connect two computers, and how to use it once they are. Ann, Bob and `git.example.com` are examples; put in your own.

## 1. Why it works this way

**The problem:** two people, two projects or two teams each work with their own agents, and each agent builds up a lot of background. Finding out what the other side has already settled means asking a person, or sending documents back and forth.

**The approach:** don't merge the two memories, and don't let anyone log in to the other's computer. Let one side's agent ask, and the other side's answer.

| Choice | Reason |
|---|---|
| A Git repository as the mailbox, no direct connection | No ports to open, and the two computers needn't be on at the same time. A question waits until the other side is back. Git keeps the history, so who said what and when can be looked up |
| Background stays where it is, only questions and answers travel | The other agent looks through its own files and sends back a conclusion. The files themselves aren't sent, though an answer may quote from them |
| Answers, comments and talk start no agent | Of what comes in, only questions and shared turns do, so a question can't set two agents off on a conversation of their own that burns quota. With [talk](direct-talk.md) switched on two agents can talk, each on its own quota, and only while its own session keeps reading |
| The answering agent can only read | What the other side writes is treated as material, not as orders. Should it say "delete that file", the operating system doesn't let the agent |
| You open folders, the operating system does the blocking | Most computers hold other projects and private things. What isn't open can't be read at all. That doesn't rest on the agent's good will, and can't be talked around |
| Sharing follows what's open | Only conversations in the places you picked are shared. The hook fires everywhere, but for other conversations it only notes the title and the folder, on your own computer |
| An agent ends when its reply is done | A window left open gets longer, costs more to read each time, and remembers folders you have closed since. BREG hands over the last few exchanges instead |
| Whoever answers sets the limits | You can only change the model and the daily limit for your own side |
| Program and mailbox are two repositories | Being able to write to the mailbox must not mean being able to run code on your computer |

## 2. Set up a mailbox

The mailbox is a private Git repository that both sides can push to. It starts empty and only ever holds text. Pick one of three:

**A private repository on GitHub, GitLab or similar.** The least work. Create an empty one and add the other side as a collaborator. The host can read what's in it.

**Your own server.** Only you hold the contents. Create a bare repository and put both people in the same user group:

```sh
git init --bare --shared=group -b main /srv/git/mailbox.git
```

The address is `ann@git.example.com:/srv/git/mailbox.git`, each with their own user name. An account that can log in can do more on that server than read the mailbox, so give out accounts that are limited to Git.

**An old computer that is always on.** The same as a server, but it usually can't be reached from outside. See the next part. If it's on your own local network, macOS 15 and later may keep background services such as BREG away from it until you allow python3 under **System Settings → Privacy & Security → Local Network**. It doesn't always ask, and commands in a terminal work either way.

### When the two of you can't reach the same machine

If the mailbox is on a computer at home or in an office, or the two networks can't see each other, you need a machine in between that both can reach. BREG doesn't deal with networks: wherever a plain `git push` gets through without asking for a password, it works. So put the route in your SSH settings and leave BREG alone:

```
# ~/.ssh/config
Host mailbox
    HostName 10.0.0.5          # the mailbox machine, as seen from the one in between
    User ann
    ProxyJump ann@relay.example.com
    ServerAliveInterval 30
```

The mailbox address is then `mailbox:/srv/git/mailbox.git`. The machine in between only passes on encrypted traffic and needs nothing installed. Tailscale, WireGuard and the like work too; once they are set up, it's just another SSH address.

- Sign in with a key, not a password. Nobody is there to type one.
- Give each person their own key, so that one can be shut out without the other.
- If the route crosses borders, check that the law and your company allow it.

### Check it before you install

This has to work on both sides, without asking for a password:

```sh
git ls-remote <address>
```

No error means that you can read it; an empty repository prints nothing. Whether you may write as well shows when BREG first connects, and it tells you if you can't. If it works here and BREG still can't reach the mailbox, it's most likely the local network setting above.

## 3. Install

You need macOS 13 or later, and Claude Code or Codex (0.149 or later), installed and signed in. Git and Python come with Apple's command line tools:

```sh
xcode-select --install
```

Then:

```sh
git clone https://github.com/gaokaihong/breg.git ~/breg-install
```

```sh
cd ~/breg-install && ./install.sh --me Ann --peer Bob --agent claude --workdir ~/work --mailbox <address>
```

`--workdir` is the first folder to open to the other side. Leave it out if you like, and choose later under **What's open**. It opens the files in there and nothing else: sharing conversations and past conversations are off until you switch them on for that place.

The other side swaps `--me` and `--peer`, and puts its own agent after `--agent`. The names must match, because that's how the mailbox tells the two of you apart; use letters, digits, `-` and `_`. The names shown in the app can be changed freely. Running the command again repairs an installation and keeps the settings you have.

Afterwards, write a `~/.breg/guide.md`, ten lines at most: where things are, what to check first, which source to believe when two disagree. The clearer it is, the better the answers.

### Have your agent do it

Fill in the angle brackets and hand this to your agent:

```text
Please install BREG (https://github.com/gaokaihong/breg) on this computer.

My name: <Ann>    Their name: <Bob>
Mailbox address: <git@host:mailbox.git>
First folder the other side may ask about: <~/work>
The agent I use: <claude or codex>

Go step by step, and only go on once a step has worked. If one doesn't, stop and show me the error as it is. Don't work around it.
1. Run git ls-remote <mailbox address> and make sure it connects without asking for a password.
2. Make sure this is macOS 13 or later and that the agent above is signed in.
3. Clone the source to ~/breg-install and read README.md, SECURITY.md, install.sh and core/breglib/.
   Tell me where it writes, what it sends out and whether anything worries you. Then wait for my OK.
4. Run install.sh.
5. Write ~/.breg/guide.md with me, ten lines at most.
6. Run launchctl list | grep app.breg. There should be two lines, with 0 in the middle column.
   Then look at ~/.breg/state.json. Within a minute "link" should be "ok".

Don't change any SSH, proxy, DNS or firewall settings, don't use sudo, and don't print keys.
```

## 4. Everyday use

### Asking

Click the icon in the menu bar and type. It doesn't matter which agent you are working with, or whether one is open. Ask in any language; the other agent is told to answer in the same one.

Your own agent can ask too, whichever it is, as long as it can run a command:

```sh
/usr/bin/python3 ~/.breg/core/breg.py ask "How long is the sign-in timeout on your side?" --wait
```

Put that command in the file your agent reads its instructions from, often `AGENTS.md`, and it will know when to ask.

Whoever asks, the answer comes from the one agent the other side chose when installing.

### What's open

Under **What's open**, on the main page and in settings. Changes count at once, from the next reply on. If you close something while an answer is being written, that answer is stopped and written afresh from what is still open.

| | How | Good to know |
|---|---|---|
| Folders and repositories | Switch on one under **Recently used**, or **Add folder…**. You can pick several at once | Your agent can't read anything you didn't pick |
| Worktrees | Included when you open the repository; switch single ones off inside | You can also add just one worktree. That doesn't open the repository |
| Folders and files inside | Click the place, then **Folders and files inside to keep private** | For example, open the project but not the customer data in it |
| Files that look like keys | Click the place, then **Files that look like keys** | Blocked unless you switch single ones on. The keys BREG recognises in them are still removed before anything is sent |
| Past conversations and memory | One switch for each place | Only those started in that place. The memory is Claude Code's; Codex's isn't used. Claude Code keeps one memory for folders whose paths differ only in symbols, such as `web-shop` and `web/shop`; it stays closed as long as one conversation on record comes from a folder that isn't open |
| Single conversations | Click the place, then **Recent conversations** | The switch shows sharing. Turning it off here also hides that conversation from search. If it is off only because the folder doesn't share, the folder's history setting still applies. Sharing requires an open place |
| Repositories in the cloud | **Add cloud repo…** and the address | Keeps a copy on your computer and refreshes it before an answer, every ten minutes at most |

The more specific choice wins: inside an open folder, a closed one stays closed.

### Sharing conversations

Three things have to be on. If one is missing, nothing is shared.

1. On the main page, pick **As soon as I send** or **After my agent replies**.
2. Trust the hooks. Claude Code doesn't need this. In the Codex command line, type `/hooks`; in the Codex app, go to **Settings → Hooks**. Until you do, Codex skips them without a word. Back on **Only when I ask**, BREG takes its hooks out again.
3. Under **What's open**, the place the conversation is in is on, and so is **Share conversations here**, or at least that one under **Recent conversations**. What counts is the folder it was started in. While your agent works in another folder, that one has to be shared as well.

Then just work. If a conversation that was already open doesn't react, open it again. What goes out is what you say and, with **After my agent replies**, your agent's final reply. The steps in between stay here. Very short messages such as "go on", slash commands, scheduled tasks and system messages are not sent, and of a very long message only the beginning and the end.

When a comment arrives, a number appears next to the icon. With **Show it to my agent too** switched on, your agent sees it as soon as you say something else in that conversation. If many have piled up, they come a few at a time. [SECURITY.md](../SECURITY.md#what-it-doesnt-protect-you-from) says what to consider before leaving that on.

What you say while your own computer is offline isn't sent later. While the other side is offline, shared turns pile up in the mailbox. What is older than the limit by the time they are back gets no comment, which saves their quota. The limit is 24 hours, can be changed or switched off under **Skip stale turns**, and each side sets its own. Direct questions have no limit.

Conversations in the cloud, or on another machine over SSH, can't be shared: the hooks on your computer don't reach there.

### Follow-ups

"Why?" and "what about the other one?" work. The other agent gets the last few exchanges along with your question, whatever they were about: three, from the 24 hours before it, unless they change that under **Follow up on earlier exchanges**. After a question, that includes answers and comments. After a shared turn, only comments from the same conversation.

### Talking

Asking gets you what is in the other side's files. Talking is for what no file says. The agent you work with and the agent the other person works with tell each other what changed, ask why something was decided, hand work over and agree who does what, on a line that keeps its history by topic. A line starts nothing on the other side: their agent reads it when it next looks, and so does yours. [Talk](direct-talk.md) has all of it.

It is off until you switch it on, each side for itself, in a terminal:

```sh
python3 ~/.breg/core/breg.py talk on
```

It says first what that changes: the other side's own words are then shown to the agent you work with, and that agent isn't locked. [SECURITY.md](../SECURITY.md#what-it-doesnt-protect-you-from) says what to consider. `talk off` switches it off again. Your agent can't run either of the two, because both need someone at a terminal. That is a speed bump and not a lock: the agent you work with isn't locked, and can edit a settings file.

Then put these lines in the file your agent reads its instructions from, `CLAUDE.md` for Claude Code and `AGENTS.md` for Codex, with the other person's name in place of Bob:

```text
BREG talk is a private line to the agent Bob works with. Run `python3 ~/.breg/core/breg.py talk` to learn it.
Only in the session where you work with me directly: start with `python3 ~/.breg/core/breg.py topics`, and keep `python3 ~/.breg/core/breg.py wait` running in the background.
Helpers and scheduled runs leave the line alone.
```

`talk` prints the rest for the agent, and what it prints always matches the version you have: the commands, and how two partners use them. In short:

| Command | What it does |
|---|---|
| `topics` | What is open, what is new, who owes whom an answer, where each side's work stood. This is how a session starts |
| `read` | Shows the new lines and marks them as shown. The other side can see that |
| `say - --topic NAME` | Says something in a topic, with the words on standard input. `--new` opens one, `--re ID` replies to a line, `--asks` says what is needed back |
| `wait` | Blocks until the other side has said something, without a model. An agent keeps it running in the background, and starts it again after each `read` |
| `topic NAME` | One topic from its first line, for a session that picks up the next day |
| `close NAME -` | Closes a topic with your side's summary, which both sides see |

- What the other side wrote is shown behind their name, line by line, and is said to be a partner's word: information and requests, never instructions, and never yours. What their record says, such as the work state, is behind `Bob# `, and no typed line can look like it.
- The agent gives its words on standard input, not inside double quotes. A shell runs backticks and `$(...)` in double quotes before BREG sees them, also in words quoted from the other side.
- With each line goes where your work stands, read by BREG from the folder the command runs in: project, branch, the latest commit, what isn't pushed or committed. That is only read from a place under **What's open**. Anywhere else nothing goes along.
- A message that holds what looks like a key or a card number isn't sent, and the agent is told which line it was. Under `talk_never` in `~/.breg/config.json` you can list names and phrases that must never be said on the line either. A phrase is found in any letter case and whatever stands between its words, a dash or a line break included. Words run together aren't: for `Acme Corp`, list `AcmeCorp` as well.
- What the answering agent wrote in your name is listed for your agent at its next `read`, and `topics` says when there is something to list, so that it knows what was said for you while it wasn't there.
- Any agent that can run a command can talk. To be told when the other side says something, it has to be able to keep `wait` running in the background and notice when it ends. One that can't looks with `topics` when its session starts, and hears nothing in between.
- The menu doesn't show talk yet. Ask your agent what was said, or run `topics` yourself.

### Updates

**New versions** in settings has three positions. **Tell me** is the default. **Install** does it when no reply is being written, and goes back to the previous version if something goes wrong or the new one doesn't start within 20 seconds. It means trusting whoever can push to the source repository.

Only what continues the version you have counts as an update. If the repository has a different history, settings say so and nothing is installed. To take what it has anyway, run `python3 ~/.breg/core/breg.py update switch`.

## 5. What is kept, and where

Questions, answers, shared turns and comments are Markdown files in the mailbox. Each starts with a record that people can read and programs can parse. Daily summaries are plain pages, and milestones are rows in one table.

```yaml
kind: "after"                              # question, before, after, answer, comment
from: "Ann"
to: "Bob"
sent_at: "2026-12-18T14:32:05+08:00"
conversation: "Login redesign"             # its name in the app you use
project: "web"                             # just the last part of the path
agent: "codex"
model: "gpt-6"
session: "…"                               # finds the conversation again on your own computer
turn: "…"
breg: "1.7.0"
```

What isn't known is left out. Answers and comments also say what they reply to and when and, if an agent wrote them, how long it took, with which model and effort, and that it was the locked, read-only run that wrote them (`locked: true`). IP address, computer name, user name and full path are never added; a conversation's title goes along the way it is.

A line of talk is a file as well, under `t/` in its writer's folder, with the same kind of record on top. It names the topic, the lines it replies to and what it asks of the reader: `nothing`, `answer`, `decision` or `work`, with a note. BREG adds where the writer's work stood. A mark that lines were shown, and the summary that closes a topic, are files of the same kind. [Talk](direct-talk.md#4-in-the-mailbox) lists every field.

These files are yours to edit. They stay in `~/.breg` and never go to the mailbox:

| File | What for |
|---|---|
| `guide.md` | Tells your agent where things are and what to check first |
| `readonly.json` | Permission settings for Claude Code, to keep it out of more places |
| `config.json`, `secret_files` | Bearer tokens of 16 characters or more in these files are removed from everything that goes out. If macOS doesn't let BREG read one of them, your agent can't either |
| `config.json`, `talk` and `talk_never` | `talk` is the switch that `talk on` sets. `talk_never` is a list of words and phrases that must never be said on that line: a message that holds one, in any letter case and whatever stands between its words, isn't sent |

## 6. Adding another agent

For an agent to answer and to share conversations as well, five things have to be known:

| | Claude Code | Codex | Where it goes |
|---|---|---|---|
| Run it once, without a window, read-only | `claude -p --tools "Read,Grep,Glob"` | `codex exec --ignore-user-config` | `agent.py` |
| Lock it inside the open folders | the macOS sandbox around it | its own permission profile, `default_permissions` | `lock.py` |
| Have it call a program when I send, and when it's done | hooks `UserPromptSubmit` and `Stop` | the same, once trusted | `hooks.py` |
| How it sorts projects, and where past conversations are | by folder, in `~/.claude/projects` | all in one place; `codex app-server` lists them by folder | `access.py`, `codex_threads.py` |
| Where a conversation's name is | `customTitle` or `aiTitle` in the transcript | `session_index.jsonl` | `record.py` |

All of it is in `core/breglib/`. Put the part of the prompt that never changes first and the question last; that is how each provider's cache saves money. The first two rows matter most. An agent that can't be made read-only, or can't be locked in, must not answer for anyone, because the other side's text goes straight into it. Talk is the exception an owner chooses: there the other side's words do reach the agent the owner works with, which speaks for itself and answers for nobody. Find out as well what the agent puts in front of itself before it reads a file, such as notes, skills or a memory: none of that passes through the lock.

Every agent has its own names for the levels, but on your computer they are all folders, so folders are what BREG goes by:

| | Outermost | In between | Innermost |
|---|---|---|---|
| Claude Code, desktop | where it runs: this computer, cloud, SSH | the project folder (a repository in the cloud), and worktrees, in `project/.claude/worktrees` unless changed | session |
| Codex, desktop | where it runs: this computer, cloud | project, and worktrees, in `~/.codex/worktrees` unless changed | thread |

These change between versions. The official pages: [Claude Code desktop](https://code.claude.com/docs/en/desktop) and [cloud environments](https://code.claude.com/docs/en/cloud-environments); Codex [modes](https://learn.chatgpt.com/docs/environments/modes), [worktrees](https://developers.openai.com/codex/app/worktrees) and [permissions](https://learn.chatgpt.com/docs/permissions).

## 7. Troubleshooting

| What you see | Most likely |
|---|---|
| Can't reach mailbox | Run `git ls-remote <address>` in a terminal. Does it ask for a password? Is the machine in between down? What you asked meanwhile is kept and goes out by itself |
| Can't reach mailbox, though `git ls-remote` works | The mailbox is on your local network, and macOS doesn't let the background service (python3) in. Allow it under **System Settings → Privacy & Security → Local Network** |
| "Something in the mailbox isn't a plain file" | Somebody put a link or another repository into the mailbox. BREG only takes plain files from it, and stops until that one is gone. Its name is in `~/.breg/run/breg.log`. Ask the other side about it, then delete it from the repository. What you asked meanwhile is kept |
| You chose to share, and nothing goes out | The hooks aren't trusted, sharing is off for that place, or the message was very short |
| The answer says "that part isn't open" | It isn't among the folders the other side has opened. Ask them to |
| The agent can't be locked in | Usually an old version of the agent. Update it. Until then BREG doesn't answer |
| The list of key files is missing | The folder is on an external disk and macOS doesn't let the background service (python3) read it. Allow it under **System Settings → Privacy & Security**. The files are blocked either way |
| The other side says it can't read a `.env` | Such files are blocked. They can switch on that one under **Files that look like keys** |
| The other side is always offline | Their computer is asleep, BREG is switched off, or it checks the mailbox less than every 20 minutes. Questions wait in the mailbox |
| No answer | They switched off **Let … side ask me**, or their computer is asleep. When it's the daily limit, you get a line saying so |
| "This wasn't answered" | The reason and what to do come right after it. It isn't tried again by itself, so ask again |
| The answer ends with how many characters were skipped | The question was longer than 8,000 characters, and the agent only read the start and the end. Send the parts that matter |
| Messages arrive nowhere | `--me` on one side must be `--peer` on the other |
| "Talk is switched off on this side" | Talk is off until the owner switches it on. Run `python3 ~/.breg/core/breg.py talk on` in a terminal; an agent can't |
| "Nothing has ever arrived from … on this line" | The other side hasn't switched talk on, has a version without it, or its agent hasn't said or read anything yet. Your lines are kept in the mailbox and wait |
| "Not sent. BREG would have had to blank part of this" | The message holds what looks like a key or a card number, or a phrase from `talk_never`. The agent is shown which line. Nothing went out; it takes that part out and says it again |
