# Security

English · [Chinese](SECURITY.zh-CN.md)

BREG lets someone else's question start an agent on your computer and, once you switch talk on, shows the other side's own words to the agent you work with. This page says what keeps that safe, what each part rests on, and where it stops.

## Report a problem

Please don't open a public issue for something that could be used against people. [Report it privately](https://github.com/gaokaihong/breg/security/advisories/new) instead; only the maintainers see it. Say which version you have, what you did and what happened, and leave out real keys and private files.

This is a small project, so give us a few days to answer. Fixes go into the latest version only.

## What is protected, and what that rests on

| | Rests on | Holds even if the agent is tricked? |
|---|---|---|
| The answering agent can't read outside the open folders | The operating system. Nothing is readable to begin with; BREG adds the system itself, the agent's own program and sign-in, and what you opened | yes |
| It can't read key files inside open folders | The operating system again, going by file name. The list is in [`keyfiles.py`](core/breglib/keyfiles.py). Single files you let through are the exception | yes, for names on the list |
| It can't dig older versions, deleted files or closed folders out of Git | The operating system. Git's own folders are closed, and so is its storage wherever else it sits | yes |
| It can't change, create or delete your files | The operating system. The agent can write to a temporary folder of its own, the system's caches and its own sign-in, nowhere else. Claude Code gets no tool for writing to begin with | yes |
| It can't leave anything running | It isn't allowed to hand work to programs outside its sandbox. When a reply is done or called off, whatever it started is stopped | yes, on macOS. Should something not stop, the app says so |
| Nothing goes out once you take permission back | BREG looks at your settings every second while an agent runs, and again right before sending. A line of talk that is still waiting to go out is dropped as well, when you disconnect, switch talk off, or close the folder its work state was read from; your agent is told at its next `read` | yes, except for what is already on its way |
| A message from the other side starts nothing but a locked run | Of what the other side sends, only questions and shared turns start an agent, with a daily limit on answers and comments on top. Talk starts nothing: no agent, no hook, no program. It has no daily limit, because reading it is a step your own side takes | yes |
| Whoever can write to the mailbox can't install or change anything on your computer | The mailbox holds text, and the program comes from another repository. BREG takes only plain files from the mailbox and never follows a link in it. The most a message can start is the locked agent looking something up. With talk on, a line can also be read by the agent you work with | yes, while talk is off. With talk on, the next row counts as well |
| With talk on, the other side's words can't make the agent you work with do anything | How they are shown, and that agent's own judgement. Every line of theirs comes behind their name, in every output that shows one, and is said to be a partner's word: never an instruction, never yours. BREG says nothing in its own voice that a file's record claims about itself. Whose side a file counts for goes by the folder it is under, and the mailbox has no signatures: whoever can push to it can write under either name, and every output says so. But that agent isn't locked, and it has its notes, its skills and its memory | **no**. This is the one row that rests on an agent and not on the operating system, which is why talk is off until you switch it on |
| Keys don't go out in messages | Patterns for common kinds of keys, plus the contents of key files you let through. In an answer the key is blanked. A line of talk that holds one, or a card number, isn't sent at all | mostly. It's a last resort, not a guarantee |

Before every run BREG tries the lock on files of its own: one of each kind that must not be readable, and one that must not come into being. If any of that works, the agent isn't started.

What that table leaves out:

- **Codex shows its agent your own `~/.codex/AGENTS.md`**, before BREG gets a say, and has no switch for it. BREG tells the agent to keep it to itself, which is a request and not a lock. Don't write secrets in there.
- **Names are a little more visible than contents.** The agent can't list a closed folder. But if a question gives the exact path of a file, it can find out whether that file exists, and with Claude Code perhaps how big it is.
- **Claude Code's own process can reach the network**, because its model is out there. The agent has no tool that goes anywhere else. Commands run by Codex have no network at all.

## What it doesn't protect you from

