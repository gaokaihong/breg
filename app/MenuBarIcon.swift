import AppKit

/// 菜单栏里的标志：连着的时候水一直在流，断开就停在完整的标志上。
///
/// 它会从早动到晚，所以一圈的图只在开头画一次，之后轮着换；停住的那一段什么都不做。
final class MenuBarIcon {
    private static let framesPerSecond = 15.0
    private static let full = Logo.menuImage()
    private static let frames: [NSImage?] = {
        let count = Int(Logo.phase * 3 * framesPerSecond)
        return (0..<count).map { index in
            Logo.filled(at: Double(index) / framesPerSecond).map { Logo.menuImage(range: $0, isFull: false) }
        }
    }()

    private weak var button: NSStatusBarButton?
    private var timer: Timer?
    private var index = 0
    private var isShowingFull = false

    init(button: NSStatusBarButton?) {
        self.button = button
        showFull()
    }

    func setFlowing(_ isFlowing: Bool) {
        let shouldFlow = isFlowing && !NSWorkspace.shared.accessibilityDisplayShouldReduceMotion
        if shouldFlow == (timer != nil) { return }
        timer?.invalidate()
        timer = nil
        index = 0
        if shouldFlow {
            let timer = Timer(timeInterval: 1 / Self.framesPerSecond, repeats: true) { [weak self] _ in self?.advance()
            }
            timer.tolerance = 0.02  // 让系统把唤醒凑到一起，省电
            RunLoop.main.add(timer, forMode: .common)
            self.timer = timer
        } else {
            showFull()
        }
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
}
