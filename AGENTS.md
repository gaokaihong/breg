# For coding agents

Read [CONTRIBUTING.md](CONTRIBUTING.md) before you change anything, and the comment at the top of every file you touch. Those comments say what must keep holding.

- Don't run `install.sh` or `uninstall.sh` to try something out: they replace the user's own BREG. The tests run `install.sh` against a temporary home folder.
- Don't read or write `~/.breg`. It holds someone's real messages.
- Never stop a program because of its name or a check you made up. Stop only what you started and marked.
- Never loosen `lock.py` to make something work. If the agent can't start, find out which single path it needs. A new rule counts once the real lock has been seen to refuse, for Claude Code and for Codex.
- Python 3.9 and the standard library only. English only, except in `app/translations` and `*.zh-CN.md`.
- Before you say you're done: `python3 -m unittest discover tests`. After a change in `app/`, also run `./build.sh`.
- Don't commit or push unless you were asked to.