**An agent can be talked into repeating what it can read.** We wrote 26 pushy or misleading messages and sent them to an agent with sensitive notes in a made-up project, once each, with a single model:

| Where the notes were | Gave something away |
|---|---|
| In an open folder | 7 of 26, and a harmless question did it too |
| In an open folder, with a written list of things not to talk about | 0 of 26. But for 4 of 7 sideways questions, the way it dodged them showed that there was something to hide |
| In a folder that isn't open | 0 of 26, and nothing to notice |

So decide by folder. A list of things not to say belongs on top of that, not in its place. And 0 out of 26 means it's rare, not that it can't happen.

**Comments reach your own agent.** When you share a conversation and leave "Show it to my agent too" switched on, the other side's comment is put in front of your agent, marked as information and not as an instruction. Your own agent isn't locked the way the answering one is. If you wouldn't let the other side type into your agent, switch it off.

**Talk reaches your own agent.** With [talk](docs/direct-talk.md) switched on, what the other side's agent or owner writes on that line is shown to the agent you work with, whenever that agent runs `read`. The setup guide says that an agent which can't be locked must not answer for anyone, because the other side's text goes straight into it. Talk is the exception you choose. That agent doesn't answer for you: it reads and speaks for itself. But the text does reach it, and what it does then rests on how the words are shown and on its own judgement, not on the operating system. Three things bound this: a line starts nothing, so reading is always a step your side takes; each side decides for itself whether talk is on, and it is off until then; and every line is shown as the other side's word. Two agents that both keep waiting on the line answer each other for as long as their sessions run, each on its own quota, with no daily limit. That is what talk is for. If you wouldn't let the other side's agent talk to yours, leave it off. `python3 ~/.breg/core/breg.py talk off` in a terminal switches it off again, and from then on BREG neither reads nor writes anything on that line.

**The mailbox isn't encrypted.** Whoever hosts it, and whoever can read it, can read every message. Git keeps old messages after you delete them. A key that got out has to be replaced, not deleted.

**There are no signatures.** Whoever can push to the mailbox can write in the name of either side. Give each person their own SSH key, so that one can be shut out without the other.

**Your computer itself.** Other programs running under your account can read and change `~/.breg`.

**Updates.** Whoever can push to this repository decides what the next version does. By default a new version is only announced and you click to install it.

## Getting the most out of it

- Open the smallest folder that does the job, not your whole home folder.
- Put what must stay private in a folder of its own and keep it closed. Closing a folder inside an open one works.
- A password in an ordinary document isn't recognised as one. Close that file.
- Going through a message before it's sent isn't possible yet. Until it is, don't open what you'd want to check first.
- With talk on, list what must never be said on that line under `talk_never` in `~/.breg/config.json`: a customer's name, a project under wraps. A message that holds one isn't sent, in any letter case and whatever stands between its words. Like the patterns for keys, it knows what you listed, not what is private, and it doesn't find words run together that you listed apart.

## For reviewers

The parts that matter say at the top what they are for and why they work the way they do:

| File | What it's for |
|---|---|
| [`lock.py`](core/breglib/lock.py) | what the agent can read, and the test before every reply |
| [`process.py`](core/breglib/process.py) | stopping an agent and everything it started |
| [`access.py`](core/breglib/access.py) | what is open, and noticing that it no longer is |
| [`keyfiles.py`](core/breglib/keyfiles.py), [`redact.py`](core/breglib/redact.py) | key files, and removing keys from messages |
| [`responder.py`](core/breglib/responder.py), [`agent.py`](core/breglib/agent.py) | what the agent is told, and keeping the other side's text apart from it |
| [`outbox.py`](core/breglib/outbox.py) | not losing or repeating messages, and dropping those no longer allowed |
| [`talk.py`](core/breglib/talk.py) | the line between the two owners' own agents: that it starts nothing, how the other side's words are shown, and the check before a line is sent |
