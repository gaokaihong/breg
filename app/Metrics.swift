import AppKit

/// 界面大小分三档，在设置里选。间距、控件按档位缩放；字缩得少一些，小档也看得清。
/// 字的基准跟随系统设置里的文字大小。
enum Metrics {
    enum Size: String, CaseIterable {
        case small, medium, large
        var layout: CGFloat { [.small: 0.82, .medium: 0.9, .large: 1][self]! }
        var text: CGFloat { [.small: 0.9, .medium: 0.95, .large: 1][self]! }
    }
    static var size = Size.medium
    static var systemText: CGFloat { NSFont.preferredFont(forTextStyle: .body).pointSize / 13 }
}

/// 间距和控件的尺寸。
func ui(_ value: CGFloat) -> CGFloat { (value * Metrics.size.layout * 2).rounded() / 2 }
/// 字的大小。
func pt(_ value: CGFloat) -> CGFloat { value * Metrics.size.text * Metrics.systemText }
