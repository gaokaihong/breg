import SwiftUI
import AppKit

final class App: NSObject, NSApplicationDelegate, NSPopoverDelegate {
    let store = Store()
    var item: NSStatusItem!
    let pop = NSPopover()
    var shown = ""
    private var ticker: Timer?
    func applicationDidFinishLaunching(_ n: Notification) {
        item = NSStatusBar.system.statusItem(withLength: NSStatusItem.variableLength)
        item.button?.action = #selector(toggle)
        item.button?.target = self
        item.button?.sendAction(on: [.leftMouseUp, .rightMouseUp])
        pop.behavior = .transient
        pop.delegate = self
        store.onChange = { [weak self] in self?.icon() }
        store.start()
        if CommandLine.arguments.contains("--open") {
            DispatchQueue.main.asyncAfter(deadline: .now() + 0.6) { self.toggle() }
        }
    }
    func icon() {
        let s = store
        let bad = ["error", "stopped"].contains(s.link)
        let key = "\(s.on)\(bad)\(s.unread)\(s.working != nil)\(s.link)\(s.zh)"
        let st = s.on ? (bad ? s.t("连不上信箱", "Can't reach mailbox") : s.peerState.0) : s.t("已断开", "Disconnected")
        item.button?.toolTip = "BREG：" + st + (s.unread > 0 ? s.t("，\(s.unread) 条新回复", ", \(s.unread) new") : "")
        if key == shown { return }
        shown = key
        item.button?.image = Logo.menuImage()
        item.button?.alphaValue = s.on && !bad ? 1 : 0.45
        animate(s.on && (s.working != nil || s.link == "connecting"))
        item.button?.title = bad ? " !" : s.unread > 0 ? " \(s.unread)" : ""
        item.button?.imagePosition = .imageLeading
    }
    /// 替我回对方时，菜单栏的标志也流动；停下来就回到完整的标志。
    private func animate(_ isMoving: Bool) {
        if isMoving == (ticker != nil) { return }
        ticker?.invalidate()
        ticker = nil
        guard isMoving, !NSWorkspace.shared.accessibilityDisplayShouldReduceMotion else { return }
        let began = Date()
        ticker = Timer.scheduledTimer(withTimeInterval: 1.0 / 24, repeats: true) { [weak self] _ in
            let range = Logo.filled(at: Date().timeIntervalSince(began))
            self?.item.button?.image = Logo.menuImage(range: range, isFull: range == nil)
        }
    }
    /// 把底色铺到弹窗自己的外框里，这样顶上的小箭头也是同一个颜色；留一点透明，透出磨砂玻璃。
    private func tintFrame() {
        guard let frame = pop.contentViewController?.view.superview else { return }
        let tint = NSHostingView(rootView: FrameTint(store: store))
        tint.frame = frame.bounds
        tint.autoresizingMask = [.width, .height]
        frame.addSubview(tint, positioned: .below, relativeTo: pop.contentViewController?.view)
    }
    @objc func toggle() {
        if pop.isShown {
            pop.performClose(nil)
            return
        }
        let h = NSHostingController(rootView: RootView(store: store))
        h.sizingOptions = .preferredContentSize
        pop.contentViewController = h
        pop.show(relativeTo: item.button!.bounds, of: item.button!, preferredEdge: .minY)
        tintFrame()
        pop.contentViewController?.view.window?.makeKey()
        store.poke()
    }
    func popoverDidClose(_ n: Notification) { if store.unread > 0 { store.run(["seen"]) } }
}

private struct FrameTint: View {
    @ObservedObject var store: Store
    var body: some View { Palette.base.opacity(0.88).id(Palette.theme.id).ignoresSafeArea() }
}

/// 程序图标：浅底色块上放标志。build.sh 用它生成各种尺寸。
func saveIcon(to path: String) {
    let side = 1024
    let context = CGContext(
        data: nil, width: side, height: side, bitsPerComponent: 8, bytesPerRow: 0, space: CGColorSpaceCreateDeviceRGB(),
        bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue)!
    context.translateBy(x: 0, y: CGFloat(side))
    context.scaleBy(x: 1, y: -1)
    context.addPath(
        CGPath(
            roundedRect: CGRect(x: 100, y: 100, width: 824, height: 824), cornerWidth: 185, cornerHeight: 185,
            transform: nil))
    context.setFillColor(Palette.color(Theme.aquaSplash).cgColor)
    context.fillPath()
    context.translateBy(x: 292, y: 292)
    context.setFillColor(Palette.color(0x0F3236).cgColor)
    Logo.draw(in: context, size: 440)
    savePNG(context.makeImage()!, to: path)
}

