import SwiftUI

/// Every color in the UI comes from here, each with a light and a dark variant that follows the system.
///
/// Roles: Cloud Dancer is the base and only ever sits at the very back. Aqua Splash is for things you can act on.
/// Coral means "new message" or "something broke" and is used nowhere else, so it always stands out.
/// Values are on-screen approximations; Pantone doesn't publish official RGB for these swatches.
enum Palette {
    typealias RGB = UInt32

    static let cloudDancer: RGB = 0xF0EEE9  // PANTONE 11-4201
    static let aquaSplash: RGB = 0x85CED1  // PANTONE 14-4812
    static let livingCoral: RGB = 0xFF6F61  // PANTONE 16-1546

    static let base = dynamic(cloudDancer, 0x1E1E1C)
    static let onBase = dynamic(0x1C1F20, 0xF2F2F0).opacity(0.9)  // text placed directly on the base color
    static let card = dynamic(0xFFFFFF, 0xFFFFFF, lightAlpha: 0.94, darkAlpha: 0.09)
    static let well = Color.primary.opacity(0.07)
    static let line = Color.primary.opacity(0.08)

    /// Aqua Splash is very light. As a fill it takes dark text; as text or an icon in light mode, swap in a
    /// darker shade of the same hue.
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
