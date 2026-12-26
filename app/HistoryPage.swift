import SwiftUI

/// Chrome for secondary pages: title, back button, scrolling content.
struct SubPage<C: View>: View {
    @ObservedObject var store: Store
    let title: String
    let back: () -> Void
    @ViewBuilder var content: C
    var body: some View {
        VStack(spacing: 0) {
            ZStack {
                Text(title).font(.system(size: pt(13), weight: .semibold)).foregroundStyle(Palette.onBase)
                HStack {
                    Button(action: back) {
                        HStack(spacing: ui(3)) {
                            Image(systemName: "chevron.left").font(.system(size: pt(11), weight: .semibold))
                            Text(store.t("Back")).font(.system(size: pt(12)))
                        }.padding(.horizontal, ui(7)).frame(height: ui(26))
                    }.buttonStyle(HoverButtonStyle()).foregroundStyle(Palette.onBase)
                    Spacer()
                }
            }.padding(.horizontal, ui(8)).padding(.top, ui(9)).padding(.bottom, ui(5))
            ScrollView {
                VStack(alignment: .leading, spacing: ui(14)) { content }.padding(.horizontal, ui(12)).padding(
                    .bottom, ui(14)
                )
                .padding(.top, ui(4))
            }.frame(height: ui(520))
        }
    }
}

/// History, newest first: my questions, the peer's questions, and comments.
struct HistoryPage: View {
    @ObservedObject var store: Store
    @Binding var page: Page
    var body: some View {
        let threads = store.threads
        Card(pad: 5) {
            VStack(spacing: ui(2)) {
                ForEach(threads) { t in ConversationRow(store: store, t: t) { page = .thread(t.id) } }
            }
        }
        if threads.count >= 30 {  // as many as the daemon passes on
            Text(store.t("These are the latest 30. The mailbox folder has all of them; you can open it from Settings."))
                .font(.system(size: pt(11))).foregroundStyle(Palette.onBase).fixedSize(
                    horizontal: false, vertical: true
                )
                .padding(.horizontal, ui(4))
        }
    }
}

/// One full exchange: the question on top, the reply below.
struct ConversationPage: View {
    @ObservedObject var store: Store
    let id: String
    var body: some View {
        if let t = store.threads.first(where: { $0.id == id }) {
            block(t.out ? store.me : store.peer, t.ask.isEmpty ? t.title : t.ask, false)
            if t.answered {
                block(
                    store.t("\(t.out ? store.peer : store.me)'s agent"),
                    t.reply, true)
            } else {
                Text(
                    t.out
                        ? store.t("No reply yet. Usually within a minute if they're online.")
                        : store.t("Not answered yet.")
                ).font(.system(size: pt(12))).foregroundStyle(Palette.onBase).padding(.leading, ui(4))
            }
            details(t)
        }
    }
    /// Provenance of the exchange, for tracing it back later.
    func details(_ t: Conversation) -> some View {
        let rows = detailRows(t)
        return VStack(alignment: .leading, spacing: ui(6)) {
            SectionTitle(text: store.t("Details"))
            Card {
                Grid(alignment: .leadingFirstTextBaseline, horizontalSpacing: ui(14), verticalSpacing: ui(5)) {
                    ForEach(rows, id: \.0) { label, value in
                        GridRow {
                            Text(label).foregroundStyle(.secondary)
                            Text(value).textSelection(.enabled).fixedSize(horizontal: false, vertical: true)
                        }
                    }
                }.font(.system(size: pt(12)))
            }
        }
    }
    private func detailRows(_ t: Conversation) -> [(String, String)] {
        let (ask, reply) = (t.askRecord, t.replyRecord)
        let agent = { (record: JSON) -> String? in
            let names = ["claude": "Claude Code", "codex": "Codex"]
            let name = (record["agent"] as? String).map { names[$0] ?? $0 }
            let parts = [name, record["model"] as? String, record["effort"] as? String].compactMap { $0 }
            return parts.isEmpty ? nil : parts.joined(separator: "  ")
        }
        let seconds = store.num(reply["seconds"]).map { store.t("\(Int($0)) s") }
        let earlier = store.num(reply["earlier"]).map { store.t("last \(Int($0)) exchanges") }
        let rows: [(String, String?)] = [
            (store.t("Sent"), store.fullTime(ask["sent_at"])),
            (store.t("Conversation"), ask["conversation"] as? String),
            (store.t("Project"), ask["project"] as? String),
            (store.t("Sender's agent"), agent(ask)),
            (store.t("Replied"), store.fullTime(reply["answered_at"])),
            (store.t("Replying agent"), agent(reply)),
            (store.t("Picked up from"), earlier),
            (store.t("Took"), seconds),
        ]
        return rows.compactMap { label, value in value.map { (label, $0) } }
    }
    func block(_ who: String, _ text: String, _ tint: Bool) -> some View {
        VStack(alignment: .leading, spacing: ui(6)) {
            SectionTitle(text: who)
            VStack(alignment: .leading, spacing: ui(6)) {
                ForEach(
                    Array(
                        text.components(separatedBy: "\n").filter {
                            !$0.trimmingCharacters(in: .whitespaces).isEmpty && $0 != "---"
                        }.enumerated()), id: \.offset
                ) { _, l in line(l) }
            }.textSelection(.enabled).padding(ui(12)).frame(maxWidth: .infinity, alignment: .leading)
                .background(
                    RoundedRectangle(cornerRadius: ui(12), style: .continuous).fill(
                        Palette.accent.opacity(tint ? 0.30 : 0))
                )
                .background(RoundedRectangle(cornerRadius: ui(12), style: .continuous).fill(Palette.card))
                .overlay(
                    RoundedRectangle(cornerRadius: ui(12), style: .continuous).strokeBorder(
                        Palette.line, lineWidth: 0.5))
        }
    }
    func line(_ l: String) -> some View {
        let h = l.hasPrefix("#")
        let raw = h ? String(l.drop { $0 == "#" || $0 == " " }) : l
        let indent = CGFloat(min(l.prefix { $0 == " " }.count, 6)) * 3
        let body = raw.trimmingCharacters(in: .whitespaces)
        let shown = body.hasPrefix("- ") ? "•  " + body.dropFirst(2) : body
        return Text(
            (try? AttributedString(markdown: shown, options: .init(interpretedSyntax: .inlineOnlyPreservingWhitespace)))
                ?? AttributedString(shown)
        )
        .font(.system(size: pt(12.5), weight: h ? .semibold : .regular)).lineSpacing(2).padding(.leading, indent)
        .fixedSize(
            horizontal: false, vertical: true)
    }
}
