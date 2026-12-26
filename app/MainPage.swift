import SwiftUI

enum Page: Equatable {
    case main, settings, all, thread(String), access(fromSettings: Bool), place(String, fromSettings: Bool)
}

struct RootView: View {
    @ObservedObject var store: Store
    @State var page: Page = .main
    var body: some View {
        ZStack(alignment: .bottom) {
            VStack(spacing: 0) {
                switch page {
                case .main: MainPage(store: store, page: $page)
                case .settings:
                    SubPage(store: store, title: store.t("设置", "Settings"), back: { page = .main }) {
                        SettingsPage(store: store, page: $page)
                    }
                case .access(let fromSettings):
                    SubPage(
                        store: store, title: store.t("开放范围", "What's open"),
                        back: { page = fromSettings ? .settings : .main }
                    ) { AccessPage(store: store, page: $page, fromSettings: fromSettings) }
                case .place(let path, let fromSettings):
                    SubPage(
                        store: store, title: (path as NSString).lastPathComponent,
                        back: { page = .access(fromSettings: fromSettings) }
                    ) { PlacePage(store: store, page: $page, path: path, fromSettings: fromSettings) }
                case .all:
                    SubPage(store: store, title: store.t("往来记录", "History"), back: { page = .main }) {
                        HistoryPage(store: store, page: $page)
                    }
                case .thread(let id):
                    SubPage(store: store, title: "", back: { page = .main }) { ConversationPage(store: store, id: id) }
                }
            }.id(Metrics.size)  // rebuild the whole page when the size changes
            if let m = store.toast {
                Text(m).font(.system(size: pt(12))).foregroundStyle(Color(nsColor: .windowBackgroundColor)).padding(
                    .horizontal, ui(12)
                ).padding(.vertical, ui(8))
                    .background(
                        RoundedRectangle(cornerRadius: ui(10), style: .continuous).fill(Color.primary.opacity(0.88))
                    )
                    .padding(ui(12))
                    .transition(.opacity)
            }
        }
        .frame(width: ui(348)).background(store.frozen ? Palette.base : .clear).tint(Palette.accentText).environment(
            \.locale, Locale(identifier: store.zh ? "zh-Hans" : "en")
        )
        .onChange(of: page) { _ in calm() }.onAppear { if page != .main { calm() } }
        .animation(.easeOut(duration: 0.16), value: store.toast)
    }
    /// Keep the first text field from grabbing focus when a page opens, so nobody edits a number by accident.
    func calm() {
        DispatchQueue.main.asyncAfter(deadline: .now() + 0.05) { NSApp.windows.forEach { $0.makeFirstResponder(nil) } }
    }
}

