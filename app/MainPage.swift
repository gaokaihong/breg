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
                    SubPage(store: store, title: store.t("Settings"), back: { page = .main }) {
                        SettingsPage(store: store, page: $page)
                    }
                case .access(let fromSettings):
                    SubPage(
                        store: store, title: store.t("What's open"),
                        back: { page = fromSettings ? .settings : .main }
                    ) { AccessPage(store: store, page: $page, fromSettings: fromSettings) }
                case .place(let path, let fromSettings):
                    SubPage(
                        store: store, title: (path as NSString).lastPathComponent,
                        back: { page = .access(fromSettings: fromSettings) }
                    ) { PlacePage(store: store, page: $page, path: path, fromSettings: fromSettings) }
                case .all:
                    SubPage(store: store, title: store.t("History"), back: { page = .main }) {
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
            if let warning = store.state["leftover"] as? String, !warning.isEmpty {
                Text(store.said(warning)).font(.system(size: pt(11))).foregroundStyle(Palette.signalText)
                    .fixedSize(horizontal: false, vertical: true).padding(.horizontal, ui(4))
            }
            Group {
                ask
                VStack(alignment: .leading, spacing: ui(6)) {
                    SectionTitle(text: store.t("When \(store.peer)'s agent speaks up"))
                    modes
                }
                recent
            }.disabled(!store.on).opacity(store.on ? 1 : 0.42)
            foot
        }.padding(ui(12))
    }
    var hero: some View {
        Card(pad: 12) {
            HStack(spacing: ui(12)) {
                connectionIcon
                VStack(alignment: .leading, spacing: ui(2)) {
                    Text(headline).font(.system(size: pt(14), weight: .semibold))
                    HStack(alignment: .firstTextBaseline, spacing: ui(6)) {
                        if store.link == "ok" { PresenceDot(isOnline: store.peerStatus == .online) }
                        Text(status).font(.system(size: pt(12))).foregroundStyle(.secondary).lineLimit(2)
                            .fixedSize(horizontal: false, vertical: true)
                    }
                }
                Spacer(minLength: ui(4))
                Toggle(store.t("Connection"), isOn: store.bind("connected", true)).toggleStyle(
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
    var headline: String {
        switch store.link {
        case "off": return store.t("Disconnected")
        case "stopped": return store.t("Not running")
        case "error": return store.t("Can't reach mailbox")
        case "connecting": return store.t("Connecting…")
        default: return store.t("Connected")
        }
    }
    var status: String {
        switch store.link {
        case "off": return store.t("Nothing is sent, received or shared")
        case "stopped": return store.t("The background service isn't responding. Log out and back in")
        case "error": return store.said(store.state["error"] as? String ?? "")
        case "connecting": return store.t("This takes a few seconds")
        default:
            if let w = store.working, let t = w["title"] as? String {
                return store.t("Replying to \(store.peer): \(t)")
            }
            return store.peerStatusText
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
                    store.t("\(askLength) characters, over \(Self.maxAsk): \(store.peer)'s agent won't see all of it. Shorten it if you can.")
                ).font(.system(size: pt(11))).foregroundStyle(Palette.signalText)
                    .fixedSize(horizontal: false, vertical: true).padding(.horizontal, ui(4))
            }
        }
    }
    var askField: some View {
        HStack(spacing: ui(6)) {
            TextField(store.t("Ask \(store.peer)'s side"), text: $q, axis: .vertical)
                .textFieldStyle(.plain).font(.system(size: pt(13))).lineLimit(1...5).onSubmit(send)
            Button(action: send) {
                Image(systemName: sending ? "ellipsis" : "arrow.up").font(.system(size: pt(12), weight: .bold))
                    .foregroundStyle(empty ? Color.secondary : Palette.onAccent).frame(width: ui(24), height: ui(24))
                    .background(Circle().fill(empty ? Palette.well : Palette.accent))
            }.buttonStyle(.plain).disabled(empty || sending).accessibilityLabel(store.t("Send"))
        }
        .padding(.leading, ui(12)).padding(.trailing, ui(7)).padding(.vertical, ui(7))
        .background(RoundedRectangle(cornerRadius: ui(12), style: .continuous).fill(Palette.card))
        .overlay(RoundedRectangle(cornerRadius: ui(12), style: .continuous).strokeBorder(Palette.line, lineWidth: 0.5))
    }
    var empty: Bool { q.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty }
    func send() {
        let draft = q
        let t = draft.trimmingCharacters(in: .whitespacesAndNewlines)
        if t.isEmpty || sending { return }
        sending = true
        store.run(["ask", t, "--menu"]) { ok, m in
            sending = false
            if ok {
                // Sending may finish after the next question is already being typed.
                if q == draft { q = "" }
                store.poke()
                let sent = store.t("Sent. A dot appears when the answer arrives")
                store.say(m.hasSuffix(".md") ? sent : m)  // otherwise it's waiting here for the network, and says so
            } else {
                store.say(m)
            }
        }
    }
    var modes: some View {
        Card(pad: 5) {
            VStack(spacing: ui(2)) {
                opt("ask", "hand.raised", store.t("Only when I ask"), store.t("Quiet otherwise"))
                opt(
                    "before", "bolt", store.t("As soon as I send"), store.t("With my agent")
                )
                opt(
                    "after", "checkmark.bubble", store.t("After my agent replies"),
                    store.t("Both what I said and the answer"))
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
    @ViewBuilder var recent: some View {
        let threads = store.threads
        if !threads.isEmpty {
            VStack(alignment: .leading, spacing: ui(6)) {
                HStack {
                    SectionTitle(text: store.t("Recent"))
                    Spacer()
                    Button(store.t("See all")) { page = .all }.buttonStyle(.plain).font(.system(size: pt(11)))
                        .foregroundStyle(Palette.onBase).padding(.trailing, ui(4))
                }
                Card(pad: 5) {
                    VStack(spacing: ui(2)) {
                        ForEach(threads.filter { !$0.quiet }.prefix(3)) { t in
                            ConversationRow(store: store, t: t) { page = .thread(t.id) }
                        }
                    }
                }
            }
        }
    }
    var foot: some View {
        HStack(spacing: ui(4)) {
            Text(
                store.t("Today for \(store.peer): \(store.used("answer"))/\(store.int("caps.answer", 40)) answers, \(store.used("reflect"))/\(store.int("caps.reflect", 80)) comments")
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
            }.buttonStyle(HoverButtonStyle()).accessibilityLabel(store.t("Settings"))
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
                Text(store.t("What's open")).font(.system(size: pt(13)))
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
                    ? store.t("Comment from \(store.peer)'s side")
                    : store.t("Shared with \(store.peer)"))
                : (t.answered
                    ? store.t("Answer from \(store.peer)'s side")
                    : store.t("I asked, no answer yet"))
        }
        guard t.kind == "reflect" else { return store.t("\(store.peer) asked my side") }
        return t.answered
            ? store.t("My side commented for \(store.peer)") : store.t("\(store.peer) shared this with my side")
    }
    var snippet: String {
        let src = t.answered && t.out ? t.reply : (t.ask.isEmpty ? t.title : t.ask)
        return src.components(separatedBy: "\n").filter {
            !$0.hasPrefix("#") && !$0.trimmingCharacters(in: .whitespaces).isEmpty && $0 != "---"
        }.joined(separator: " ").replacingOccurrences(of: "**", with: "").replacingOccurrences(of: "`", with: "")
    }
}
