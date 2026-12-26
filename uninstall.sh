#!/bin/zsh
# Turns BREG off: removes the hooks, stops the launchd agents, moves the app away. History and settings stay in
# ~/.breg.
home_dir="$HOME/.breg"
if [[ -d "$home_dir" ]]; then
  if ! mkdir -p "$home_dir/run"; then exit 1; fi
  # Removal can arrive while an update has already stopped the old jobs. Hold this through rollback too.
  if ! zmodload zsh/system || ! : >> "$home_dir/run/deploy.lock" ||
     ! zsystem flock -t 30 -i 0.1 "$home_dir/run/deploy.lock"; then
    echo "Couldn't get the BREG installation lock. Please try again." >&2
    exit 1
  fi
fi
/usr/bin/python3 "$home_dir/core/breg.py" hooks remove
for name in app serve; do
  launchctl bootout "gui/$(id -u)/app.breg.$name" 2>/dev/null
  mv "$HOME/Library/LaunchAgents/app.breg.$name.plist" "$home_dir/run/" 2>/dev/null
done
mv "$HOME/Applications/BREG.app" "$home_dir/run/" 2>/dev/null
echo "BREG is off."