/// Main page: connection, quick question, when the peer speaks up, recent exchanges.
struct MainPage: View {
    @ObservedObject var store: Store
    @Binding var page: Page
    @State private var q = ""
    @State private var sending = false
    var body: some View {
        VStack(alignment: .leading, spacing: ui(12)) {
            hero
            Group {
                ask
                VStack(alignment: .leading, spacing: ui(6)) {
                    SectionTitle(text: store.t("\(store.peer) 的代理什么时候开口", "When \(store.peer)'s agent speaks up"))
                    modes
                }
                if !store.threads.isEmpty {
                    VStack(alignment: .leading, spacing: ui(6)) {
                        recentHead
                        recent
                    }
                }
            }.disabled(!store.on).opacity(store.on ? 1 : 0.42)
            foot
        }.padding(ui(12))
    }
    var hero: some View {
        let (line, warn) = status
        return Card(pad: 12) {
            HStack(spacing: ui(12)) {
                connectionIcon
                VStack(alignment: .leading, spacing: ui(2)) {
                    Text(
                        store.on
                            ? (warn ? store.t("连不上信箱", "Can't reach mailbox") : store.t("已连接", "Connected"))
                            : store.t("已断开", "Disconnected")
                    ).font(.system(size: pt(14), weight: .semibold))
                    HStack(alignment: .firstTextBaseline, spacing: ui(6)) {
                        if store.link == "ok" { PresenceDot(isOnline: store.peerStatus == .online) }
                        Text(line).font(.system(size: pt(12))).foregroundStyle(.secondary).lineLimit(2)
                            .fixedSize(horizontal: false, vertical: true)
                    }
                }
                Spacer(minLength: ui(4))
                Toggle(store.t("连接", "Connection"), isOn: store.bind("connected", true)).toggleStyle(
                    SwitchStyle(big: true))
            }
        }
    }
    /// The top-left icon says one thing only: is my side connected or not.
    var connectionIcon: some View {
        let isLinked = store.on && !["error", "stopped"].contains(store.link)
        return Image(systemName: isLinked ? "personalhotspot" : "personalhotspot.slash")
            .font(.system(size: pt(16), weight: .medium)).foregroundStyle(store.on ? Color.primary : .secondary)
            .frame(width: ui(36), height: ui(36)).background(Circle().fill(Palette.well))
            .accessibilityHidden(true)
    }
    var status: (String, Bool) {
        switch store.link {
        case "off": return (store.t("不收、不发、不旁听", "Nothing is sent, received or shared"), false)
        case "stopped": return (store.t("后台程序没在跑，请重新打开挂件", "Background helper isn't running"), true)
        case "error": return (store.state["error"] as? String ?? "", true)
        case "connecting": return (store.t("正在连接…", "Connecting…"), false)
        default:
            if let w = store.working, let t = w["title"] as? String {
                return (store.t("正在回 \(store.peer)：\(t)", "Replying to \(store.peer): \(t)"), false)
            }
            return (store.peerStatusText, false)
        }
    }
    /// Matches MAX_ASK_CHARS in core/breglib/mailbox.py. Counted in Unicode scalars, as Python counts them.
    static let maxAsk = 8000
    var askLength: Int { q.trimmingCharacters(in: .whitespacesAndNewlines).unicodeScalars.count }
    var ask: some View {
        VStack(alignment: .leading, spacing: ui(4)) {
            askField
            // Said before sending: a peer on an older version cuts off the rest and doesn't say so
            if askLength > Self.maxAsk {
                Text(
                    store.t(
                        "有 \(askLength) 字，超过 \(Self.maxAsk) 字，\(store.peer) 那边的代理看不全。最好删短再发。",
                        "\(askLength) characters, over \(Self.maxAsk): \(store.peer)'s agent won't see all of it. Shorten it if you can."
                    )
                ).font(.system(size: pt(11))).foregroundStyle(Palette.signalText)
                    .fixedSize(horizontal: false, vertical: true).padding(.horizontal, ui(4))
            }
        }
    }
    var askField: some View {
        HStack(spacing: ui(6)) {
            TextField(store.t("问 \(store.peer) 那一侧一句", "Ask \(store.peer)'s side"), text: $q, axis: .vertical)
                .textFieldStyle(.plain).font(.system(size: pt(13))).lineLimit(1...5).onSubmit(send)
            Button(action: send) {
                Image(systemName: sending ? "ellipsis" : "arrow.up").font(.system(size: pt(12), weight: .bold))
                    .foregroundStyle(empty ? Color.secondary : Palette.onAccent).frame(width: ui(24), height: ui(24))
                    .background(Circle().fill(empty ? Palette.well : Palette.accent))
            }.buttonStyle(.plain).disabled(empty || sending).accessibilityLabel(store.t("发送", "Send"))
        }
        .padding(.leading, ui(12)).padding(.trailing, ui(7)).padding(.vertical, ui(7))
        .background(RoundedRectangle(cornerRadius: ui(12), style: .continuous).fill(Palette.card))
        .overlay(RoundedRectangle(cornerRadius: ui(12), style: .continuous).strokeBorder(Palette.line, lineWidth: 0.5))
    }
    var empty: Bool { q.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty }
    func send() {
        let t = q.trimmingCharacters(in: .whitespacesAndNewlines)
        if t.isEmpty || sending { return }
        sending = true
        store.run(["ask", t, "--menu"]) { ok, m in
            sending = false
            if ok {
                q = ""
                store.poke()
                let sent = store.t("已发出，回答到了会亮起圆点", "Sent. A dot appears when the answer arrives")
                store.say(m.hasSuffix(".md") ? sent : m)  // otherwise it's waiting here for the network, and says so
            } else {
                store.say(m)
            }
        }
    }
    var modes: some View {
        Card(pad: 5) {
            VStack(spacing: ui(2)) {
                opt("ask", "hand.raised", store.t("我问了才说", "Only when I ask"), store.t("平时不打扰", "Quiet otherwise"))
                opt(
                    "before", "bolt", store.t("我一发话就说", "As soon as I send"), store.t("和我的代理同时开工", "With my agent")
                )
                opt(
                    "after", "checkmark.bubble", store.t("等我的代理答完再说", "After my agent replies"),
                    store.t("看完整一轮再评", "Full turn"))
                AccessLink(store: store) { page = .access(fromSettings: false) }.padding(.horizontal, ui(9))
            }
        }
    }
    func opt(_ m: String, _ icon: String, _ a: String, _ b: String) -> some View {
        let on = store.mode == m
        return Button {
            store.setMode(m)
        } label: {
            HStack(spacing: ui(10)) {
                Image(systemName: icon).font(.system(size: pt(13))).foregroundStyle(.primary)
                    .frame(
                        width: ui(18))
                Text(a).font(.system(size: pt(13), weight: on ? .medium : .regular)).lineLimit(1).fixedSize()
                Spacer(minLength: ui(6))
                Text(b).font(.system(size: pt(11))).foregroundStyle(.secondary).lineLimit(1).layoutPriority(-1)
                Image(systemName: "checkmark").font(.system(size: pt(11), weight: .bold)).foregroundStyle(
                    Palette.accentText
                )
                .opacity(on ? 1 : 0)
            }.padding(.horizontal, ui(9)).frame(height: ui(34))
                .background(
                    RoundedRectangle(cornerRadius: ui(8), style: .continuous).fill(
                        on ? Palette.accent.opacity(0.32) : .clear))
        }.buttonStyle(HoverButtonStyle()).accessibilityAddTraits(on ? .isSelected : [])
    }
    var recentHead: some View {
        HStack {
            SectionTitle(text: store.t("最近往来", "Recent"))
            Spacer()
            Button(store.t("全部", "See all")) { page = .all }.buttonStyle(.plain).font(.system(size: pt(11)))
                .foregroundStyle(Palette.onBase).padding(.trailing, ui(4))
        }
    }
    var recent: some View {
        Card(pad: 5) {
            VStack(spacing: ui(2)) {
                ForEach(store.threads.filter { !$0.quiet }.prefix(3)) { t in
                    ConversationRow(store: store, t: t) { page = .thread(t.id) }
                }
            }
        }
    }
    var foot: some View {
        HStack(spacing: ui(4)) {
            Text(
                store.t(
                    "今天替 \(store.peer) 答 \(store.used("answer"))/\(store.int("caps.answer", 40))，评 \(store.used("reflect"))/\(store.int("caps.reflect", 80))",
                    "Today for \(store.peer): \(store.used("answer"))/\(store.int("caps.answer", 40)) answers, \(store.used("reflect"))/\(store.int("caps.reflect", 80)) comments"
                )
            )
            .font(.system(size: pt(11)).monospacedDigit()).foregroundStyle(Palette.onBase)
            Spacer()
            Button {
                page = .settings
            } label: {
                Image(systemName: "gearshape").font(.system(size: pt(14))).foregroundStyle(Palette.onBase).frame(
                    width: ui(28), height: 26
                )
                .overlay(alignment: .topTrailing) {
                    if !store.news.isEmpty {
                        Circle().fill(Palette.signal).frame(width: ui(7), height: ui(7)).offset(x: -3, y: 3)
                    }
                }
            }.buttonStyle(HoverButtonStyle()).accessibilityLabel(store.t("设置", "Settings"))
        }.padding(.leading, ui(4))
    }
}

