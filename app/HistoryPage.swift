import SwiftUI

/// 次级页的外框：标题、返回、可滚动的内容。
struct SubPage<C: View>: View {
    @ObservedObject var store: Store
    let title: String
    let back: () -> Void
    @ViewBuilder var content: C
    var body: some View {
        VStack(spacing: 0) {
            ZStack {
                Text(title).font(.system(size: 13, weight: .semibold)).foregroundStyle(Palette.onBase)
                HStack {
                    Button(action: back) {
                        HStack(spacing: 3) {
                            Image(systemName: "chevron.left").font(.system(size: 11, weight: .semibold))
                            Text(store.t("返回", "Back")).font(.system(size: 12))
                        }.padding(.horizontal, 7).frame(height: 26)
                    }.buttonStyle(HoverButtonStyle()).foregroundStyle(Palette.onBase)
                    Spacer()
                }
            }.padding(.horizontal, 8).padding(.top, 9).padding(.bottom, 5)
            ScrollView {
                VStack(alignment: .leading, spacing: 14) { content }.padding(.horizontal, 12).padding(.bottom, 14)
                    .padding(.top, 4)
            }.frame(height: 520)
        }
    }
}

/// 往来记录：我问的、对方问的、旁听的，新的在前。
struct HistoryPage: View {
    @ObservedObject var store: Store
    @Binding var page: Page
    var body: some View {
        Card(pad: 5) {
            VStack(spacing: 2) {
                ForEach(store.threads) { t in ConversationRow(store: store, t: t) { page = .thread(t.id) } }
            }
        }
    }
}

/// 一次往来的全文：上面是问，下面是答。
struct ConversationPage: View {
    @ObservedObject var store: Store
    let id: String
    var body: some View {
        if let t = store.threads.first(where: { $0.id == id }) {
            block(t.out ? store.me : store.peer, t.ask.isEmpty ? t.title : t.ask, false)
            if t.answered {
                block(
                    store.t("\(t.out ? store.peer : store.me) 那一侧的代理", "\(t.out ? store.peer : store.me)'s agent"),
                    t.reply, true)
            } else {
                Text(
                    t.out
                        ? store.t("还没回。对方在线的话，一般一分钟内到。", "No reply yet. Usually within a minute if they're online.")
                        : store.t("还没答。", "Not answered yet.")
                ).font(.system(size: 12)).foregroundStyle(Palette.onBase).padding(.leading, 4)
            }
            if !t.meta.isEmpty {
                Text(t.meta.replacingOccurrences(of: "｜", with: "  ")).font(.system(size: 11)).foregroundStyle(
                    .secondary
                ).padding(.leading, 4)
            }
        }
    }
    func block(_ who: String, _ text: String, _ tint: Bool) -> some View {
        VStack(alignment: .leading, spacing: 6) {
            SectionTitle(text: who)
            VStack(alignment: .leading, spacing: 6) {
                ForEach(
                    Array(
                        text.components(separatedBy: "\n").filter {
                            !$0.trimmingCharacters(in: .whitespaces).isEmpty && $0 != "---"
                        }.enumerated()), id: \.offset
                ) { _, l in line(l) }
            }.textSelection(.enabled).padding(12).frame(maxWidth: .infinity, alignment: .leading)
                .background(
                    RoundedRectangle(cornerRadius: 12, style: .continuous).fill(Palette.accent.opacity(tint ? 0.30 : 0))
                )
                .background(RoundedRectangle(cornerRadius: 12, style: .continuous).fill(Palette.card))
                .overlay(
                    RoundedRectangle(cornerRadius: 12, style: .continuous).strokeBorder(Palette.line, lineWidth: 0.5))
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
        .font(.system(size: 12.5, weight: h ? .semibold : .regular)).lineSpacing(2).padding(.leading, indent).fixedSize(
            horizontal: false, vertical: true)
    }
}
