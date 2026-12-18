import SwiftUI
import AppKit

final class App: NSObject, NSApplicationDelegate, NSPopoverDelegate {
    let store = Store()
    var item: NSStatusItem!
    let pop = NSPopover()
    var shown = ""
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
        let key = "\(s.on)\(bad)\(s.unread)\(s.working != nil)\(s.zh)"
        let st = s.on ? (bad ? s.t("连不上信箱", "Can't reach mailbox") : s.peerState.0) : s.t("已断开", "Disconnected")
        item.button?.toolTip = "BREG：" + st + (s.unread > 0 ? s.t("，\(s.unread) 条新回复", ", \(s.unread) new") : "")
        if key == shown { return }
        shown = key
        let name =
            !s.on
            ? "bubble.left.and.bubble.right"
            : bad
                ? "exclamationmark.bubble"
                : s.working != nil ? "ellipsis.bubble.fill" : "bubble.left.and.bubble.right.fill"
        let im = NSImage(systemSymbolName: name, accessibilityDescription: "BREG")
        im?.isTemplate = true
        item.button?.image = im
        item.button?.alphaValue = s.on ? 1 : 0.5
        item.button?.title = s.unread > 0 ? " \(s.unread)" : ""
        item.button?.imagePosition = .imageLeading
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
        pop.contentViewController?.view.window?.makeKey()
        store.poke()
    }
    func popoverDidClose(_ n: Notification) { if store.unread > 0 { store.run(["seen"]) } }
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
    for (n, p) in pages {
        s.set("lang", "zh")
        shot("\(n)_light", p, false)
        shot("\(n)_dark", p, true)
    }
    s.set("lang", "en")
    shot("main_en", .main, false)
    shot("settings_en", .settings, true)
    s.set("lang", "zh")
    s.set("connected", false)
    shot("main_off", .main, false)
}

// 汉字一律用简体字形，否则英文系统上逗号句号会居中
UserDefaults.standard.set(["zh-Hans", "en"], forKey: "AppleLanguages")
let app = NSApplication.shared
app.setActivationPolicy(.accessory)
if let i = CommandLine.arguments.firstIndex(of: "--snapshot") {
    snapshot(CommandLine.arguments[i + 1])
    exit(0)
}
let d = App()
app.delegate = d
app.run()