/// Entry row for the access scope, used on both the main and settings pages.
struct AccessLink: View {
    @ObservedObject var store: Store
    let open: () -> Void
    var body: some View {
        let (summary, needsAttention) = store.accessSummary
        Button(action: open) {
            HStack {
                Text(store.t("开放范围", "What's open")).font(.system(size: pt(13)))
                Spacer()
                Text(summary).font(.system(size: pt(12))).foregroundStyle(
                    needsAttention ? Palette.signalText : .secondary)
                Image(systemName: "chevron.right").font(.system(size: pt(10), weight: .semibold)).foregroundStyle(
                    .tertiary)
            }.frame(height: ui(30)).contentShape(Rectangle())
        }.buttonStyle(.plain)
    }
}

/// Peer presence: solid green dot when online, hollow ring when not.
struct PresenceDot: View {
    let isOnline: Bool
    var body: some View {
        Circle().fill(isOnline ? Palette.online : .clear)
            .overlay(Circle().strokeBorder(isOnline ? .clear : Color.secondary, lineWidth: 1.5))
            .frame(width: ui(8), height: ui(8)).alignmentGuide(.firstTextBaseline) { $0[.bottom] }
            .accessibilityHidden(true)
    }
}

/// A row in the exchange list. Unread ones get a leading dot.
struct ConversationRow: View {
    @ObservedObject var store: Store
    let t: Conversation
    let tap: () -> Void
    var body: some View {
        Button(action: tap) {
            HStack(alignment: .top, spacing: ui(9)) {
                Circle().fill(t.isNew ? Palette.signal : .clear).frame(width: ui(6), height: ui(6)).padding(.top, ui(6))
                VStack(alignment: .leading, spacing: ui(2)) {
                    HStack(spacing: ui(6)) {
                        Text(who).font(.system(size: pt(12), weight: .medium))
                        Spacer(minLength: ui(4))
                        Text(store.ago(t.at)).font(.system(size: pt(11))).foregroundStyle(.secondary)
                    }
                    Text(snippet).font(.system(size: pt(12))).foregroundStyle(.secondary).lineLimit(2)
                        .multilineTextAlignment(.leading)
                }
            }.padding(.vertical, ui(6)).padding(.trailing, ui(8)).padding(.leading, ui(6))
        }.buttonStyle(HoverButtonStyle())
    }
    var who: String {
        if t.out {
            return t.kind == "reflect"
                ? (t.answered
                    ? store.t("\(store.peer) 那一侧的评论", "Comment from \(store.peer)'s side")
                    : store.t("送去旁听", "Shared with \(store.peer)"))
                : (t.answered
                    ? store.t("\(store.peer) 那一侧的回答", "Answer from \(store.peer)'s side")
                    : store.t("我问的，还没回", "I asked, no answer yet"))
        }
        return t.kind == "reflect"
            ? store.t("我方评了 \(store.peer) 一条", "My side commented for \(store.peer)")
            : store.t("\(store.peer) 问我方", "\(store.peer) asked my side")
    }
    var snippet: String {
        let src = t.answered && t.out ? t.reply : (t.ask.isEmpty ? t.title : t.ask)
        return src.components(separatedBy: "\n").filter {
            !$0.hasPrefix("#") && !$0.trimmingCharacters(in: .whitespaces).isEmpty && $0 != "---"
        }.joined(separator: " ").replacingOccurrences(of: "**", with: "").replacingOccurrences(of: "`", with: "")
    }
}
