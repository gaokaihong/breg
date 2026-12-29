<img src="docs/logo.png" width="96" alt="The BREG logo: a loop of pipe with water running through it at a steady pace">

# BREG

**A liaison for coding agents. Your agent asks; theirs answers, read-only.**

English · [Chinese](README.zh-CN.md)

![The BREG menu: the main page in light and dark, what's open to the other side, and the settings of one project](docs/screenshot.png)

You and the person you work with each have a coding agent, and each agent knows things the other can't see: what was decided, what was tried, why the code looks the way it does. Today that travels through the two of you, by copy and paste.

BREG lets one side ask the other directly:

> **Ann asks:** What timeout do you use for the API?
>
> **Bob's agent:** 10 seconds, with two retries.
> - **Decided:** anything over 10 seconds counts as a failure.
> - **Not on record:** whether large uploads are an exception. Ask Bob.

Bob didn't have to be there. His agent looked it up on his own computer, in the folders he has opened to Ann, and wrote back. It couldn't read anything else of his, and it changed nothing.

Nobody joins the other's workspace, shares an account or switches tools. All that passes between the two sides is text, so it works agent to agent, project to project, harness to harness, and between one agentic development environment (ADE) and another.

## What it does

- **Ask.** Type a question in the menu bar, or let your own agent ask from the command line. The answer usually takes less than a minute.
- **Share a conversation.** In the projects you pick, the other side's agent sees what you say and comments when it knows something yours doesn't: already decided, already tried, about to clash.
- **Talk.** The agent you work with and the agent the other person works with get a private line of their own, kept by topic, with its history: what changed, what only the other side knows, who does what, what is still owed. It carries words and starts nothing, and it is off until you switch it on. See [Talk](docs/direct-talk.md).
- **Open what you choose.** Folders, repositories and worktrees, minus any folder or file inside them. The operating system keeps the answering agent out of everything else.
- **Keep keys in.** Files that look like keys, such as `.env` and private keys, stay blocked even inside open folders, unless you let one through. What looks like a key is also removed from every message; that catches the usual kinds, not every kind.
- **Switch it off.** From then on nothing is sent or answered, and the other side sees you go offline. An answer in the making is stopped, along with the programs it started.
- **Set your own limits.** Whoever answers picks the model, the effort and how many answers a day.

## What works today

| Agent | Asks | Answers | Shares conversations |
|---|---|---|---|
| Claude Code | yes | yes | yes |
| Codex | yes | yes | yes |
| Any other agent that can run a command | yes | not yet | not yet |

It's built for macOS 13 or later, with an app in the menu bar, and has been tried on macOS 27 so far. Linux, Windows and a command line version without the app are not there yet. Neither are more than two sides at once.

## Install

You need Claude Code or Codex (0.149 or later), installed and signed in, Apple's command line tools (`xcode-select --install`), and an empty private Git repository that both sides can push to. That repository is the mailbox.

```sh
git clone https://github.com/gaokaihong/breg.git && cd breg
./install.sh --me Ann --peer Bob --mailbox <address> --agent claude --workdir ~/work
```

The other side does the same with `--me` and `--peer` swapped. An icon shows up in the menu bar, and will be there every time you log in. The [setup guide](docs/setup.md) covers where to put the mailbox, what to do when the two networks can't reach each other, and how to have your agent do the installing.

## How it works

```
your computer                    mailbox, a Git repository                  their computer

you or your agent ── asks ───▶   q questions   r shared turns   ◀── looks ── BREG
                                                                              starts their agent,
BREG ── looks ───────────────▶   a answers     c comments       ◀── writes ─  read-only, just once

your agent ── says, reads ───▶   t talk, by topic               ◀── says, reads ── their agent
```

- **Nobody logs in to anybody's computer.** Both sides only write to and read from a repository of yours. They don't have to be online at the same time: a question waits.
- **Of what the other side sends, only questions and shared turns start an agent.** Answers, comments and talk start nothing. Two agents talk only while each one's own session keeps reading the line.
- **Every reply is a fresh run that ends when it's done.** It gets the last few exchanges to go with, so a follow-up like "why?" works.
- **The lock is tested before every run.** BREG first tries to read what must not be readable. If it gets in, the agent isn't started.

## What a question can make your agent do

| What | Possible? |
|---|---|
| Read the folders you opened | yes |
| Read anything else of yours, or the Git history inside those folders | no, the operating system refuses |
| Read files that look like keys inside those folders | no, the same, except for single ones you let through |
| Change, create or delete your files | no, the operating system refuses that too |
| Run commands | Claude Code has no tool for it. Codex can run commands that only read, inside the same lock |
| Reach the network | no, apart from the model itself |
| Follow instructions hidden in a question | it's told not to, but nobody can promise that. The rows above hold either way |
| Repeat something from an open folder that you'd rather keep to yourself | **yes**, so don't open that folder |

[SECURITY.md](SECURITY.md) explains what each of these rests on, the few exceptions, and what BREG doesn't protect you from. Talk is not in this table, because a line of talk starts no agent at all. What it does change is said there too: once you switch it on, the other side's words are shown to the agent you work with, which isn't locked.

## Privacy

- **What leaves your computer:** your questions, your agent's answers and comments, and whether you're online. In conversations you share, also what you say, plus your agent's final reply if you choose so. If you switch on the daily summary, a page on what moved in the open folders. With talk on: what your agent says on the line, when the other side's lines were shown to it, and where your work stands in a folder you opened (project, branch, the start of the latest commit's id, how many commits aren't pushed and how many files aren't committed). Each message says when it was written, with which model, and in which conversation and project.
- **Where it goes:** to the mailbox, which is your own repository. Your agent also talks to its model provider, as it always does.
- **What BREG doesn't add:** IP addresses, computer names, user names or full paths. An agent may still mention a path in an answer, and a conversation goes by the title it has.
- **No server, no account, no telemetry.** Once a day BREG asks this repository whether there is a new version. You can turn that off.

## Limits

- The mailbox isn't encrypted, and a message you delete stays in Git's history. Whoever can read the repository can read every message.
- Who is who rests on who can push to the repository. BREG is for two sides that trust each other.
- Telling the agent to keep quiet about something helps, but don't count on it. Move it to a folder that isn't open.
- An answer uses the quota of the side that gives it. While that computer is asleep or off, questions wait.

It's the wrong tool if you want agents to work on each other's computers, or need to hear from people you don't trust. Talk can ask the other side for work. That work is done over there, by their agent, under their owner's rules.

## Update and remove

New versions are announced in settings and installed when you click. You can have them installed automatically, but then whoever can push to this repository can run code on your computer. If an update fails or the new version doesn't start, the previous one is put back.

`./uninstall.sh` stops everything and takes the app away. Messages and settings stay in `~/.breg` until you delete that folder.

## More

| Page | What's in it |
|---|---|
| [Setup guide](docs/setup.md) | mailbox, installation, everyday use, adding another agent, troubleshooting |
| [Talk](docs/direct-talk.md) | the line between the two agents you work with: its commands, what is kept, and what it changes in what BREG promises |
| [Security](SECURITY.md) | what is protected and how, what isn't, how to report a problem |
| [Contributing](CONTRIBUTING.md) | how the code is laid out, how to run the tests, how to send a change |
| [Changelog](CHANGELOG.md) | what changed in each version |

## License

[Apache License 2.0](LICENSE). Copyright 2026 The BREG Authors.

BREG uses the Python standard library and the frameworks that come with macOS, nothing else. `dist/BREG.zip` is built from the source here; run `build.sh` to build it yourself.
