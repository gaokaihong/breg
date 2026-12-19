import SwiftUI

/// Settings. Model, effort and caps apply to our own agent only; the peer sets theirs.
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
        sec(store.t("外观", "Appearance")) {
            SettingRow(title: store.t("界面大小", "Interface size")) {
                Picker("", selection: store.bind("size", "medium")) {
                    Text(store.t("小", "S")).tag("small")
                    Text(store.t("中", "M")).tag("medium")
                    Text(store.t("大", "L")).tag("large")
                }.labelsHidden().pickerStyle(.segmented).controlSize(.small).frame(width: ui(130))
            }
            Separator()
            SettingRow(title: store.t("语言", "Language")) { languagePicker }
        }
        sec(store.t("我的代理，替我回 \(store.peer)", "My agent, replying to \(store.peer)")) {
            SettingRow(
                title: store.t("允许 \(store.peer) 那一侧问我", "Let \(store.peer)'s side ask me"),
                note: store.t("只读开放范围里的，不改任何东西", "Reads only what you open up, changes nothing")
            ) { SwitchControl(l: "", on: store.bind("accept", true)) }
            Separator()
            AccessLink(store: store) { page = .access(fromSettings: true) }
            Separator()
            agent("answer", store.t("回答提问", "Answers"), store.t("要查得全，用中档就好", "Needs thorough lookup"), 40)
            Separator()
            agent("reflect", store.t("旁听评论", "Comments"), store.t("次数多，用低档省额度", "Frequent, so keep effort low"), 80)
            SettingRow(
                title: store.t("过期的不评", "Skip stale turns"),
                note: store.t("离线时攒下的。点名问的照样答", "Piled up while offline. Direct questions still get answers")
            ) { SwitchControl(l: store.t("过期的不评", "Skip stale turns"), on: store.bind("expire.on", true)) }
            if store.bool("expire.on", true) {
                SettingRow(title: store.t("超过", "Older than")) {
                    SpanField(store: store, key: "expire", label: store.t("超过多久算过期", "Stale after"))
                }
            }
            Separator()
            SettingRow(
                title: store.t("接着上文答", "Follow up on earlier exchanges"),
                note: store.t("带上同一话题最近几次往来，对方可以追问", "Includes recent exchanges, so \(store.peer) can ask follow-ups")
            ) { SwitchControl(l: store.t("接着上文答", "Follow up"), on: store.bind("recall.on", true)) }
            if store.bool("recall.on", true) {
                SettingRow(title: store.t("最多带几次", "How many")) {
                    NumberField(
                        v: store.bind("recall.turns", 3, 1...20), range: 1...20,
                        label: store.t("最多带几次", "How many"))
                }
                SettingRow(title: store.t("只带多久以内的", "Not older than")) {
                    SpanField(store: store, key: "recall", label: store.t("只带多久以内的", "Not older than"))
                }
            }
            Text(
                store.t(
                    "这几项只管我这边的代理，\(store.peer) 改不了；对方那边由对方定。",
                    "These apply to my agent only. \(store.peer) sets their own.")
            ).font(.system(size: pt(11))).foregroundStyle(.secondary).padding(.top, ui(4)).fixedSize(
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
                HStack(spacing: ui(6)) {
                    NumberField(
                        v: store.bind("interval.value", 5, 1...999), range: 1...999, label: store.t("间隔", "Interval"))
                    Picker("", selection: store.bind("interval.unit", "s")) {
                        Text(store.t("秒", "sec")).tag("s")
                        Text(store.t("分钟", "min")).tag("m")
                        Text(store.t("小时", "hr")).tag("h")
                        Text(store.t("天", "day")).tag("d")
                    }.labelsHidden().frame(width: ui(76)).controlSize(.small)
                    Button(store.t("现在看", "Check now")) {
                        store.poke()
                        store.say(store.t("看过了", "Checked"))
                    }.controlSize(.small)
                }
            }
            Text(store.t("看一眼不花额度，调慢只是晚一点收到。", "Checking costs nothing; slower just means later.")).font(
                .system(size: pt(11))
            ).foregroundStyle(.secondary)
        }
        sec(store.t("通用", "General")) {
            SettingRow(
                title: store.t("版本", "Version") + " " + (store.state["version"] as? String ?? ""),
                note: store.updateStatus
            ) {
                if store.news.isEmpty {
                    Button(store.t("检查更新", "Check")) {
                        store.run(["update", "check"]) { ok, m in
                            store.say(!ok ? m : m.isEmpty ? store.t("已经是最新", "Up to date") : store.t("有新版本", "Update available"))
                        }
                    }.controlSize(.small)
                } else {
                    Button(store.t("更新", "Update")) {
                        store.say(store.t("正在更新，挂件会重开", "Updating; the menu will reopen"))
                        store.run(["update", "apply"]) { ok, m in if !m.isEmpty { store.say(m) } }
                    }.controlSize(.small)
                }
            }
            SettingRow(title: store.t("有新版本时", "New versions"), note: updateNote) {
                Picker("", selection: store.bind("update", "notify")) {
                    Text(store.t("不检查", "Don't check")).tag("off")
                    Text(store.t("提醒我", "Tell me")).tag("notify")
                    Text(store.t("自动装", "Install")).tag("auto")
                }.labelsHidden().frame(width: ui(store.zh ? 92 : 112)).controlSize(.small)
            }
            Separator()
            HStack {
                Button(store.t("打开信箱文件夹", "Open mailbox folder")) {
                    NSWorkspace.shared.open(URL(fileURLWithPath: store.str("box")))
                }
                Spacer()
                Button(store.t("退出", "Quit")) { NSApp.terminate(nil) }
            }.controlSize(.small).padding(.top, ui(3))
        }
    }
    var updateNote: String {
        switch store.str("update", "notify") {
        case "off": return store.t("只在你点“检查更新”时才看", "Only when you click Check")
        case "auto":
            return store.t(
                "每 24 小时看一次，空闲时装，起不来就退回原版。能改源码仓库的人，等于能在你电脑上运行代码",
                "Checks every 24 hours, installs when idle, rolls back if it won't start. Anyone who can push to the source repo can run code on this Mac"
            )
        default: return store.t("每 24 小时看一次，点了才装", "Checks every 24 hours, installs when you click")
        }
    }
    var languagePicker: some View {
        Picker("", selection: store.bind("lang", "auto")) {
            Text(store.t("跟随系统", "System")).tag("auto")
            Text("中文").tag("zh")
            Text("English").tag("en")
        }.labelsHidden().frame(width: ui(110)).controlSize(.small)
    }
    func sec<C: View>(_ t: String, @ViewBuilder _ c: () -> C) -> some View {
        VStack(alignment: .leading, spacing: ui(6)) {
            SectionTitle(text: t)
            Card { VStack(alignment: .leading, spacing: ui(2)) { c() } }
        }
    }
    func agent(_ k: String, _ title: String, _ note: String, _ cap: Int) -> some View {
        let cur = store.str("\(k).model")
        let list = store.models
        let efs = list.first { $0.id == cur }?.efforts ?? ["low", "medium", "high"]
        return VStack(alignment: .leading, spacing: ui(5)) {
            SettingRow(title: title, note: store.actual(k).map { store.t("最近一次用的是 \($0)", "Last used \($0)") } ?? note)
            { EmptyView() }
            HStack(spacing: ui(6)) {
                Picker(store.t("模型", "Model"), selection: store.bind("\(k).model", "opus")) {
                    ForEach(list) { Text($0.name).tag($0.id) }
                    if !list.contains(where: { $0.id == cur }) {
                        Text(cur.isEmpty ? store.t("默认", "Default") : cur).tag(cur)
                    }
                }.labelsHidden()
                Picker(store.t("档位", "Effort"), selection: store.bind("\(k).effort", "medium")) {
                    ForEach(efs, id: \.self) { Text((store.zh ? efZh : efEn)[$0] ?? $0).tag($0) }
                }.labelsHidden().frame(width: ui(92), alignment: .leading)
                Spacer(minLength: 0)
            }.controlSize(.small)
            SettingRow(title: store.t("每天最多", "Daily limit")) {
                NumberField(
                    v: store.bind("caps.\(k)", cap, 0...9999), range: 0...9999, step: 10, width: ui(52),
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

/// A length of time: a number and a unit, stored as {value, unit} under `key`.
struct SpanField: View {
    @ObservedObject var store: Store
    let key: String
    let label: String
    var body: some View {
        HStack(spacing: ui(6)) {
            NumberField(v: store.bind("\(key).value", 24, 1...999), range: 1...999, label: label)
            Picker("", selection: store.bind("\(key).unit", "h")) {
                Text(store.t("小时", "hr")).tag("h")
                Text(store.t("天", "day")).tag("d")
                Text(store.t("周", "wk")).tag("w")
            }.labelsHidden().frame(width: ui(76)).controlSize(.small)
        }
    }
}
