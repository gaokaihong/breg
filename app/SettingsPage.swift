import SwiftUI

/// Settings. Model, effort and caps apply to our own agent only; the peer sets theirs.
struct SettingsPage: View {
    @ObservedObject var store: Store
    @Binding var page: Page
    var body: some View {
        sec(store.t("Names")) {
            SettingRow(title: store.t("Me")) {
                NameField(label: store.t("My name"), name: store.bind("me_name", "Me"))
            }
            SettingRow(title: store.t("The other side")) {
                NameField(label: store.t("Their name"), name: store.bind("peer_name", "Peer"))
            }
        }
        sec(store.t("Appearance")) {
            SettingRow(title: store.t("Interface size")) {
                Picker("", selection: store.bind("size", "medium")) {
                    Text(store.t("S")).tag("small")
                    Text(store.t("M")).tag("medium")
                    Text(store.t("L")).tag("large")
                }.labelsHidden().pickerStyle(.segmented).controlSize(.small).frame(width: ui(130))
            }
            Separator()
            SettingRow(title: store.t("Language")) { languagePicker }
        }
        sec(store.t("My agent, replying to \(store.peer)")) {
            SettingRow(
                title: store.t("Let \(store.peer)'s side ask me"),
                note: store.t("Reads only what you open up, changes nothing")
            ) { SwitchControl(l: "", on: store.bind("accept", true)) }
            Separator()
            AccessLink(store: store) { page = .access(fromSettings: true) }
            Separator()
            agent("answer", store.t("Answers"), store.t("Needs thorough lookup"), effort: "medium", 40)
            Separator()
            agent("reflect", store.t("Comments"), store.t("Frequent, so keep effort low"), effort: "low", 80)
            SettingRow(
                title: store.t("Skip stale turns"),
                note: store.t("Piled up while offline. Direct questions still get answers")
            ) { SwitchControl(l: store.t("Skip stale turns"), on: store.bind("expire.on", true)) }
            if store.bool("expire.on", true) {
                SettingRow(title: store.t("Older than")) {
                    SpanField(store: store, key: "expire", label: store.t("Stale after"))
                }
            }
            Separator()
            SettingRow(
                title: store.t("Follow up on earlier exchanges"),
                note: store.t("Includes recent exchanges, so \(store.peer) can ask follow-ups")
            ) { SwitchControl(l: store.t("Follow up"), on: store.bind("recall.on", true)) }
            if store.bool("recall.on", true) {
                SettingRow(title: store.t("How many")) {
                    NumberField(
                        v: store.bind("recall.turns", 3, 1...20), range: 1...20,
                        label: store.t("How many"))
                }
                SettingRow(title: store.t("Not older than")) {
                    SpanField(store: store, key: "recall", label: store.t("Not older than"))
                }
            }
            Text(
                store.t("These apply to my agent only. \(store.peer) sets their own.")
            ).font(.system(size: pt(11))).foregroundStyle(.secondary).padding(.top, ui(4)).fixedSize(
                horizontal: false, vertical: true)
        }
        sec(store.t("When a comment arrives")) {
            SettingRow(
                title: store.t("Show it to my agent too"),
                note: store.t("On: from my next message, my agent also knows what \(store.peer)'s side thinks. Off: it's only shown to me here")
            ) { SwitchControl(l: "", on: store.bind("inject", true)) }
        }
        sec(store.t("Proactive updates")) {
            SettingRow(
                title: store.t("Send a daily summary"),
                note: store.t("Skipped when nothing moved")
            ) { SwitchControl(l: "", on: store.bind("daily.on")) }
            if store.bool("daily.on") {
                SettingRow(title: store.t("Time")) {
                    DatePicker("", selection: time, displayedComponents: .hourAndMinute).labelsHidden().datePickerStyle(
                        .stepperField
                    ).controlSize(.small)
                }
            }
        }
        sec(store.t("Checking the mailbox")) {
            SettingRow(title: store.t("Every")) {
                HStack(spacing: ui(6)) {
                    NumberField(
                        v: store.bind("interval.value", 5, shortest...999), range: shortest...999,
                        label: store.t("Interval"))
                    Picker("", selection: store.bind("interval.unit", "s")) {
                        Text(store.t("sec")).tag("s")
                        Text(store.t("min")).tag("m")
                        Text(store.t("hr")).tag("h")
                        Text(store.t("day")).tag("d")
                    }.labelsHidden().frame(width: ui(76)).controlSize(.small)
                    Button(store.t("Check now")) {
                        store.poke()
                        store.say(store.t("Looking now"))
                    }.controlSize(.small)
                }
            }
            Text(store.t("Checking costs no quota. Past 20 minutes, \(store.peer) may see me as offline.")).font(
                .system(size: pt(11))
            ).foregroundStyle(.secondary)
        }
        sec(store.t("General")) {
            SettingRow(
                title: store.t("Version") + " " + (store.state["version"] as? String ?? ""),
                note: store.updateStatus
            ) {
                if store.news.isEmpty {
                    Button(store.t("Check")) {
                        store.run(["update", "check"]) { ok, m in
                            store.say(!ok ? m : m.isEmpty ? store.t("Up to date") : store.t("Update available"))
                        }
                    }.controlSize(.small)
                } else {
                    Button(store.t("Update")) {
                        store.say(store.t("Updating; the menu will reopen"))
                        store.run(["update", "apply"]) { ok, m in if !m.isEmpty { store.say(m) } }
                    }.controlSize(.small)
                }
            }
            SettingRow(title: store.t("New versions"), note: updateNote) {
                Picker("", selection: store.bind("update", "notify")) {
                    Text(store.t("Don't check")).tag("off")
                    Text(store.t("Tell me")).tag("notify")
                    Text(store.t("Install")).tag("auto")
                }.labelsHidden().frame(width: ui(store.zh ? 92 : 112)).controlSize(.small)
            }
            Separator()
            HStack {
                Button(store.t("Open mailbox folder")) {
                    NSWorkspace.shared.open(URL(fileURLWithPath: store.str("box", home + "/box")))
                }
                Spacer()
                Button(store.t("Quit")) { NSApp.terminate(nil) }
            }.controlSize(.small).padding(.top, ui(3))
        }
    }
    /// The daemon never checks more often than every two seconds.
    var shortest: Int { store.str("interval.unit", "s") == "s" ? 2 : 1 }
    var updateNote: String {
        switch store.str("update", "notify") {
        case "off": return store.t("Only when you click Check")
        case "auto":
            return store.t("Checks every 24 hours, installs when idle, rolls back if it won't start. Anyone who can push to the source repo can then run code on this computer")
        default: return store.t("Checks every 24 hours, installs when you click")
        }
    }
    var languagePicker: some View {
        Picker("", selection: store.bind("lang", "auto")) {
            Text(store.t("System")).tag("auto")
            Text(Locale(identifier: "zh-Hans").localizedString(forLanguageCode: "zh") ?? "Chinese").tag("zh")
            Text("English").tag("en")
        }.labelsHidden().frame(width: ui(110)).controlSize(.small)
    }
    func sec<C: View>(_ t: String, @ViewBuilder _ c: () -> C) -> some View {
        VStack(alignment: .leading, spacing: ui(6)) {
            SectionTitle(text: t)
            Card { VStack(alignment: .leading, spacing: ui(2)) { c() } }
        }
    }
    func effortName(_ id: String) -> String {
        switch id {
        case "low": return store.t("Low")
        case "medium": return store.t("Medium")
        case "high": return store.t("High")
        case "xhigh": return store.t("Extra high")
        case "max": return store.t("Max")
        case "ultra": return store.t("Ultra")
        default: return id
        }
    }
    func agent(_ k: String, _ title: String, _ note: String, effort: String, _ cap: Int) -> some View {
        let cur = store.str("\(k).model", "opus")  // missing on a new Claude installation, explicitly empty for Codex
        let list = store.models
        let efs = list.first { $0.id == cur }?.efforts ?? ["low", "medium", "high"]
        return VStack(alignment: .leading, spacing: ui(5)) {
            SettingRow(title: title, note: store.actual(k).map { store.t("Last used \($0)") } ?? note) { EmptyView() }
            HStack(spacing: ui(6)) {
                Picker(store.t("Model"), selection: store.bind("\(k).model", "opus")) {
                    ForEach(list) { Text($0.name).tag($0.id) }
                    if !list.contains(where: { $0.id == cur }) {
                        Text(cur.isEmpty ? store.t("Default") : cur).tag(cur)
                    }
                }.labelsHidden()
                Picker(store.t("Effort"), selection: store.bind("\(k).effort", effort)) {
                    ForEach(efs, id: \.self) { Text(effortName($0)).tag($0) }
                }.labelsHidden().frame(width: ui(92), alignment: .leading)
                Spacer(minLength: 0)
            }.controlSize(.small)
            SettingRow(title: store.t("Daily limit")) {
                NumberField(
                    v: store.bind("caps.\(k)", cap, 0...9999), range: 0...9999, step: 10, width: ui(52),
                    label: store.t("Daily limit"))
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
                Text(store.t("hr")).tag("h")
                Text(store.t("day")).tag("d")
                Text(store.t("wk")).tag("w")
            }.labelsHidden().frame(width: ui(76)).controlSize(.small)
        }
    }
}
