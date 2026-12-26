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
  [[ -d "$home_dir/box/.git" ]] || git clone -q "$mailbox" "$home_dir/box"
  git -C "$home_dir/box" config user.name "$me"
  git -C "$home_dir/box" config user.email "${me:l}@breg.local"
  # An empty repo has no main branch, so seed it with an empty commit. If the peer got there first, the daemon takes
  # theirs on its first check
  if [[ -z "$(git ls-remote "$mailbox" refs/heads/main)" ]]; then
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
  } > "$agents_dir/$label.plist" || return 1
  launchctl bootstrap "$domain" "$agents_dir/$label.plist"
}

stop_all() {
  for name in app serve; do launchctl bootout "$domain/app.breg.$name" 2>/dev/null || true; done
  sleep 1
}
start_all() {
  rm -f "$home_dir/state.json" || return 1  # the installer needs a fresh sign of life
  register serve true /usr/bin/python3 "$home_dir/core/breg.py" serve || return 1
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
prepared=$(mktemp -d "$home_dir/run/install.XXXXXXXX")
trap 'rm -rf "$prepared"' EXIT
bundle="$HOME/Applications/BREG.app"
installed=
if [[ -d "$home_dir/core" && -f "$app" ]]; then installed=1; fi

prepare() {
  # The old pair stays usable if the disk fills or the package won't open.
  cp -R "$source_dir/core" "$prepared/core" &&
    ditto -x -k "$source_dir/dist/BREG.zip" "$prepared" &&
    [[ -f "$prepared/core/breg.py" && -x "$prepared/BREG.app/Contents/MacOS/BREG" ]]
}

remember_failure() {
  [[ -n "$update" ]] || return 0
  local version
  version=$(sed -n 's/^__version__ = "\(.*\)"/\1/p' "$source_dir/core/breglib/__init__.py" 2>/dev/null) || version=
  print -r -- "{\"news\": [], \"at\": $(date +%s), \"failed\": \"${version:-?}\"}" > "$home_dir/run/update.json" || true
}

activate() {
  # set -e is off inside an if. Even a failure moving the old pair must reach the recovery path.
  if [[ -d "$home_dir/core" ]]; then mv "$home_dir/core" "$previous/" || return 1; fi
  if [[ -d "$bundle" ]]; then mv "$bundle" "$previous/" || return 1; fi
  mv "$prepared/core" "$home_dir/" &&
    mv "$prepared/BREG.app" "$HOME/Applications/" &&
    start_all && { [[ -z "$update" ]] || is_up; }
}

if ! prepare; then
  remember_failure
  if [[ -n "$update" && -n "$installed" ]]; then
    echo "The new version didn't start, so the previous one was put back."
  else
    echo "Couldn't prepare the new version. The installed files were left in place." >&2
  fi
  exit 1
fi
rm -rf "$previous"
mkdir -p "$previous"
stop_all
if ! activate; then
  stop_all
  # Only replace a path that actually moved to the backup. The other one may still be the working copy.
  if [[ -d "$previous/core" ]]; then
    rm -rf "$home_dir/core"
    mv "$previous/core" "$home_dir/"
  fi
  if [[ -d "$previous/BREG.app" ]]; then
    rm -rf "$bundle"
    mv "$previous/BREG.app" "$HOME/Applications/"
  fi
  remember_failure
  if [[ -n "$installed" ]]; then
    start_all
    echo "The new version didn't start, so the previous one was put back."
  else
    # A failed first setup must not quietly start a service without its menu at the next login.
    for job in app serve; do
      plist="$agents_dir/app.breg.$job.plist"
      [[ ! -f "$plist" ]] || mv "$plist" "$home_dir/run/"
    done
  fi
  exit 1
fi
echo "Done. The BREG icon is in the menu bar now, and will be there every time you log in."
