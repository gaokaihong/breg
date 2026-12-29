# Changelog

Newest first.

## 1.7.0, not released yet

Taking permission back now works at once:

- Disconnecting, switching off replies, or closing a folder stops an answer in the making, along with the programs it started. Nothing of it goes out. Before, every one of these but disconnecting still sent the answer, and background programs kept running.
- The same goes for the daily summary when you switch it off.
- Closing a folder or taking it off the list also stops the conversations you had switched on one by one in it.
- An agent can no longer hand work to programs outside its sandbox.
- If BREG itself is killed or crashes, the next start stops what was left running.

The lock is stricter:

- For Claude Code it now starts from "nothing is readable". Before, some files outside the open folders could be read if your own settings allowed reading in general.
- The system itself keeps Claude Code from writing, as it did for Codex. Before, that rested on Claude Code alone.
- Everything Git keeps in open folders is closed, so that a closed folder or a deleted `.env` can't be dug out of it. The agent is told which branch each folder is on.
- A question that names one of your Codex skills no longer gets the agent the whole of it to read.
- Codex has to be version 0.149 or later. That has been so since 1.6.0; now BREG tells you when yours is older.
- Past conversations go by the folder they were started in. Before, folders with similar paths could be taken for one another, and so could any two with Chinese names of the same length.
- More kinds of keys are recognised, in filenames too.

Less is shared without you asking for it:

- Whether a conversation is shared goes by the folder it was started in. Before, it went by the folder the agent was in at that moment, so a private conversation could become a shared one on the way.
- `--workdir` opens the files in that folder. Sharing conversations there and searching past ones stay off until you switch them on. Installations you already have keep their settings.
- Back on **Only when I ask**, BREG takes its hooks out of your agent's settings.
- The installer stops before it changes anything when it can't tell where updates would come from.

The mailbox is trusted less:

- BREG takes only plain files from it. If there is a link or another repository in it, nothing is taken over, the app says so, and once it's gone everything goes on by itself.
- Before it reads or writes a message, BREG makes sure that the file really is inside the mailbox folder. Please update both sides.

Messages don't get lost:

- What can't be sent is kept and goes out by itself once the connection is back, once. Shared turns are the exception: what you said while offline isn't sent later.
- A power cut or a damaged mailbox folder no longer stops everything. BREG repairs it.
- Codex installed through npm answers again. Since 1.4.0 it couldn't, because the background service didn't find Node.
- Two questions in the same second no longer overwrite each other.
- A network that hangs no longer freezes the app.
- When many comments arrive at once, those that don't fit reach your agent with your next message. They used to be cut off.
- An update that fails halfway, for example because the disk is full, puts the previous version back.
- Only what continues the version you have is offered or installed as an update. Before, a repository that was behind could put an old version over a newer one.
- If this repository is ever replaced by a new one at the same address, BREG says so, and one command switches over.
- When the mailbox can't be reached, BREG says why in plain words over https too, not just over SSH, and when macOS keeps it out of the local network it says where to allow it.

The two agents you each work with can talk:

- `say`, `read`, `topics`, `topic`, `wait` and `close` are a private line between the agent you work with and the agent the other person works with, kept by topic in the mailbox, with its history. A line starts nothing on the other side: it is read when that agent next looks. [Talk](docs/direct-talk.md) has all of it.
- It is off until each owner switches it on, with `talk on` in a terminal. With it on, the other side's own words are shown to the agent you work with, which isn't locked. [SECURITY.md](SECURITY.md#what-it-doesnt-protect-you-from) says what that means.
- Each line says what it replies to and what it asks for. What was shown on the other side, who owes whom an answer and what is closed are worked out from the messages every time, the same on both sides.
- What the other side wrote is shown line by line behind their name, as a partner's word and never as an instruction. What their record says, such as the work state, has a mark of its own that no typed line can copy.
- A message that holds what looks like a key or a card number isn't sent at all. The same goes for a phrase you list under `talk_never`, whatever stands between its words.
- Each line says where the writer's work stands: project, branch, commit, what isn't pushed. BREG reads that from a folder that is open, and from nowhere else.
- `wait` blocks until the other side has said something, without a model, and can be stopped and started again at any time. `wait --asks` ends only for a line that asks something, or that answers what you asked. While it can't reach the mailbox it says so.
- Only the side that was asked settles a request, and `say` tells its writer what a reply settled. A question is taken back with `--withdraw`.
- A line that waits for the connection is taken back by disconnecting, by switching talk off, or by closing the folder its work state was read from, and by nothing else. The next `read` then says which line never went out.
- A topic that both sides close at the same moment stays open until one summary covers the other.
- An answer says in its record that the locked, read-only agent wrote it, `ask --wait` says so under the answer, and your own agent is shown at its next `read` what was answered in your name.
- `python3 tests/talk_demo.py` plays all of it between two made-up sides, with nothing installed.

And:

- Everything in the source and the documents is in English now. The app still comes in Chinese, and so do the [README](README.zh-CN.md) and the [setup guide](docs/setup.zh-CN.md).
- The answering agent writes in the language of the question. It used to answer in Chinese.
- It no longer says that something was noted down for its owner. Nothing ever was.
- **As soon as I send** leaves out scheduled tasks and system messages too, as **After my agent replies** already did.

## 1.6.1, 2026-12-26

- A question longer than 8,000 characters keeps its beginning and its end, and the answer says how much was skipped. It used to lose the end without a word.
- When there is no answer, you learn why (quota, sign-in, time) and what to do.
- Problems with the mailbox are explained in plain words.

## 1.6.0, 2026-12-19

- Files that look like keys are blocked even inside open folders. The app lists them, and you can let single ones through.
- A single file can be closed too.

## 1.5.1, 2026-12-19

- Fixed: the daemon could hang for good after Codex took too long to list past conversations.
- System messages and scheduled tasks are no longer shared as if you had said them.

## 1.5.0, 2026-12-19

- Follow-up questions work: a reply takes the last few exchanges into account.
- The part that is the same every time is paid for once, which brought the cost of a reply down to about a tenth.
- Updates can be installed automatically, announced, or not looked for. One that doesn't start is rolled back.

## 1.4.0, 2026-12-18

- Shared turns that waited too long, 24 hours by default, are skipped.
- Fixed: times were wrong when the two sides were in different time zones.

## 1.3.0 and 1.3.1, 2026-12-18

- You choose which folders, repositories and worktrees are open. The operating system blocks the rest.

## 1.2.0 to 1.2.4, 2026-12-18

- Every message records when, in which conversation and with which model it was written.
- Three sizes for the app, and a menu bar icon that uses less power.
- An empty repository can be used as the mailbox right away.
- Published under Apache 2.0, with a setup guide.

## 1.0.0 to 1.1.0, 2026-12-18

- The first version: ask, answer, share conversations, a menu bar app in English and Chinese, one command to install.
