import SwiftUI

/// 界面里用到的颜色，都从这里取，各自带深浅两套，跟随系统。
///
/// 分工：底色 Cloud Dancer 占大面积，只铺在最底层；主色 Aqua Splash 只给能操作的地方；
/// 珊瑚橘只给“有新消息”和“出问题了”，别处不用，这样一眼就能看到。
/// 色值是 Pantone 色号的屏幕近似值，Pantone 没有公布官方的屏幕色值。
enum Palette {
    typealias RGB = UInt32

    static let cloudDancer: RGB = 0xF0EEE9  // PANTONE 11-4201
    static let aquaSplash: RGB = 0x85CED1  // PANTONE 14-4812
    static let livingCoral: RGB = 0xFF6F61  // PANTONE 16-1546

    static let base = dynamic(cloudDancer, 0x1E1E1C)
    static let onBase = dynamic(0x1C1F20, 0xF2F2F0).opacity(0.9)  // 直接写在底色上的字
    static let card = dynamic(0xFFFFFF, 0xFFFFFF, lightAlpha: 0.94, darkAlpha: 0.09)
    static let well = Color.primary.opacity(0.07)
    static let line = Color.primary.opacity(0.08)

    /// Aqua Splash 很浅，铺成色块时上面压深色的字；要当字或图标用时，浅色模式下换成同色相的深色才看得清。
    static let accent = dynamic(aquaSplash, aquaSplash)
    static let accentText = dynamic(0x1B6E74, 0x9CDCDE)
    static let onAccent = dynamic(0x0F3236, 0x0F3236)

    static let signal = dynamic(livingCoral, 0xFF8577)
    static let signalText = dynamic(0xB93A2D, 0xFF9C90)
    static let online = dynamic(0x2FA36B, 0x5BD394)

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
