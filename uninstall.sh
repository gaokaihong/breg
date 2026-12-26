#!/bin/zsh
# Turns BREG off: removes the hooks, stops the launchd agents, moves the app away. History and settings stay in
# ~/.breg.
home_dir="$HOME/.breg"
# The core stays on disk for repair. Disable late hook calls before changing registrations.
inactive=1
if [[ -d "$home_dir" ]]; then
  mkdir -p "$home_dir/run" && touch "$home_dir/run/uninstalled" || inactive=0
fi
/usr/bin/python3 "$home_dir/core/breg.py" hooks remove
for name in app serve; do
  launchctl bootout "gui/$(id -u)/app.breg.$name" 2>/dev/null
  mv "$HOME/Library/LaunchAgents/app.breg.$name.plist" "$home_dir/run/" 2>/dev/null
done
mv "$HOME/Applications/BREG.app" "$home_dir/run/" 2>/dev/null
(( inactive )) || exit 1
echo "BREG is off."
