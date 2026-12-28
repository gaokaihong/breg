import SwiftUI

struct Card<C: View>: View {
    var pad: CGFloat = 12
    @ViewBuilder var content: C
    var body: some View {
        content.padding(ui(pad)).frame(maxWidth: .infinity, alignment: .leading)
            .background(RoundedRectangle(cornerRadius: ui(12), style: .continuous).fill(Palette.card))
            .overlay(
                RoundedRectangle(cornerRadius: ui(12), style: .continuous).strokeBorder(Palette.line, lineWidth: 0.5))
    }
}
struct SectionTitle: View {
    let text: String
    var body: some View {
        Text(text).font(.system(size: pt(11), weight: .medium)).foregroundStyle(Palette.onBase).padding(.leading, ui(4))
    }
}

@MainActor
func titledCard<C: View>(_ title: String, spacing: CGFloat = 2, @ViewBuilder _ content: () -> C) -> some View {
    VStack(alignment: .leading, spacing: ui(6)) {
        SectionTitle(text: title)
        Card { VStack(alignment: .leading, spacing: ui(spacing)) { content() } }
    }
}

struct HoverButtonStyle: ButtonStyle {
    @State private var over = false
    func makeBody(configuration c: Configuration) -> some View {
        c.label.contentShape(Rectangle())
            .background(
                RoundedRectangle(cornerRadius: ui(8), style: .continuous).fill(
                    Color.primary.opacity(c.isPressed ? 0.10 : over ? 0.05 : 0))
            )
            .onHover { over = $0 }
    }
}

/// A number you can type or step.
struct NumberField: View {
    @Binding var v: Int
    let range: ClosedRange<Int>
    var step = 1
    var width: CGFloat = 44
    let label: String
    @State private var text = ""
    @FocusState private var f: Bool
    var body: some View {
        HStack(spacing: ui(4)) {
            TextField("", text: $text).textFieldStyle(.plain).font(.system(size: pt(13)).monospacedDigit())
                .multilineTextAlignment(.trailing)
                .padding(.horizontal, ui(7)).frame(width: ui(width), height: ui(24))
                .background(RoundedRectangle(cornerRadius: ui(6), style: .continuous).fill(Palette.well))
                .overlay(
                    RoundedRectangle(cornerRadius: ui(6), style: .continuous).strokeBorder(
                        f ? Palette.accentText : .clear, lineWidth: 1.5)
                )
                .focused($f).onSubmit(commit).accessibilityLabel(label)
            Stepper(label, value: $v, in: range, step: step).labelsHidden().controlSize(.small)
        }
        .onAppear { text = "\(v)" }.onChange(of: v) { text = "\($0)" }.onChange(of: f) { if !$0 { commit() } }
    }
    private func commit() {
        if let n = Int(text.trimmingCharacters(in: .whitespaces)) {
            v = min(max(n, range.lowerBound), range.upperBound)
        }
        text = "\(v)"
    }
}

struct SettingRow<T: View>: View {
    let title: String
    var note: String? = nil
    @ViewBuilder var trail: T
    var body: some View {
        HStack(spacing: ui(10)) {
            VStack(alignment: .leading, spacing: ui(1)) {
                Text(title).font(.system(size: pt(13)))
                if let n = note {
                    Text(n).font(.system(size: pt(11))).foregroundStyle(.secondary).fixedSize(
                        horizontal: false, vertical: true)
                }
            }
            Spacer(minLength: ui(8))
            trail
        }.frame(minHeight: ui(30))
    }
}
struct Separator: View {
    var body: some View { Rectangle().fill(Palette.line).frame(height: 0.5).padding(.vertical, ui(5)) }
}
/// Custom-drawn switch. The system one goes gray when the window isn't key, which reads as "off".
struct SwitchStyle: ToggleStyle {
    var big = false
    func makeBody(configuration c: Configuration) -> some View {
        let w = ui(big ? 42 : 34)
        let h = ui(big ? 24 : 20)
        return Button {
            withAnimation(.easeOut(duration: 0.15)) { c.isOn.toggle() }
        } label: {
            Capsule().fill(c.isOn ? Palette.accent : Color.primary.opacity(0.18)).frame(width: w, height: h)
                .overlay(Capsule().strokeBorder(c.isOn ? Palette.accentText.opacity(0.35) : .clear, lineWidth: 0.5))
                .overlay(alignment: c.isOn ? .trailing : .leading) {
                    Circle().fill(.white).shadow(color: .black.opacity(0.18), radius: 1, y: 0.5).padding(ui(2))
                }
        }.buttonStyle(.plain).accessibilityRepresentation { Toggle(isOn: c.$isOn) { c.label } }
    }
}
struct SwitchControl: View {
    let l: String
    @Binding var on: Bool
    var body: some View { Toggle(l, isOn: $on).toggleStyle(SwitchStyle()) }
}

/// Inline editable text. Commits on Return or when focus leaves.
struct NameField: View {
    let label: String
    @Binding var name: String
    @State private var text = ""
    @FocusState private var isFocused: Bool
    var body: some View {
        TextField(label, text: $text).textFieldStyle(.plain).font(.system(size: pt(13))).multilineTextAlignment(
            .trailing
        )
        .padding(.horizontal, ui(8)).frame(width: ui(130), height: ui(24))
        .background(RoundedRectangle(cornerRadius: ui(6), style: .continuous).fill(Palette.well))
        .overlay(
            RoundedRectangle(cornerRadius: ui(6), style: .continuous).strokeBorder(
                isFocused ? Palette.accentText : .clear, lineWidth: 1.5)
        )
        .focused($isFocused).onSubmit(commit).accessibilityLabel(label)
        .onAppear { text = name }.onChange(of: isFocused) { if !$0 { commit() } }
    }
    private func commit() {
        let trimmed = text.trimmingCharacters(in: .whitespacesAndNewlines)
        if trimmed.isEmpty { text = name } else { name = String(trimmed.prefix(20)) }
    }
}
