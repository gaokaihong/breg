#!/bin/zsh
# Installs BREG on macOS. Each side runs this once on its own computer; later updates are one click in settings.
#
#   ./install.sh --me Ann --peer Bob --mailbox git@host:mailbox.git --agent claude --workdir ~/work
#   ./install.sh --update      switch to the version already fetched (what the Update button runs)
#
#   --me / --peer   your name and theirs, ASCII only; the other side must mirror them
#   --mailbox       mailbox repo address, the same on both sides
#   --agent         your agent: claude or codex
#   --workdir       first folder to open up to the peer; optional, edit later under "What's open" in settings.
#                   Only its files: sharing conversations and past ones are switched on there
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

is_a_checkout() {
  local above
  above=$(git -C "$source_dir" rev-parse --show-prefix 2>/dev/null) && [[ -z "$above" ]]
}

# Everything that can be wrong with the options is found out before anything on this computer changes.
if [[ -z "$update" ]]; then
  if [[ ! "$me" =~ '^[A-Za-z0-9_-]+$' || ! "$peer" =~ '^[A-Za-z0-9_-]+$' || -z "$mailbox" || ! "$agent" =~ '^(claude|codex)$' ]]; then
    sed -n '2,11p' "$0" | cut -c3-
    exit 1
  fi
  # Mail is routed by lowercased names, so a case difference alone sends questions back to the writer.
  if [[ ! -f "$home_dir/config.json" && "${me:l}" == "${peer:l}" ]]; then
    echo "Choose two different names for --me and --peer. Letter case doesn't count." >&2
    exit 1
  fi
  # Settings look for updates in a clone of wherever this copy came from. A downloaded archive doesn't say.
  # Unpacked inside some other repository it would name that one's, so make sure that this is the top.
  origin=
  if is_a_checkout; then
    origin=$(git -C "$source_dir" remote get-url origin 2>/dev/null) || origin=
  fi
  if [[ -z "$origin" && ! -d "$home_dir/src/.git" ]]; then
    echo "This copy of BREG has no Git remote named origin, so it couldn't look for updates. Get it with git clone and run install.sh from there. Nothing was changed." >&2
    exit 1
  fi
fi

mkdir -p "$home_dir/run" "$agents_dir" "$HOME/Applications"
# Removal can arrive while an update has already stopped the old jobs. Hold this through rollback too.
if ! zmodload zsh/system || ! : >> "$home_dir/run/deploy.lock" ||
   ! zsystem flock -t 30 -i 0.1 "$home_dir/run/deploy.lock"; then
  echo "Couldn't get the BREG installation lock. Please try again." >&2
  exit 1
fi
# Only an explicit reinstall may undo an uninstall, never an update that started running late.
if [[ -n "$update" && -f "$home_dir/run/uninstalled" ]]; then
  echo "BREG was uninstalled. Skipping the update." >&2
  exit 1
fi

if [[ -z "$update" ]]; then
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
      git clone -q --no-checkout -c core.symlinks=false -- "$mailbox" "$box"  # BREG looks at it before it takes it
    fi
    git -C "$box" config user.name "$me"
    git -C "$box" config user.email "${me:l}@breg.local"
    main=$(git -C "$box" ls-remote origin refs/heads/main)
    if [[ -z "$main" ]]; then
      # Seed only an empty tree under the mailbox alias, even when a caller supplied another Git identity.
      unset GIT_AUTHOR_NAME GIT_AUTHOR_EMAIL GIT_COMMITTER_NAME GIT_COMMITTER_EMAIL
      tree=$(git -C "$box" mktree </dev/null)
      first=$(git -C "$box" commit-tree "$tree" -m "Set up the mailbox")
      git -C "$box" rev-parse --verify -q HEAD >/dev/null || git -C "$box" update-ref HEAD "$first" ""
      # A racing peer can win. A failed push without a main branch leaves a mailbox nobody can poll.
      git -C "$box" push -q origin "${first}:refs/heads/main" ||
        git -C "$box" ls-remote --exit-code origin refs/heads/main >/dev/null
    fi
  fi
  # Keep a separate source checkout; settings uses it to look for updates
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
    config["access"] = [{"path": env["WORKDIR"], "on": True, "listen": False, "history": False}]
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
  # Paths can contain XML metacharacters. Encode them as arguments, preserving every character.
  /usr/bin/python3 - "$label" "$keep_alive" "$home_dir/run/${label##*.}.err" "$@" \
    > "$agents_dir/$label.plist" <<'PYTHON' || return 1
import plistlib, sys
label, keep, log, *args = sys.argv[1:]
plistlib.dump({
    "Label": label, "ProgramArguments": args, "RunAtLoad": True, "KeepAlive": keep == "true",
    "ProcessType": "Interactive", "StandardErrorPath": log,
}, sys.stdout.buffer)
PYTHON
  launchctl bootstrap "$domain" "$agents_dir/$label.plist"
}

stop_all() {
  local name label job
  local -a stopped
  for name in app serve; do
    label="app.breg.$name"
    if launchctl bootout "$domain/$label" 2>/dev/null; then
      stopped+=("$label")
    elif launchctl print "$domain/$label" >/dev/null 2>&1; then
      # Missing at first install is fine. Replacing files under a job that is still registered isn't.
      echo "Couldn't stop $label. The installed files were left in place." >&2
      for job in "${stopped[@]}"; do launchctl bootstrap "$domain" "$agents_dir/$job.plist"; done
      return 1
    fi
  done
  sleep 1
}
start_all() {
  rm -f "$home_dir/state.json" || return 1  # the installer needs a fresh sign of life
  register serve true /usr/bin/python3 "$home_dir/core/breg.py" serve || return 1
  register app false "$app"
}
# A first report alone can come from a daemon that died on its first turn. Wait for another replacement
# of state.json within the same startup window, with both jobs still registered and the menu running.
is_up() {
  local last= current
  for _ in {1..20}; do
    sleep 1
    current=$(stat -f '%i-%m' "$home_dir/state.json" 2>/dev/null) || continue
    if [[ -n "$last" && "$current" != "$last" ]] && launchctl print "$domain/app.breg.serve" >/dev/null 2>&1 &&
       launchctl print "$domain/app.breg.app" | grep -q "state = running"; then
      return 0
    fi
    last=$current
  done
  return 1
}

app="$HOME/Applications/BREG.app/Contents/MacOS/BREG"
previous="$home_dir/previous"
# The update checkout can be ahead of what actually ran. Carry the revision with the core, even on rollback.
revision=
if is_a_checkout; then
  revision=$(git -C "$source_dir" rev-parse --verify HEAD 2>/dev/null || true)
fi
prepared=$(mktemp -d "$home_dir/run/install.XXXXXXXX")
trap 'rm -rf "$prepared"' EXIT
bundle="$HOME/Applications/BREG.app"
installed=
if [[ -d "$home_dir/core" && -f "$app" ]]; then installed=1; fi

prepare() {
  # The old pair stays usable if the disk fills or the package won't open.
  cp -R "$source_dir/core" "$prepared/core" &&
    print -r -- "\"$revision\"" > "$prepared/core/revision.json" &&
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
if [[ -z "$update" ]]; then rm -f "$home_dir/run/uninstalled"; fi
echo "Done. The BREG icon is in the menu bar now, and will be there every time you log in."
