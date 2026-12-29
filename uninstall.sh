#!/bin/zsh
# Turns BREG off: removes the hooks, stops the launchd agents, moves the app away. History and settings stay in
# ~/.breg.
home_dir="$HOME/.breg"
failed=0
# The core stays on disk for repair. Disable late hook calls before changing registrations.
if [[ -d "$home_dir" ]]; then
  if ! mkdir -p "$home_dir/run"; then exit 1; fi
  # Removal can arrive while an update has already stopped the old jobs. Hold this through rollback too.
  if ! zmodload zsh/system || ! : >> "$home_dir/run/deploy.lock" ||
     ! zsystem flock -t 30 -i 0.1 "$home_dir/run/deploy.lock"; then
    echo "Couldn't get the BREG installation lock. Please try again." >&2
    exit 1
  fi
  touch "$home_dir/run/uninstalled" || failed=1
fi
if [[ -f "$home_dir/core/breg.py" || -f "$home_dir/config.json" ]]; then
  /usr/bin/python3 "$home_dir/core/breg.py" hooks remove || failed=1
fi
for name in app serve; do
  job="gui/$(id -u)/app.breg.$name"
  # An absent job is already off. A refusal while it is still registered needs attention.
  if ! launchctl bootout "$job" 2>/dev/null && launchctl print "$job" >/dev/null 2>&1; then
    echo "Couldn't stop app.breg.$name." >&2
    failed=1
  fi
  plist="$HOME/Library/LaunchAgents/app.breg.$name.plist"
  if [[ -f "$plist" ]]; then mv "$plist" "$home_dir/run/" || failed=1; fi
done

if [[ -d "$HOME/Applications/BREG.app" ]]; then
  # An earlier uninstall may already have archived its copy. Never move a bundle into another bundle.
  archive="$home_dir/run"
  if [[ -e "$archive/BREG.app" ]]; then
    archive=$(mktemp -d "$archive/removed.XXXXXXXX") || exit 1
  fi
  mv "$HOME/Applications/BREG.app" "$archive/" || failed=1
fi
if (( failed )); then
  echo "BREG couldn't be fully removed. Check the errors above." >&2
  exit 1
fi
echo "BREG is off."
