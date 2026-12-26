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
  box="$home_dir/box"
  # A repair keeps its settings and its mailbox. Never change the alias or push local commits from it.
  if [[ ! -d "$box/.git" || ! -f "$home_dir/config.json" ]]; then
    if [[ -d "$box/.git" ]]; then
      # An interrupted first install can leave a clone but no settings. Don't silently pair it with another box.
      address=$(git -C "$box" config --get remote.origin.url)
      if [[ "$address" != "$mailbox" && ( ! -e "$mailbox" || "$address" != "${mailbox:A}" ) ]]; then
        echo "A different mailbox is already here. Check the address before installing." >&2
        exit 1
      fi
    else
      git clone -q -- "$mailbox" "$box"
    fi
    git -C "$box" config user.name "$me"
    git -C "$box" config user.email "${me:l}@breg.local"
    main=$(git -C "$box" ls-remote origin refs/heads/main)
    if [[ -z "$main" ]]; then
      # An existing checkout might contain unpublished work. Only seed an empty tree.
      tree=$(git -C "$box" mktree </dev/null)
      first=$(git -C "$box" commit-tree "$tree" -m "Set up the mailbox")
      git -C "$box" rev-parse --verify -q HEAD >/dev/null || git -C "$box" update-ref HEAD "$first" ""
      # A racing peer can win. A failed push without a main branch leaves a mailbox nobody can poll.
      git -C "$box" push -q origin "${first}:refs/heads/main" ||
        git -C "$box" ls-remote --exit-code origin refs/heads/main >/dev/null
    fi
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
stop_all
rm -rf "$previous"
mkdir -p "$previous"
[[ ! -d "$home_dir/core" ]] || mv "$home_dir/core" "$previous/"
[[ ! -d "$HOME/Applications/BREG.app" ]] || mv "$HOME/Applications/BREG.app" "$previous/"
put_in_place() {
  cp -R "$source_dir/core" "$home_dir/core" && ditto -x -k "$source_dir/dist/BREG.zip" "$HOME/Applications"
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
