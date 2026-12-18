import SwiftUI

/// 设置。模型、档位、上限只管自己这边的代理，对方那边由对方定。
struct SettingsPage: View {
    @ObservedObject var store: Store
    @Binding var page: Page
    let efZh = ["low": "低", "medium": "中", "high": "高", "xhigh": "很高", "max": "最高", "ultra": "极高"],
        efEn = [
            "low": "Low", "medium": "Medium", "high": "High", "xhigh": "Extra high", "max": "Max", "ultra": "Ultra",
        ]
    var body: some View {
        sec(store.t("称呼", "Names")) {
            SettingRow(title: store.t("我", "Me")) {
                NameField(label: store.t("我的称呼", "My name"), name: store.bind("me_name", "Me"))
            }
            SettingRow(title: store.t("对方", "Partner")) {
                NameField(label: store.t("对方的称呼", "Partner's name"), name: store.bind("peer_name", "Peer"))
            }
        }
        sec(store.t("底色", "Background")) {
            HStack(spacing: 8) { ForEach(Theme.all) { theme in swatch(theme) } }
            Text(Palette.theme.name + store.t("，配 Aqua Splash", " with Aqua Splash")).font(.system(size: 11))
                .foregroundStyle(.secondary)
                .padding(.top, 3)
        }
        sec(store.t("我的代理，替我回 \(store.peer)", "My agent, replying to \(store.peer)")) {
            SettingRow(
                title: store.t("允许 \(store.peer) 那一侧问我", "Let \(store.peer)'s side ask me"),
                note: store.t("只读本机资料，不改任何东西", "Reads local files only, changes nothing")
            ) { SwitchControl(l: "", on: store.bind("accept", true)) }
            Separator()
            agent("answer", store.t("回答提问", "Answers"), store.t("要查得全，用中档就好", "Needs thorough lookup"), 40)
            Separator()
            agent("reflect", store.t("旁听评论", "Comments"), store.t("次数多，用低档省额度", "Frequent, so keep effort low"), 80)
            Text(
                store.t(
                    "模型和上限只管我这边的代理，\(store.peer) 改不了；对方那边由对方定。",
                    "These apply to my agent only. \(store.peer) sets their own.")
            ).font(.system(size: 11)).foregroundStyle(.secondary).padding(.top, 4).fixedSize(
                horizontal: false, vertical: true)
        }
        sec(store.t("收到评论之后", "When a comment arrives")) {
            SettingRow(
                title: store.t("也交给我的代理看", "Show it to my agent too"),
                note: store.t(
                    "开：下一句话起，我的代理也知道 \(store.peer) 那一侧怎么看。关：只在这里显示给我",
                    "On: my agent sees it from the next message. Off: it only appears here")
            ) { SwitchControl(l: "", on: store.bind("inject", true)) }
        }
        sec(store.t("主动告知", "Proactive updates")) {
            SettingRow(
                title: store.t("每天发一页小结", "Send a daily summary"),
                note: store.t("当天没有新推进就不发", "Skipped when nothing moved")
            ) { SwitchControl(l: "", on: store.bind("daily.on")) }
            if store.bool("daily.on") {
                SettingRow(title: store.t("几点发", "Time")) {
                    DatePicker("", selection: time, displayedComponents: .hourAndMinute).labelsHidden().datePickerStyle(
                        .stepperField
                    ).controlSize(.small)
                }
            }
        }
        sec(store.t("查看信箱", "Checking the mailbox")) {
            SettingRow(title: store.t("每隔", "Every")) {
                HStack(spacing: 6) {
                    NumberField(
                        v: store.bind("interval.value", 5, 1...999), range: 1...999, label: store.t("间隔", "Interval"))
                    Picker("", selection: store.bind("interval.unit", "s")) {
                        Text(store.t("秒", "sec")).tag("s")
                        Text(store.t("分钟", "min")).tag("m")
                        Text(store.t("小时", "hr")).tag("h")
                        Text(store.t("天", "day")).tag("d")
                    }.labelsHidden().frame(width: 76).controlSize(.small)
                    Button(store.t("现在看", "Check now")) {
                        store.poke()
                        store.say(store.t("看过了", "Checked"))
                    }.controlSize(.small)
                }
            }
            Text(store.t("看一眼不花额度，调慢只是晚一点收到。", "Checking costs nothing; slower just means later.")).font(
                .system(size: 11)
            ).foregroundStyle(.secondary)
        }
        sec(store.t("通用", "General")) {
            SettingRow(title: store.t("语言", "Language")) {
                Picker("", selection: store.bind("lang", "auto")) {
                    Text(store.t("跟随系统", "System")).tag("auto")
                    Text("中文").tag("zh")
                    Text("English").tag("en")
                }.labelsHidden().frame(width: 110).controlSize(.small)
            }
            Separator()
            SettingRow(
                title: store.t("版本", "Version") + " " + (store.state["version"] as? String ?? ""),
                note: store.news.isEmpty ? store.t("已经是最新", "Up to date") : store.news.prefix(3).joined(separator: "\n")
            ) {
                if !store.news.isEmpty {
                    Button(store.t("更新", "Update")) {
                        store.say(store.t("正在更新，挂件会重开", "Updating; the menu will reopen"))
                        store.run(["update", "apply"]) { ok, m in if !m.isEmpty { store.say(m) } }
                    }.controlSize(.small)
                }
            }
            Separator()
            HStack {
                Button(store.t("打开信箱文件夹", "Open mailbox folder")) {
                    NSWorkspace.shared.open(URL(fileURLWithPath: store.str("box")))
                }
                Spacer()
                Button(store.t("退出", "Quit")) { NSApp.terminate(nil) }
            }.controlSize(.small).padding(.top, 3)
        }
    }
    func swatch(_ theme: Theme) -> some View {
        let isOn = Palette.theme.id == theme.id
        return Button {
            store.set("theme", theme.id)
        } label: {
            HStack(spacing: 0) {
                Rectangle().fill(Color(nsColor: Palette.color(theme.swatch)))
                Rectangle().fill(Palette.accent).frame(width: 18)
            }
            .frame(height: 34).clipShape(RoundedRectangle(cornerRadius: 8, style: .continuous))
            .overlay(
                RoundedRectangle(cornerRadius: 8, style: .continuous).strokeBorder(
                    isOn ? Palette.accentText : Palette.line, lineWidth: isOn ? 2 : 1))
        }.buttonStyle(.plain).help(theme.name).accessibilityLabel(theme.name).accessibilityAddTraits(
            isOn ? .isSelected : [])
    }
    func sec<C: View>(_ t: String, @ViewBuilder _ c: () -> C) -> some View {
        VStack(alignment: .leading, spacing: 6) {
            SectionTitle(text: t)
            Card { VStack(alignment: .leading, spacing: 2) { c() } }
        }
    }
    func agent(_ k: String, _ title: String, _ note: String, _ cap: Int) -> some View {
        let cur = store.str("\(k).model")
        let list = store.models
        let efs = list.first { $0.id == cur }?.efforts ?? ["low", "medium", "high"]
        return VStack(alignment: .leading, spacing: 5) {
            SettingRow(title: title, note: store.actual(k).map { store.t("最近一次用的是 \($0)", "Last used \($0)") } ?? note)
            { EmptyView() }
            HStack(spacing: 6) {
                Picker(store.t("模型", "Model"), selection: store.bind("\(k).model", "opus")) {
                    ForEach(list) { Text($0.name).tag($0.id) }
                    if !list.contains(where: { $0.id == cur }) {
                        Text(cur.isEmpty ? store.t("默认", "Default") : cur).tag(cur)
                    }
                }.labelsHidden()
                Picker(store.t("档位", "Effort"), selection: store.bind("\(k).effort", "medium")) {
                    ForEach(efs, id: \.self) { Text((store.zh ? efZh : efEn)[$0] ?? $0).tag($0) }
                }.labelsHidden().frame(width: 92, alignment: .leading)
                Spacer(minLength: 0)
            }.controlSize(.small)
            SettingRow(title: store.t("每天最多", "Daily limit")) {
                NumberField(
                    v: store.bind("caps.\(k)", cap, 0...9999), range: 0...9999, step: 10, width: 52,
                    label: store.t("每天最多", "Daily limit"))
            }
        }
    }
    var time: Binding<Date> {
        let f = DateFormatter()
        f.dateFormat = "HH:mm"
        f.locale = Locale(identifier: "en_US_POSIX")
        return Binding(
            get: { f.date(from: store.str("daily.time", "19:30")) ?? Date() },
            set: { store.set("daily.time", f.string(from: $0)) })
    }
}

