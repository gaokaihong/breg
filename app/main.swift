import SwiftUI
import AppKit

final class App: NSObject, NSApplicationDelegate, NSPopoverDelegate {
    let store = Store()
    var item: NSStatusItem!
    let pop = NSPopover()
    var shown = ""
    private var menuBarIcon: MenuBarIcon!
    func applicationDidFinishLaunching(_ n: Notification) {
        item = NSStatusBar.system.statusItem(withLength: NSStatusItem.variableLength)
        item.button?.action = #selector(toggle)
        item.button?.target = self
        item.button?.sendAction(on: [.leftMouseUp, .rightMouseUp])
        menuBarIcon = MenuBarIcon(button: item.button!)
        pop.behavior = .transient
        pop.delegate = self
        store.onChange = { [weak self] in self?.icon() }
        store.pickFolders = { [weak self] start, page, done in self?.pickFolders(from: start, then: page, done) }
        store.start()
        if CommandLine.arguments.contains("--open") {
            DispatchQueue.main.asyncAfter(deadline: .now() + 0.6) { self.toggle() }
        }
    }
    func icon() {
        let s = store
        let bad = ["error", "stopped"].contains(s.link)
        let key = "\(s.on)\(bad)\(s.unread)\(s.working != nil)\(s.link)\(s.zh)"
        let st = s.on ? (bad ? s.t("Can't reach mailbox") : s.peerStatusText) : s.t("Disconnected")
        item.button?.toolTip = "BREG: " + st + (s.unread > 0 ? s.t(", \(s.unread) new") : "")
        if key == shown { return }
        shown = key
        item.button?.alphaValue = s.on && !bad ? 1 : 0.45
        menuBarIcon.setFlowing(s.on && !bad)
        item.button?.title = bad ? " !" : s.unread > 0 ? " \(s.unread)" : ""
    }
    /// Tint the popover's own frame so the arrow matches the content. Slightly translucent to keep the frosted look.
    private func tintFrame() {
        guard let frame = pop.contentViewController?.view.superview else { return }
        let tint = NSHostingView(rootView: FrameTint())
        tint.frame = frame.bounds
        tint.autoresizingMask = [.width, .height]
        frame.addSubview(tint, positioned: .below, relativeTo: pop.contentViewController?.view)
    }
    @objc func toggle() {
        if pop.isShown {
            pop.performClose(nil)
            return
        }
        open(.main)
    }
    private func open(_ page: Page) {
        let h = NSHostingController(rootView: RootView(store: store, page: page))
        h.sizingOptions = .preferredContentSize
        pop.contentViewController = h
        pop.show(relativeTo: item.button!.bounds, of: item.button!, preferredEdge: .minY)
        tintFrame()
        pop.contentViewController?.view.window?.makeKey()
        store.poke()
    }
    /// The open panel dismisses the popover, so reopen it on the same page afterwards.
    private func pickFolders(from start: String?, then page: Page, _ done: @escaping ([String]) -> Void) {
        pop.performClose(nil)
        let panel = NSOpenPanel()
        panel.canChooseDirectories = true
        panel.canChooseFiles = start != nil  // a single file can be closed inside a place, but not opened as one
        panel.allowsMultipleSelection = true
        panel.prompt = store.t("Choose")
        if let start { panel.directoryURL = URL(fileURLWithPath: start) }
        NSApp.activate(ignoringOtherApps: true)
        if panel.runModal() == .OK { done(panel.urls.map { $0.resolvingSymlinksInPath().path }) }
        open(page)
    }
    func popoverDidClose(_ n: Notification) { if store.unread > 0 { store.run(["seen"]) } }
}

private struct FrameTint: View {
    var body: some View { Palette.base.opacity(0.88).ignoresSafeArea() }
}

/// App icon: the mark on a tinted tile. build.sh renders every size from this.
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
    context.setFillColor(Palette.color(Palette.aquaSplash).cgColor)
    context.fillPath()
    context.translateBy(x: 292, y: 292)
    context.setFillColor(Palette.color(0x0F3236).cgColor)
    Logo.draw(in: context, size: 440)
    savePNG(context.makeImage()!, to: path)
}

/// One loop of the animated mark, as an APNG for the README.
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

/// Offscreen rendering for visual checks: --snapshot DIR. Reads sample data from BREG_HOME, never the real config.
func snapshot(_ dir: String) {
    guard let sample = ProcessInfo.processInfo.environment["BREG_HOME"], !sample.isEmpty else {
        fputs("Set BREG_HOME to a sample directory before taking snapshots.\n", stderr)
        exit(1)
    }
    let s = Store()
    s.reload()
    s.frozen = true
    let first = s.threads.first { $0.answered && $0.out }?.id ?? ""
    let pages: [(String, Page)] = [
        ("main", .main), ("settings", .settings), ("thread", .thread(first)),
        ("access", .access(fromSettings: true)), ("place", .place(s.topPlaces.first?.path ?? "", fromSettings: true)),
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
    s.set("lang", "en")
    for (name, page) in pages {
        shot("\(name)_light", page, false)
        shot("\(name)_dark", page, true)
    }
    for size in Metrics.Size.allCases {
        s.set("size", size.rawValue)
        shot("size_\(size.rawValue)", .main, false)
    }
    s.set("size", "medium")
    s.set("lang", "zh")
    for (name, page) in pages { shot("\(name)_zh", page, false) }
    s.set("lang", "en")
    s.set("connected", false)
    shot("main_off", .main, false)
}

/// Value following a command-line flag.
func option(_ name: String) -> String? {
    guard let i = CommandLine.arguments.firstIndex(of: name), i + 1 < CommandLine.arguments.count else { return nil }
    return CommandLine.arguments[i + 1]
}

// People write in Chinese whatever language the interface is in, and on an English system their commas and periods
// would render centered. This picks the right glyphs; it doesn't change the language of anything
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
