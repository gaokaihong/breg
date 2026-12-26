#!/bin/zsh
# Installs BREG on macOS. Each side runs this once on its own computer; later updates are one click in settings.
#
#   ./install.sh --me Ann --peer Bob --mailbox git@host:mailbox.git --agent claude --workdir ~/work
#   ./install.sh --update      switch to the version already fetched (what the Update button runs)
#
#   --me / --peer   your name and theirs, ASCII only; the other side must mirror them
#   --mailbox       mailbox repo address, the same on both sides
#   --agent         your agent: claude or codex
#   --workdir       first folder to open up to the peer; optional, edit later under "What's open" in settings
set -e
# Like breg.py, keep an invoking project's checkout and index out of our own Git operations.
unset GIT_DIR GIT_WORK_TREE GIT_COMMON_DIR GIT_INDEX_FILE GIT_OBJECT_DIRECTORY
unset GIT_ALTERNATE_OBJECT_DIRECTORIES GIT_GRAFT_FILE GIT_SHALLOW_FILE
source_dir="${0:A:h}"
home_dir="$HOME/.breg"
agents_dir="$HOME/Library/LaunchAgents"
domain="gui/$(id -u)"
me= peer= mailbox= agent=claude workdir= update=

while (( $# )); do
  case "$1" in
    --me) me=$2; shift 2 ;;
    --peer) peer=$2; shift 2 ;;
    --mailbox) mailbox=$2; shift 2 ;;
    --agent) agent=$2; shift 2 ;;
    --workdir) workdir="${2:A}"; shift 2 ;;
    --update) update=1; shift ;;
    *) echo "Unknown option: $1"; exit 1 ;;
  esac
done

mkdir -p "$home_dir/run" "$agents_dir" "$HOME/Applications"

if [[ -z "$update" ]]; then
  if [[ ! "$me" =~ '^[A-Za-z0-9_-]+$' || ! "$peer" =~ '^[A-Za-z0-9_-]+$' || -z "$mailbox" || ! "$agent" =~ '^(claude|codex)$' ]]; then
    sed -n '2,10p' "$0" | cut -c3-
    exit 1
  fi
  [[ -d "$home_dir/box/.git" ]] || git clone -q "$mailbox" "$home_dir/box"
  git -C "$home_dir/box" config user.name "$me"
  git -C "$home_dir/box" config user.email "${me:l}@breg.local"
  # An empty repo has no main branch, so seed it with an empty commit. If the peer got there first, the daemon takes
  # theirs on its first check
  if [[ -z "$(git ls-remote "$mailbox" refs/heads/main)" ]]; then
    # The first commit must use the mailbox alias too, even when an agent runs the installer.
    unset GIT_AUTHOR_NAME GIT_AUTHOR_EMAIL GIT_COMMITTER_NAME GIT_COMMITTER_EMAIL
    git -C "$home_dir/box" commit -q --allow-empty -m "Set up the mailbox"
    git -C "$home_dir/box" push -q origin HEAD:main || true
  fi
  # Keep a separate source checkout; settings uses it to look for updates
  origin=$(git -C "$source_dir" remote get-url origin)
  [[ -d "$home_dir/src/.git" ]] || git clone -q "$origin" "$home_dir/src"
  if [[ ! -f "$home_dir/config.json" ]]; then
    ME=$me PEER=$peer AGENT=$agent WORKDIR=$workdir /usr/bin/python3 - <<'PYTHON'
import json, os
env = os.environ
config = {
    "side": env["ME"].lower(), "me_name": env["ME"],
    "peer": env["PEER"].lower(), "peer_name": env["PEER"],
    "harness": env["AGENT"], "connected": True, "mode": "ask", "access": [],
}
if env["WORKDIR"]:
    config["access"] = [{"path": env["WORKDIR"], "on": True, "listen": True, "history": True}]
if env["AGENT"] == "codex":  # start with Codex's own default model; change it in settings
    config["answer"] = {"model": "", "effort": "medium"}
    config["reflect"] = {"model": "", "effort": "low"}
with open(os.path.expanduser("~/.breg/config.json"), "w") as file:
    json.dump(config, file, ensure_ascii=False, indent=1)
PYTHON
  fi
fi

# Register a launchd agent. Args: name, keep alive?, command
register() {
  local label="app.breg.$1" keep_alive=$2
  shift 2
  {
    echo '<?xml version="1.0" encoding="UTF-8"?>'
    echo '<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">'
    echo "<plist version=\"1.0\"><dict><key>Label</key><string>$label</string><key>ProgramArguments</key><array>"
    for argument in "$@"; do echo "<string>$argument</string>"; done
    echo "</array><key>RunAtLoad</key><true/><key>KeepAlive</key><$keep_alive/>"
    echo "<key>ProcessType</key><string>Interactive</string>"
    echo "<key>StandardErrorPath</key><string>$home_dir/run/${label##*.}.err</string></dict></plist>"
  } > "$agents_dir/$label.plist"
  launchctl bootstrap "$domain" "$agents_dir/$label.plist"
}

stop_all() {
  for name in app serve; do launchctl bootout "$domain/app.breg.$name" 2>/dev/null || true; done
  sleep 1
}
start_all() {
  rm -f "$home_dir/state.json"  # whatever shows up next was written by the version we just started
  register serve true /usr/bin/python3 "$home_dir/core/breg.py" serve
  register app false "$app"
}
# The daemon reported in and the app is still running
is_up() {
  for _ in {1..20}; do
    sleep 1
    [[ -f "$home_dir/state.json" ]] && launchctl print "$domain/app.breg.app" | grep -q "state = running" && return 0
  done
  return 1
}

app="$HOME/Applications/BREG.app/Contents/MacOS/BREG"
previous="$home_dir/previous"
# The update checkout can be ahead of what actually ran. Carry the revision with the core, even on rollback.
revision=$(git -C "$source_dir" rev-parse --verify HEAD 2>/dev/null || true)
stop_all
rm -rf "$previous"
mkdir -p "$previous"
[[ ! -d "$home_dir/core" ]] || mv "$home_dir/core" "$previous/"
[[ ! -d "$HOME/Applications/BREG.app" ]] || mv "$HOME/Applications/BREG.app" "$previous/"
put_in_place() {
  cp -R "$source_dir/core" "$home_dir/core" &&
    print -r -- "\"$revision\"" > "$home_dir/core/revision.json" &&
    ditto -x -k "$source_dir/dist/BREG.zip" "$HOME/Applications"
}

if [[ -n "$update" && -d "$previous/core" && -d "$previous/BREG.app" ]]; then
  # An update may install with nobody watching. Whatever goes wrong, a full disk as much as a version that doesn't
  # start, must not leave them without one. "set -e" is off inside an if, so every step has to be chained to the next
  if ! { put_in_place && start_all && is_up }; then
    version=$(sed -n 's/^__version__ = "\(.*\)"/\1/p' "$source_dir/core/breglib/__init__.py")
    stop_all
    rm -rf "$home_dir/core" "$HOME/Applications/BREG.app"
    mv "$previous/core" "$home_dir/"
    mv "$previous/BREG.app" "$HOME/Applications/"
    print -r -- "{\"news\": [], \"at\": $(date +%s), \"failed\": \"${version:-?}\"}" > "$home_dir/run/update.json" || true
    start_all
    echo "The new version didn't start, so the previous one was put back."
    exit 1
  fi
else
  put_in_place
  start_all
fi
echo "Done. The BREG icon is in the menu bar now, and will be there every time you log in."
