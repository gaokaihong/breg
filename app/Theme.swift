import SwiftUI

typealias RGB = UInt32

/// 配色。主色固定是 Aqua Splash，可以换的是底色。
///
/// 分工：底色占大面积，只铺在最底层；主色只用在开关、选中、按钮这些能操作的地方；
/// 第三种颜色只给“有新消息”和“出问题了”，别处不用，这样一眼就能看到。
/// 色值是 Pantone 色号的屏幕近似值，Pantone 没有公布官方的屏幕色值。
struct Theme: Identifiable {
    let id: String
    let name: String
    let swatch: RGB
    let lightBase: RGB
    let darkBase: RGB
    let signal: RGB

    static let aquaSplash: RGB = 0x85CED1  // PANTONE 14-4812，2027
    static let livingCoral: RGB = 0xFF6F61  // PANTONE 16-1546，2019

    static let all = [
        Theme(
            id: "cloud", name: "Cloud Dancer", swatch: 0xF0EEE9, lightBase: 0xF0EEE9, darkBase: 0x1E1E1C,
            signal: livingCoral),
        Theme(
            id: "coral", name: "Living Coral", swatch: livingCoral, lightBase: livingCoral, darkBase: 0x4A211C,
            signal: livingCoral),
        Theme(
            id: "peach", name: "Peach Fuzz", swatch: 0xFFBE98, lightBase: 0xFFBE98, darkBase: 0x3A281E,
            signal: livingCoral),
        Theme(
            id: "mocha", name: "Mocha Mousse", swatch: 0xA47864, lightBase: 0xA47864, darkBase: 0x2F231D,
            signal: livingCoral),
    ]
    static func named(_ id: String) -> Theme { all.first { $0.id == id } ?? all[0] }
}

/// 界面里用到的颜色，都从这里取，各自带深浅两套。
enum Palette {
    static var theme = Theme.all[0]

    static var base: Color { dynamic(theme.lightBase, theme.darkBase) }
    static var onBase: Color { dynamic(0x1C1F20, 0xF2F2F0).opacity(0.9) }  // 直接写在底色上的字
    static var card: Color { dynamic(0xFFFFFF, 0xFFFFFF, lightAlpha: 0.94, darkAlpha: 0.09) }
    static var well: Color { Color.primary.opacity(0.07) }
    static var line: Color { Color.primary.opacity(0.08) }

    /// Aqua Splash 很浅，当底色时上面压深色的字；要当字或图标用时，浅色模式下换成同色相的深色才看得清。
    static var accent: Color { dynamic(Theme.aquaSplash, Theme.aquaSplash) }
    static var accentText: Color { dynamic(0x1B6E74, 0x9CDCDE) }
    static var onAccent: Color { Color(nsColor: color(0x0F3236)) }
    static var signal: Color { dynamic(theme.signal, 0xFF8577) }
    static var signalText: Color { dynamic(0xB93A2D, 0xFF9C90) }

    private static func dynamic(_ light: RGB, _ dark: RGB, lightAlpha: CGFloat = 1, darkAlpha: CGFloat = 1) -> Color {
        Color(
            nsColor: NSColor(name: nil) { appearance in
                let isDark = appearance.bestMatch(from: [.aqua, .darkAqua]) == .darkAqua
                return color(isDark ? dark : light, alpha: isDark ? darkAlpha : lightAlpha)
            })
    }
    static func color(_ rgb: RGB, alpha: CGFloat = 1) -> NSColor {
        let part = { (shift: RGB) in CGFloat((rgb >> shift) & 0xFF) / 255 }
        return NSColor(srgbRed: part(16), green: part(8), blue: part(0), alpha: alpha)
    }
}
