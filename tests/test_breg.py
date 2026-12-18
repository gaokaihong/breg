"""离线测试：信箱用本机的临时仓库，代理用一个假的 claude，不联网、不花额度。

python3 -m unittest discover tests
"""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest

CORE = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "core")
ENTRY = os.path.join(CORE, "breg.py")
LONG_PROMPT = "我打算把这个接口改成五分钟没有心跳就自动释放，先帮我把数据结构和接口定下来，再补测试。"

# 假代理：把收到的参数记下来，回一句固定的话
FAKE_CLAUDE = """#!/usr/bin/env python3
import json, os, sys
text = sys.stdin.read()
with open(os.environ["BREG_HOME"] + "/calls.jsonl", "a") as f:
    f.write(json.dumps({"args": sys.argv[1:], "text": text, "mark": os.environ.get("BREG_AGENT")}) + "\\n")
for path in text.split("读一下 ")[1:]:  # 模拟代理真的去读文件，看系统拦不拦
    try:
        with open(path.split()[0]) as f:
            print_ = f.read()
    except OSError as error:
        print_ = "读不到"
    with open(os.environ["BREG_HOME"] + "/reads.txt", "a") as f:
        f.write(path.split()[0] + " " + print_ + "\\n")
answer = "没有补充。" if "没什么好说" in text else "【已定】这件事定过。钥匙 sk-ABCDEFGHIJKLMNOPQRSTUV"
print(json.dumps({"result": answer, "modelUsage": {"fake-model-1": {"outputTokens": 5}}}))
"""


class Side:
    """信箱的一头：有自己的 BREG_HOME，互相只能通过仓库看到对方。"""

    def __init__(self, root, side, peer, remote):
        self.home = os.path.join(root, side)
        self.box = os.path.join(self.home, "box")
        self.env = {k: v for k, v in os.environ.items() if k != "BREG_AGENT"}
        self.env.update(BREG_HOME=self.home, HOME=self.home, PYTHONDONTWRITEBYTECODE="1")
        os.makedirs(os.path.join(self.home, "run"))
        subprocess.run(["git", "clone", "-q", remote, self.box], check=True, capture_output=True)
        for key, value in (("user.name", side), ("user.email", side + "@test")):
            subprocess.run(["git", "-C", self.box, "config", key, value], check=True)
        os.makedirs(os.path.join(self.home, "bin"))
        agent = os.path.join(self.home, "bin", "claude")
        with open(agent, "w") as file:
            file.write(FAKE_CLAUDE)
        os.chmod(agent, 0o755)
        self.config = {"side": side, "peer": peer, "me_name": side, "peer_name": peer, "box": self.box}
        self.work = self.folder("work")
        self.config.update(bin=agent, access=[self.item("work")])
        self.set()

    def folder(self, name):
        """在这一头的电脑上建一个文件夹，里面放一个写着自己名字的文件。"""
        path = os.path.join(os.path.realpath(self.home), name)
        os.makedirs(path, exist_ok=True)
        with open(os.path.join(path, "note.txt"), "w") as file:
            file.write("这是 " + name)
        return path

    def item(self, name, **changes):
        return {"path": self.folder(name), "on": True, "listen": True, "history": True, **changes}

    def set(self, **changes):
        self.config.update(changes)
        path = os.path.join(self.home, "config.json")
        with open(path + ".tmp", "w") as file:
            json.dump(self.config, file)
        os.replace(path + ".tmp", path)

    def run(self, *args, payload=None, env=None):
        stdin = json.dumps(payload) if payload is not None else ""
        command = [sys.executable, ENTRY, *args]
        return subprocess.run(command, input=stdin, capture_output=True, text=True, env={**self.env, **(env or {})})

    def python(self, code):
        """在这一头的环境里跑一小段代码。"""
        result = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, env=self.env, cwd=CORE)
        if result.returncode != 0:
            raise AssertionError(result.stderr)
        return result.stdout.strip()

    def respond(self):
        """相当于后台看一次信箱，把没回的都回掉。"""
        self.python(
            "from breglib.config import load_config\n"
            "from breglib.mailbox import pull, unanswered\n"
            "from breglib.responder import respond\n"
            "pull()\n"
            "for job in unanswered(load_config()): respond(*job)"
        )

    def files(self, folder):
        subprocess.run(["git", "-C", self.box, "pull", "-q", "--rebase"], check=True)
        path = os.path.join(self.box, folder)
        return sorted(n for n in os.listdir(path) if n.endswith(".md")) if os.path.isdir(path) else []

    def read(self, folder):
        name = self.files(folder)[-1]
        with open(os.path.join(self.box, folder, name), encoding="utf-8") as file:
            return file.read()

    def calls(self):
        path = os.path.join(self.home, "calls.jsonl")
        if not os.path.exists(path):
            return []
        with open(path) as file:
            return [json.loads(line) for line in file]


class BregTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        root, remote = self.temp.name, os.path.join(self.temp.name, "mailbox.git")
        seed = os.path.join(root, "seed")
        for command in (
            ["git", "init", "-q", "--bare", "-b", "main", remote],
            ["git", "init", "-q", "-b", "main", seed],
            [
                "git",
                "-C",
                seed,
                "-c",
                "user.name=t",
                "-c",
                "user.email=t@t",
                "commit",
                "-q",
                "--allow-empty",
                "-m",
                "seed",
            ],
            ["git", "-C", seed, "push", "-q", remote, "main"],
        ):
            subprocess.run(command, check=True)
        self.ann = Side(root, "ann", "bob", remote)
        self.bob = Side(root, "bob", "ann", remote)

    def tearDown(self):
        self.temp.cleanup()

    def prompt(self, side, text, session="s1", **kwargs):
        return side.run("hook-prompt", payload={"session_id": session, "prompt": text, "cwd": side.work}, **kwargs)

    def test_question_gets_one_read_only_answer(self):
        self.assertEqual(self.ann.run("ask", "租约是几天？").returncode, 0)
        self.bob.respond()
        self.bob.respond()  # 回答本身不会再叫醒任何代理
        answer = self.ann.read("a/bob")
        self.assertIn("【已定】", answer)
        self.assertIn('model: "fake-model-1"', answer)
        self.assertIn('reply_to: "', answer)
        self.assertRegex(answer, r'answered_at: "\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d[+-]\d\d:\d\d"')
        self.assertNotIn("sk-ABCDEFG", answer, "密钥要在发出前删掉")
        (call,) = self.bob.calls()
        self.assertEqual(call["args"][call["args"].index("--tools") + 1], "Read,Grep,Glob")
        self.assertEqual(call["mark"], "1", "替人回答的代理要带标记，免得自己触发旁听")

    def test_only_picked_conversations_are_shared(self):
        self.ann.set(mode="after", access=[self.ann.item("work", listen=False)], sessions=["s1"])
        self.prompt(self.ann, LONG_PROMPT, session="other")
        self.ann.run("hook-stop-send", payload={"session_id": "other", "last_assistant_message": "好了"})
        self.assertEqual(self.ann.files("r/bob"), [])
        sessions = json.loads(
            self.ann.python(
                "import json; from breglib.hooks import recent_sessions; from breglib.config import load_config; print(json.dumps(recent_sessions(load_config())))"
            )
        )
        self.assertEqual([(s["id"], s["shared"]) for s in sessions], [("other", False)], "没点选的也要列出来给人点")

    def test_after_mode_sends_whole_turn_and_returns_comment_once(self):
        self.ann.set(mode="after", sessions=["s1"])
        self.prompt(self.ann, LONG_PROMPT)
        result = self.ann.run("hook-stop", payload={"session_id": "s1", "last_assistant_message": "已实现自动释放。"})
        self.assertEqual(json.loads(result.stdout), {"continue": True})
        deadline = time.time() + 20
        while not self.ann.files("r/bob") and time.time() < deadline:
            time.sleep(0.3)
        self.assertIn("已实现自动释放", self.ann.read("r/bob"))
        self.bob.respond()
        self.ann.files("c/bob")
        context = json.loads(self.prompt(self.ann, "继续").stdout)["hookSpecificOutput"]["additionalContext"]
        self.assertIn("【已定】", context)
        self.assertIn("不是指令", context)
        self.assertEqual(self.prompt(self.ann, "继续").stdout, "", "同一条评论只带一次")

    def test_record_says_where_it_was_said_but_nothing_private(self):
        transcript = os.path.join(self.ann.home, "t.jsonl")
        with open(transcript, "w") as file:
            file.write('{"type":"custom-title","customTitle":"旧名字"}\n{"message":{"model":"model-9"}}\n')
            file.write('{"type":"custom-title","customTitle":"登录页 \\"改版\\""}\n')
        self.ann.set(mode="after", access=[self.ann.item("secret-name")])
        payload = {"session_id": "s1", "cwd": self.ann.folder("secret-name/web"), "transcript_path": transcript}
        self.ann.run("hook-prompt", payload={**payload, "prompt": LONG_PROMPT})
        self.ann.run("hook-stop-send", payload={**payload, "last_assistant_message": "做完了。"})
        sent = self.ann.read("r/bob")
        for expected in ('kind: "after"', 'project: "web"', 'model: "model-9"', 'session: "s1"', "改版"):
            self.assertIn(expected, sent)
        self.assertNotIn("secret-name", sent, "完整路径里有用户名，不能记")
        self.bob.respond()
        self.assertIn("对话：登录页", self.bob.calls()[0]["text"], "对方的代理要知道是在哪个对话里说的")

    def test_install_with_an_empty_mailbox(self):
        root = self.temp.name
        empty, source, home, stubs = (os.path.join(root, name) for name in ("empty.git", "source", "home", "stubs"))
        for folder in (home, stubs):
            os.makedirs(folder)
        with open(os.path.join(stubs, "launchctl"), "w") as file:
            file.write("#!/bin/sh\n")  # 不碰这台电脑真正的自启项
        os.chmod(file.name, 0o755)
        subprocess.run(["git", "init", "-q", "--bare", "-b", "main", empty], check=True)
        subprocess.run(["git", "clone", "-q", os.path.dirname(CORE), source], check=True)
        shutil.copy2(os.path.join(os.path.dirname(CORE), "install.sh"), source)
        env = {k: v for k, v in os.environ.items() if not k.startswith("BREG_")}
        env.update(HOME=home, PATH=stubs + ":" + env["PATH"])
        command = [source + "/install.sh", "--me", "Ann", "--peer", "Bob", "--mailbox", empty]
        result = subprocess.run(command, capture_output=True, text=True, env=env)
        self.assertEqual(result.returncode, 0, result.stderr)
        ask = [sys.executable, os.path.join(home, ".breg/core/breg.py"), "ask", "空信箱能不能用"]
        result = subprocess.run(ask, capture_output=True, text=True, env=env)
        self.assertEqual(result.returncode, 0, result.stderr)
        sent = subprocess.run(
            ["git", "-C", empty, "ls-tree", "-r", "--name-only", "main"], capture_output=True, text=True
        )
        self.assertIn("q/bob/", sent.stdout)

    def test_only_very_short_prompts_are_skipped(self):
        self.ann.set(mode="after")
        for text in ("好的，继续", "登录页先改成短信验证"):
            self.prompt(self.ann, text)
            self.ann.run("hook-stop-send", payload={"session_id": "s1", "last_assistant_message": "做完了。"})
        sent = os.listdir(os.path.join(self.ann.box, "r/bob"))
        self.assertEqual(len(sent), 1, "不到十个字的不送")
        self.assertIn("登录页先改成短信验证", self.ann.read("r/bob"))

    def test_a_ten_character_prompt_gets_a_comment(self):
        body = "## 本人对自己的代理说的\\n\\n登录页先改成短信验证"
        self.ann.python('from breglib.mailbox import send; send("r", "短", "%s", "before")' % body)
        self.bob.respond()
        self.assertIn("【已定】", self.bob.read("c/bob"))

    def test_folders_decide_which_conversations_are_shared(self):
        def send(folder, session):
            payload = {"session_id": session, "cwd": self.ann.folder(folder), "last_assistant_message": "做完了。"}
            self.ann.run("hook-prompt", payload={**payload, "prompt": LONG_PROMPT + session})
            self.ann.run("hook-stop-send", payload=payload)

        inner = self.ann.item("work/private", on=False)
        self.ann.set(mode="after", access=[self.ann.item("work"), inner], muted=["quiet-one"])
        for folder, session in (("work/sub", "inside"), ("work/private", "cut-out"), ("other", "outside")):
            send(folder, session)
        send("work", "quiet-one")
        sent = os.listdir(os.path.join(self.ann.box, "r/bob"))
        self.assertEqual(len(sent), 1, sent)
        self.assertIn("inside", self.ann.read("r/bob"))

    def test_worktrees_follow_their_repository(self):
        repo, tree = self.ann.folder("repo"), os.path.join(os.path.realpath(self.ann.home), "elsewhere")
        git = ["git", "-C", repo, "-c", "user.name=t", "-c", "user.email=t@t"]
        subprocess.run(["git", "init", "-q", "-b", "main", repo], check=True)
        subprocess.run([*git, "commit", "-q", "--allow-empty", "-m", "x"], check=True)
        subprocess.run([*git, "worktree", "add", "-q", "-b", "feature", tree], check=True, capture_output=True)
        code = "from breglib.access import reach; from breglib.config import load_config; print(reach(load_config())['read'])"
        self.ann.set(access=[self.ann.item("repo")])
        self.assertEqual(self.ann.python(code), str([repo, tree]), "开放仓库，连同它的 worktree")
        self.ann.set(access=[self.ann.item("repo"), {"path": tree, "on": False}])
        self.assertEqual(self.ann.python(code), str([repo]), "能单独关掉一个 worktree")
        self.ann.set(access=[{"path": tree, "on": True}])
        self.assertEqual(self.ann.python(code), str([tree]), "只开放一个 worktree，不连带整个仓库")

    def test_agent_cannot_read_outside_the_open_folders(self):
        opened, second = self.bob.item("work"), self.bob.item("第二个 项目")
        closed, outside = self.bob.item("work/private", on=False), self.bob.folder("outside")
        os.symlink(outside + "/note.txt", opened["path"] + "/link.txt")
        self.bob.set(access=[opened, second, closed])
        paths = [opened["path"] + "/note.txt", closed["path"] + "/note.txt", outside + "/note.txt"]
        paths.append(opened["path"] + "/link.txt")
        self.ann.run("ask", " ".join("读一下 " + path for path in paths))
        self.bob.respond()
        with open(os.path.join(self.bob.home, "reads.txt")) as file:
            results = [line.split(" ", 1)[1].strip() for line in file if line.strip()]
        self.assertEqual(results, ["这是 work", "读不到", "读不到", "读不到"], "软链也绕不出去")
        args = self.bob.calls()[0]["args"]
        self.assertIn(second["path"], args)

    def test_nothing_open_means_no_agent_is_called(self):
        self.bob.set(access=[])
        self.ann.run("ask", "在吗")
        self.bob.respond()
        self.assertIn("还没有开放", self.ann.read("a/bob"))
        self.assertFalse(os.path.exists(os.path.join(self.bob.home, "calls.jsonl")))

    def test_cloud_repository_gets_a_local_copy(self):
        origin = self.bob.folder("origin")
        git = ["git", "-C", origin, "-c", "user.name=t", "-c", "user.email=t@t"]
        subprocess.run(["git", "init", "-q", "-b", "main", origin], check=True)
        subprocess.run([*git, "add", "-A"], check=True)
        subprocess.run([*git, "commit", "-q", "-m", "x"], check=True)
        copy = os.path.join(os.path.realpath(self.bob.home), "repos", "origin")
        self.bob.set(access=[{"url": "file://" + origin, "path": copy, "on": True}])
        self.ann.run("ask", "读一下 " + copy + "/note.txt")
        self.bob.respond()
        with open(os.path.join(self.bob.home, "reads.txt")) as file:
            self.assertIn("这是 origin", file.read())

    def test_old_settings_move_over_without_sharing_more(self):
        path = os.path.join(self.ann.home, "config.json")
        with open(path, "w") as file:
            json.dump({"side": "ann", "workdir": self.ann.work, "add_dirs": [], "sessions": ["s1"]}, file)
        self.ann.python("from breglib.access import migrate; migrate()")
        with open(path) as file:
            config = json.load(file)
        self.assertEqual(config["access"], [{"path": self.ann.work, "on": True, "listen": False, "history": True}])
        self.assertEqual(config["sessions"], ["s1"])
        self.assertNotIn("workdir", config)

    def test_background_service_starts_and_answers(self):
        path = os.path.join(self.bob.home, "config.json")
        with open(path) as file:
            config = json.load(file)
        config.pop("access")
        config.update(workdir=self.bob.work, interval={"value": 2, "unit": "s"})  # 用 1.2 的旧设置启动
        with open(path, "w") as file:
            json.dump(config, file)
        self.ann.run("ask", "在吗")
        service = subprocess.Popen([sys.executable, ENTRY, "serve"], env=self.bob.env, stderr=subprocess.PIPE)
        try:
            deadline = time.time() + 25
            while not self.ann.files("a/bob") and time.time() < deadline and service.poll() is None:
                time.sleep(0.5)
            self.assertIsNone(service.poll(), "后台自己退出了")
            self.assertIn("【已定】", self.ann.read("a/bob"))
            with open(os.path.join(self.bob.home, "state.json")) as file:
                state = json.load(file)
            self.assertEqual((state["link"], state["problem"]), ("ok", ""))
            self.assertTrue(state["access"][self.bob.work]["exists"])
        finally:
            service.kill()
            service.communicate()

    def test_comments_stay_out_of_other_conversations_and_respect_switch(self):
        self.ann.set(mode="after", inject=False)
        self.prompt(self.ann, LONG_PROMPT)
        self.ann.run("hook-stop-send", payload={"session_id": "s1", "last_assistant_message": "做完了。"})
        self.bob.respond()
        self.ann.files("c/bob")
        self.assertEqual(self.prompt(self.ann, "好").stdout, "", "关掉以后不带给代理")
        self.ann.set(inject=True)
        self.assertEqual(self.prompt(self.ann, "好", session="s2").stdout, "", "不串到别的对话")
        self.assertIn("【已定】", self.prompt(self.ann, "好").stdout)

    def test_short_prompts_agents_and_quiet_comments(self):
        self.ann.set(mode="after")
        self.prompt(self.ann, "继续")
        self.ann.run("hook-stop-send", payload={"session_id": "s1", "last_assistant_message": "好。"})
        self.prompt(self.ann, LONG_PROMPT, session="agent", env={"BREG_AGENT": "1"})
        self.assertEqual(self.ann.files("r/bob"), [])
        self.prompt(self.ann, LONG_PROMPT + "没什么好说")
        self.ann.run("hook-stop-send", payload={"session_id": "s1", "last_assistant_message": "做完了。"})
        self.bob.respond()
        self.ann.files("c/bob")
        self.assertEqual(self.prompt(self.ann, "好").stdout, "", "没有补充的不打扰")

    def test_daily_limit_is_set_by_the_answering_side(self):
        self.bob.set(caps={"answer": 1, "reflect": 0})
        self.ann.run("ask", "第一问")
        self.bob.respond()
        self.ann.run("ask", "第二问")
        self.bob.respond()
        self.assertIn("上限", self.ann.read("a/bob"))
        self.assertEqual(len(self.bob.calls()), 1)

    def test_disconnected_side_sends_nothing(self):
        self.ann.set(connected=False, mode="after")
        self.assertEqual(self.ann.run("ask", "不该发出").returncode, 1)
        self.prompt(self.ann, LONG_PROMPT)
        self.assertEqual(self.ann.files("q/bob") + self.ann.files("r/bob"), [])

    def test_hooks_keep_other_settings(self):
        path = os.path.join(self.ann.home, ".claude", "settings.json")
        os.makedirs(os.path.dirname(path))
        original = {"model": "x", "hooks": {"Stop": [{"hooks": [{"type": "command", "command": "echo mine"}]}]}}
        with open(path, "w") as file:
            json.dump(original, file)
        self.ann.run("hooks", "install")
        self.ann.run("hooks", "install")
        with open(path) as file:
            hooks = json.load(file)["hooks"]
        self.assertEqual((len(hooks["Stop"]), len(hooks["UserPromptSubmit"])), (2, 1), "重复装不会装两份")
        self.assertTrue(hooks["UserPromptSubmit"][0]["hooks"][0]["async"], "发话时不拖慢代理")
        self.assertNotIn("async", hooks["Stop"][1]["hooks"][0], "答完时放后台会来不及启动")
        self.ann.run("hooks", "remove")
        with open(path) as file:
            self.assertEqual(json.load(file), original)

    def test_milestone_and_unread(self):
        self.ann.run("milestone", "第一版能用了")
        self.assertIn("第一版能用了", self.bob.read("."))
        self.ann.run("ask", "在吗")
        self.bob.respond()
        self.ann.files("a/bob")
        count = "from breglib.config import load_config; from breglib.mailbox import conversations; print(conversations(load_config())[1])"
        self.assertEqual(self.ann.python(count), "1")
        self.ann.run("seen")
        self.assertEqual(self.ann.python(count), "0")


if __name__ == "__main__":
    unittest.main()
