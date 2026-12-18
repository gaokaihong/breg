#!/bin/zsh
# 停用 BREG：取下钩子、停掉自启、移走挂件。往来记录和设置留在 ~/.breg，不删。
home_dir="$HOME/.breg"
/usr/bin/python3 "$home_dir/core/breg.py" hooks remove
for name in app serve; do
  launchctl bootout "gui/$(id -u)/app.breg.$name" 2>/dev/null
  mv "$HOME/Library/LaunchAgents/app.breg.$name.plist" "$home_dir/run/" 2>/dev/null
done
mv "$HOME/Applications/BREG.app" "$home_dir/run/" 2>/dev/null
echo "已停用。"
