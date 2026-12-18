import SwiftUI

// 一套很小的视觉语言：一种强调色、两级底色、三级文字，其余交给系统。
enum Palette {
    static func dyn(_ l: (Double, Double, Double), _ d: (Double, Double, Double)) -> Color {
        Color(
            nsColor: NSColor(name: nil) { a in
                let c = a.bestMatch(from: [.aqua, .darkAqua]) == .darkAqua ? d : l
                return NSColor(srgbRed: c.0, green: c.1, blue: c.2, alpha: 1)
            })
    }
    static let accent = dyn((0.05, 0.48, 0.40), (0.29, 0.79, 0.66))
    static let warn = dyn((0.72, 0.42, 0.05), (0.94, 0.70, 0.33))
    static let bg = dyn((0.965, 0.967, 0.965), (0.115, 0.122, 0.122))
    static let card = dyn((1, 1, 1), (0.168, 0.176, 0.176))
    static let well = dyn((0.925, 0.93, 0.927), (0.225, 0.235, 0.235))
    static let line = Color.primary.opacity(0.08)
}

struct Card<C: View>: View {
    var pad: CGFloat = 12
    @ViewBuilder var content: C
    var body: some View {
        content.padding(pad).frame(maxWidth: .infinity, alignment: .leading)
            .background(RoundedRectangle(cornerRadius: 12, style: .continuous).fill(Palette.card))
            .overlay(RoundedRectangle(cornerRadius: 12, style: .continuous).strokeBorder(Palette.line, lineWidth: 0.5))
    }
}
struct SectionTitle: View {
    let text: String
    var body: some View {
        Text(text).font(.system(size: 11, weight: .medium)).foregroundStyle(.secondary).padding(.leading, 4)
    }
}

struct HoverButtonStyle: ButtonStyle {
    @State private var over = false
    func makeBody(configuration c: Configuration) -> some View {
        c.label.contentShape(Rectangle())
            .background(
                RoundedRectangle(cornerRadius: 8, style: .continuous).fill(
                    Color.primary.opacity(c.isPressed ? 0.10 : over ? 0.05 : 0))
            )
            .onHover { over = $0 }
    }
}

/// 数字可以直接改，也可以点上下。
struct NumberField: View {
    @Binding var v: Int
    let range: ClosedRange<Int>
    var step = 1
    var width: CGFloat = 44
    let label: String
    @State private var text = ""
    @FocusState private var f: Bool
    var body: some View {
        HStack(spacing: 4) {
            TextField("", text: $text).textFieldStyle(.plain).font(.system(size: 13).monospacedDigit())
                .multilineTextAlignment(.trailing)
                .padding(.horizontal, 7).frame(width: width, height: 24)
                .background(RoundedRectangle(cornerRadius: 6, style: .continuous).fill(Palette.well))
                .overlay(
                    RoundedRectangle(cornerRadius: 6, style: .continuous).strokeBorder(
                        f ? Palette.accent : .clear, lineWidth: 1.5)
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
        HStack(spacing: 10) {
            VStack(alignment: .leading, spacing: 1) {
                Text(title).font(.system(size: 13))
                if let n = note {
                    Text(n).font(.system(size: 11)).foregroundStyle(.secondary).fixedSize(
                        horizontal: false, vertical: true)
                }
            }
            Spacer(minLength: 8)
            trail
        }.frame(minHeight: 30)
    }
}
struct Separator: View {
    var body: some View { Rectangle().fill(Palette.line).frame(height: 0.5).padding(.vertical, 5) }
}
/// 自己画的开关：窗口没激活时系统开关会变灰，看着像关的。
struct SwitchStyle: ToggleStyle {
    var big = false
    func makeBody(configuration c: Configuration) -> some View {
        let w: CGFloat = big ? 50 : 34
        let h: CGFloat = big ? 29 : 20
        return Button {
            withAnimation(.easeOut(duration: 0.15)) { c.isOn.toggle() }
        } label: {
            Capsule().fill(c.isOn ? Palette.accent : Color.primary.opacity(0.18)).frame(width: w, height: h)
                .overlay(alignment: c.isOn ? .trailing : .leading) {
                    Circle().fill(.white).shadow(color: .black.opacity(0.18), radius: 1, y: 0.5).padding(2)
                }
        }.buttonStyle(.plain).accessibilityRepresentation { Toggle(isOn: c.$isOn) { c.label } }
    }
}
struct SwitchControl: View {
    let l: String
    @Binding var on: Bool
    var body: some View { Toggle(l, isOn: $on).toggleStyle(SwitchStyle()) }
}
