import AppKit

/// Menu bar mark: water keeps flowing while connected, and rests on the full mark when disconnected.
///
/// The menu bar only mirrors the button's image. Layer animations don't play there, so frames have to be swapped
/// by hand, and every swap costs a system redraw. Hence: low fps, frames rendered once, no swaps while holding,
/// and idle when nobody's looking or on Low Power Mode.
final class MenuBarIcon {
    private static let framesPerSecond = 10.0
    private static let full = image(range: nil)
    private static let frames: [NSImage?] = {
        let count = Int(Logo.phase * 3 * framesPerSecond)
        return (0..<count).map { index in
            Logo.filled(at: Double(index) / framesPerSecond).map { image(range: $0) }
        }
    }()

    private weak var button: NSStatusBarButton?
    private var timer: Timer?
    private var index = 0
    private var isShowingFull = false
    private var isConnected = false
    private var isScreenVisible = true

    init(button: NSStatusBarButton) {
        self.button = button
        button.imagePosition = .imageLeading
        showFull()
        let workspace = NSWorkspace.shared.notificationCenter
        watch(workspace, NSWorkspace.screensDidSleepNotification) { $0.isScreenVisible = false }
        watch(workspace, NSWorkspace.screensDidWakeNotification) { $0.isScreenVisible = true }
        watch(workspace, NSWorkspace.sessionDidResignActiveNotification) { $0.isScreenVisible = false }
        watch(workspace, NSWorkspace.sessionDidBecomeActiveNotification) { $0.isScreenVisible = true }
        watch(workspace, NSWorkspace.accessibilityDisplayOptionsDidChangeNotification) { _ in }
        watch(.default, .NSProcessInfoPowerStateDidChange) { _ in }
    }

    func setFlowing(_ value: Bool) {
        isConnected = value
        update()
    }

    private func watch(
        _ center: NotificationCenter, _ name: Notification.Name, change: @escaping (MenuBarIcon) -> Void
    ) {
        center.addObserver(forName: name, object: nil, queue: .main) { [weak self] _ in
            guard let self else { return }
            change(self)
            self.update()
        }
    }

    private func update() {
        let shouldFlow =
            isConnected && isScreenVisible && !ProcessInfo.processInfo.isLowPowerModeEnabled
            && !NSWorkspace.shared.accessibilityDisplayShouldReduceMotion
        if shouldFlow == (timer != nil) { return }
        timer?.invalidate()
        timer = nil
        index = 0
        guard shouldFlow else { return showFull() }
        let timer = Timer(timeInterval: 1 / Self.framesPerSecond, repeats: true) { [weak self] _ in self?.advance() }
        timer.tolerance = 0.02  // let the system coalesce wakeups to save power
        RunLoop.main.add(timer, forMode: .common)
        self.timer = timer
    }

    private func advance() {
        index = (index + 1) % Self.frames.count
        if let frame = Self.frames[index] {
            button?.image = frame
            isShowingFull = false
        } else if !isShowingFull {
            showFull()
        }
    }

    private func showFull() {
        button?.image = Self.full
        isShowingFull = true
    }

    /// Template image, so the system tints it to match the menu bar.
    private static func image(range: ClosedRange<CGFloat>?) -> NSImage {
        let side = 18
        let scale = 2
        let context = CGContext(
            data: nil, width: side * scale, height: side * scale, bitsPerComponent: 8, bytesPerRow: 0,
            space: CGColorSpaceCreateDeviceRGB(), bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue)!
        context.translateBy(x: 0, y: CGFloat(side * scale))
        context.scaleBy(x: CGFloat(scale), y: -CGFloat(scale))
        context.translateBy(x: 1.5, y: 1.5)
        Logo.draw(in: context, size: CGFloat(side) - 3, range: range)
        let image = NSImage(cgImage: context.makeImage()!, size: NSSize(width: side, height: side))
        image.isTemplate = true
        return image
    }
}
