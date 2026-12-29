# Contributing

Bug reports, ideas and changes are welcome. For anything bigger than a small fix, open an issue first, so that you don't put work into something that doesn't fit. Security problems go [elsewhere](SECURITY.md#report-a-problem).

## How the code is laid out

```
core/breg.py      command line entry point
core/breglib/     the daemon
app/              the menu bar app (SwiftUI). Writes config.json, reads state.json, runs breg.py for what you click
app/translations/ the app in other languages
tests/            run offline, with a fake agent and a temporary mailbox
docs/             setup guide, pictures and the script that takes them
```

| In `core/breglib/` | |
|---|---|
| `daemon.py` | the loop: looks at the mailbox, starts replies, writes `state.json` for the app |
| `mailbox.py`, `outbox.py` | sending and receiving; what hasn't gone out yet |
| `responder.py`, `agent.py` | writing a reply; running Claude Code or Codex |
| `access.py`, `places.py`, `keyfiles.py`, `codex_threads.py` | what is open, what could be, files that look like keys, past Codex conversations |
| `lock.py`, `process.py`, `redact.py` | keeping an agent in, stopping it, removing keys from messages |
| `hooks.py`, `record.py` | sharing conversations; the header on every message |
| `talk.py` | the line between the two owners' own agents: topics, lines, marks and summaries, and the commands for them |
| `updates.py`, `config.py` | new versions; settings |

## Trying a change

```sh
python3 -m unittest discover tests      # all of them: about 15 minutes, no network, no quota
python3 -m unittest discover -s tests -p test_talk.py   # one file; this one takes about 7 minutes
python3 -m unittest discover -s tests -k wait           # or only the tests with this word in their name
python3 tests/talk_demo.py              # talk between two made-up sides, as a transcript; nothing is installed
uvx ruff check . && uvx ruff format .   # style
./build.sh                              # the app; Apple's command line tools are enough
python3 docs/screenshots.py /tmp/shots  # pictures of the main pages
```

The tests never touch a BREG you have installed. To run a second one by hand, set both `HOME` and `BREG_HOME` to empty folders, and use a mailbox made for the purpose. `BREG_HOME` alone isn't enough: hooks, past conversations and the agent's sign-in are looked up under `HOME`.

## Conventions

- **Everything is in English**, except `app/translations` and pages ending in `.zh-CN.md`. Change a sentence in the app, the README or the guides, and its translation changes in the same commit. A test finds sentences without a translation and pages that no longer have the same parts. Whether both say the same is up to you.
- **Comments say why**, and what the code is meant to guarantee, not what it does. Where a safer-looking shortcut has already gone wrong, say so, or someone will take it again.
- **The core runs on what macOS ships**: Python 3.9 and its standard library. Nothing to install.
- **What guards the user's files needs a test that fails without it.** That means `lock.py`, `process.py`, `access.py`, `keyfiles.py` and `redact.py`. For a rule in `lock.py`, try it on the real lock of both agents and add a file to `PRACTICE_CLOSED`. Looking at the generated text isn't enough: one of ours was in the list, looked right and did nothing.
- **A test that stops programs must know its own.** Mark what you start, look before you stop anything, and set a limit. One of ours didn't, and took down everything else on the machine.
- **Commit messages** read `type: what changed`, with `feat`, `fix`, `docs`, `test`, `build` or `refactor`. That line is what people see under "Updates", so write it for them.
- **After a change in `app/`**, run `build.sh` and commit `dist/BREG.zip` along with it. Nobody else has to build anything.

By sending a change you agree that it is published under the [Apache License 2.0](LICENSE).
