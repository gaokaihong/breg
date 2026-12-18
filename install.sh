#!/bin/zsh
# 安装 BREG。两个人各在自己的电脑上跑一次，之后的更新在挂件的设置页里点。
#
#   ./install.sh --me Ann --peer Bob --mailbox git@host:mailbox.git --agent claude --workdir ~/work
#   ./install.sh --update      换上已经取下来的新版本（设置页的“更新”调的就是它）
#
#   --me / --peer   自己和对方的名字，用英文；两边要正好相反
#   --mailbox       信箱仓库的地址，两边同一个
#   --agent         自己用的代理：claude 或 codex
#   --workdir       先开放哪个文件夹给对方问，可以不填，之后在设置的“开放范围”里加减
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
    *) echo "不认识的参数：$1"; exit 1 ;;
  esac
done

mkdir -p "$home_dir/run" "$agents_dir" "$HOME/Applications"

if [[ -z "$update" ]]; then
  if [[ ! "$me" =~ '^[A-Za-z0-9_-]+$' || ! "$peer" =~ '^[A-Za-z0-9_-]+$' || -z "$mailbox" || ! "$agent" =~ '^(claude|codex)$' ]]; then
    sed -n '2,11p' "$0" | cut -c3-
    exit 1
  fi
  [[ -d "$home_dir/box/.git" ]] || git clone -q "$mailbox" "$home_dir/box"
  git -C "$home_dir/box" config user.name "$me"
  git -C "$home_dir/box" config user.email "${me:l}@breg.local"
  # 空仓库没有 main 分支，先放一个空提交；对方抢先放了也没关系，之后会自动合上
  if [[ -z "$(git ls-remote "$mailbox" refs/heads/main)" ]]; then
    git -C "$home_dir/box" commit -q --allow-empty -m "建信箱"
    git -C "$home_dir/box" push -q origin HEAD:main || true
  fi
  # 另留一份源码，设置页用它看有没有新版本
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
if env["AGENT"] == "codex":  # 先用 Codex 自己的默认模型，之后在设置页改
    config["answer"] = {"model": "", "effort": "medium"}
    config["reflect"] = {"model": "", "effort": "low"}
with open(os.path.expanduser("~/.breg/config.json"), "w") as file:
    json.dump(config, file, ensure_ascii=False, indent=1)
PYTHON
  fi
fi

# 先停旧的，再换文件
for name in app serve; do launchctl bootout "$domain/app.breg.$name" 2>/dev/null || true; done
sleep 1
rm -rf "$home_dir/core" "$HOME/Applications/BREG.app"
cp -R "$source_dir/core" "$home_dir/core"
ditto -x -k "$source_dir/dist/BREG.zip" "$HOME/Applications"

# 登记开机自启。参数：名字、退出后要不要自动拉起、命令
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
register serve true /usr/bin/python3 "$home_dir/core/breg.py" serve
register app false "$HOME/Applications/BREG.app/Contents/MacOS/BREG"
echo "装好了。屏幕右上角会出现 BREG 的图标，以后开机自己起来。"
