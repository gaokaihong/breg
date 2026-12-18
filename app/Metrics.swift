import AppKit

/// Three UI sizes, picked in settings. Spacing and controls scale fully; text scales less so the small size stays
/// readable. The text baseline follows the system text size.
enum Metrics {
    enum Size: String, CaseIterable {
        case small, medium, large
        var layout: CGFloat { [.small: 0.82, .medium: 0.9, .large: 1][self]! }
        var text: CGFloat { [.small: 0.9, .medium: 0.95, .large: 1][self]! }
    }
    static var size = Size.medium
    static var systemText: CGFloat { NSFont.preferredFont(forTextStyle: .body).pointSize / 13 }
}

/// Scaled spacing and control size.
func ui(_ value: CGFloat) -> CGFloat { (value * Metrics.size.layout * 2).rounded() / 2 }
/// Scaled font size.
func pt(_ value: CGFloat) -> CGFloat { value * Metrics.size.text * Metrics.systemText }