/// 会动的标志，一圈，写成 APNG 放在说明文档里。
func saveAnimation(to path: String) {
    let side = 240
    let frames = 72
    let url = URL(fileURLWithPath: path) as CFURL
    let output = CGImageDestinationCreateWithURL(url, "public.png" as CFString, frames, nil)!
    let loop = [kCGImagePropertyPNGDictionary: [kCGImagePropertyAPNGLoopCount: 0]] as CFDictionary
    let delay =
        [kCGImagePropertyPNGDictionary: [kCGImagePropertyAPNGDelayTime: Logo.phase * 3 / Double(frames)]]
        as CFDictionary
    CGImageDestinationSetProperties(output, loop)
    for frame in 0..<frames {
        let context = CGContext(
            data: nil, width: side, height: side, bitsPerComponent: 8, bytesPerRow: 0,
            space: CGColorSpaceCreateDeviceRGB(),
            bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue)!
        context.translateBy(x: 10, y: CGFloat(side) - 10)
        context.scaleBy(x: 1, y: -1)
        context.setFillColor(Palette.color(0x3FA3A8).cgColor)
        Logo.draw(
            in: context, size: CGFloat(side) - 20,
            range: Logo.filled(at: Logo.phase * 3 * Double(frame) / Double(frames)))
        CGImageDestinationAddImage(output, context.makeImage()!, delay)
    }
    CGImageDestinationFinalize(output)
}

func savePNG(_ image: CGImage, to path: String) {
    try? NSBitmapImageRep(cgImage: image).representation(using: .png, properties: [:])?.write(
        to: URL(fileURLWithPath: path))
}

/// 出图自检：--snapshot 目录。读 BREG_HOME 里的样例数据，不碰真设置。
func snapshot(_ dir: String) {
    let s = Store()
    s.reload()
    s.frozen = true
    let first = s.threads.first { $0.answered && $0.out }?.id ?? ""
    let pages: [(String, Page)] = [
        ("main", .main), ("settings", .settings), ("sessions", .sessions), ("thread", .thread(first)),
    ]
    func shot(_ name: String, _ p: Page, _ dark: Bool) {
        let v = NSHostingView(rootView: RootView(store: s, page: p))
        v.appearance = NSAppearance(named: dark ? .darkAqua : .aqua)
        let w = NSWindow(
            contentRect: NSRect(x: -4000, y: -4000, width: 348, height: 600), styleMask: .borderless,
            backing: .buffered, defer: false)
        w.appearance = v.appearance
        w.contentView = v
        w.setContentSize(v.fittingSize)
        w.orderFrontRegardless()
        RunLoop.main.run(until: Date().addingTimeInterval(0.5))
        guard let r = v.bitmapImageRepForCachingDisplay(in: v.bounds) else { return }
        v.cacheDisplay(in: v.bounds, to: r)
        try? r.representation(using: .png, properties: [:])?.write(to: URL(fileURLWithPath: "\(dir)/\(name).png"))
        w.close()
    }
    s.set("lang", "zh")
    for (name, page) in pages {
        shot("\(name)_light", page, false)
        shot("\(name)_dark", page, true)
    }
    for theme in Theme.all {
        s.set("theme", theme.id)
        shot("theme_\(theme.id)_light", .main, false)
        shot("theme_\(theme.id)_dark", .main, true)
    }
    s.set("theme", "cloud")
    s.set("lang", "en")
    shot("main_en", .main, false)
    shot("settings_en", .settings, false)
    s.set("lang", "zh")
    s.set("connected", false)
    shot("main_off", .main, false)
}

/// 取命令行里某个选项后面的值。
func option(_ name: String) -> String? {
    guard let i = CommandLine.arguments.firstIndex(of: name), i + 1 < CommandLine.arguments.count else { return nil }
    return CommandLine.arguments[i + 1]
}

// 汉字一律用简体字形，否则英文系统上逗号句号会居中
UserDefaults.standard.set(["zh-Hans", "en"], forKey: "AppleLanguages")
let app = NSApplication.shared
app.setActivationPolicy(.accessory)
if let path = option("--icon") {
    saveIcon(to: path)
    exit(0)
}
if let path = option("--animation") {
    saveAnimation(to: path)
    exit(0)
}
if let directory = option("--snapshot") {
    snapshot(directory)
    exit(0)
}
let d = App()
app.delegate = d
app.run()
