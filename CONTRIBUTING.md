# Contributing

Bug reports, ideas and changes are welcome. For anything bigger than a small fix, open an issue first, so that you don't put work into something that doesn't fit. Security problems go [elsewhere](SECURITY.md#report-a-problem).

## How the code is laid out

```
core/breg.py      command line entry point
core/breglib/     the daemon
app/              the menu bar app (SwiftUI). Writes config.json, reads state.json, nothing else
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
| `updates.py`, `config.py` | new versions; settings |

## Trying a change

```sh
python3 -m unittest discover tests      # about three minutes, no network, no quota
uvx ruff check . && uvx ruff format .   # style
./build.sh                              # the app; Apple's command line tools are enough
python3 docs/screenshots.py /tmp/shots  # a picture of every page
```

The tests never touch a BREG you have installed. To run a second one by hand, point `BREG_HOME` at an empty folder with its own `config.json`, and use a mailbox made for the purpose.

## Conventions

- **Everything is in English**, except `app/translations` and pages ending in `.zh-CN.md`. Change a sentence in the app, the README or the guides, and its translation changes in the same commit. A test checks.
- **Comments say why**, and what the code is meant to guarantee, not what it does. Where a safer-looking shortcut has already gone wrong, say so, or someone will take it again.
- **The core runs on what macOS ships**: Python 3.9 and its standard library. Nothing to install.
- **What guards the user's files needs a test that fails without it.** That means `lock.py`, `process.py`, `access.py`, `keyfiles.py` and `redact.py`.
- **A test that stops programs must know its own.** Mark what you start, look before you stop anything, and set a limit. One of ours didn't, and took down everything else on the machine.
- **Commit messages** read `type: what changed`, with `feat`, `fix`, `docs`, `test`, `build` or `refactor`. That line is what people see under "Updates", so write it for them.
- **After a change in `app/`**, run `build.sh` and commit `dist/BREG.zip` along with it. Nobody else has to build anything.

By sending a change you agree that it is published under the [Apache License 2.0](LICENSE).