/// 点选旁听哪些对话。没点选的不会送出任何内容。
struct SessionsPage: View {
    @ObservedObject var store: Store
    var body: some View {
        Card {
            SettingRow(
                title: store.t("全部对话都旁听", "Share every conversation"),
                note: store.t(
                    "这台电脑上每个窗口发的话都会送给 \(store.peer) 那一侧",
                    "Everything you send in any window goes to \(store.peer)'s side")
            ) {
                SwitchControl(
                    l: "",
                    on: Binding(
                        get: { store.str("scope", "picked") == "all" },
                        set: { store.set("scope", $0 ? "all" : "picked") }))
            }
        }
        if store.str("scope", "picked") != "all" {
            VStack(alignment: .leading, spacing: 6) {
                SectionTitle(text: store.t("只旁听打开的这几个", "Only share the ones switched on"))
                Card {
                    if store.sessions.isEmpty {
                        Text(
                            store.t(
                                "这里会列出最近用过的对话。先在某个窗口里随便说一句，它就会出现。",
                                "Recent conversations appear here after you send a message in one.")
                        ).font(.system(size: 12)).foregroundStyle(.secondary).fixedSize(
                            horizontal: false, vertical: true)
                    }
                    VStack(spacing: 2) {
                        ForEach(Array(store.sessions.enumerated()), id: \.element.id) { i, x in
                            if i > 0 { Separator() }
                            SettingRow(
                                title: x.title.isEmpty ? store.t("没有标题", "Untitled") : x.title,
                                note: (x.cwd as NSString).lastPathComponent + "，" + store.ago(x.at)
                            ) { SwitchControl(l: x.title, on: pick(x.id)) }
                        }
                    }
                }
            }
        }
    }
    func pick(_ id: String) -> Binding<Bool> {
        Binding(
            get: { (store.value("sessions") as? [String] ?? []).contains(id) },
            set: { on in
                var l = (store.value("sessions") as? [String] ?? []).filter { $0 != id }
                if on { l.append(id) }
                store.set("sessions", l)
            })
    }
}
