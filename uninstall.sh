#!/bin/zsh
# Turns BREG off: removes the hooks, stops the launchd agents, moves the app away. History and settings stay in
# ~/.breg.
home_dir="$HOME/.breg"
/usr/bin/python3 "$home_dir/core/breg.py" hooks remove
for name in app serve; do
  launchctl bootout "gui/$(id -u)/app.breg.$name" 2>/dev/null
  mv "$HOME/Library/LaunchAgents/app.breg.$name.plist" "$home_dir/run/" 2>/dev/null
done
mv "$HOME/Applications/BREG.app" "$home_dir/run/" 2>/dev/null
echo "BREG is off."
