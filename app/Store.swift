import SwiftUI
import AppKit

/// Read the system language from the global domain, because main.swift overrides AppleLanguages for glyph selection.
let systemLang =
    (CFPreferencesCopyValue(
        "AppleLanguages" as CFString, kCFPreferencesAnyApplication, kCFPreferencesCurrentUser, kCFPreferencesAnyHost)
    as? [String])?.first ?? "zh"
let home = ProcessInfo.processInfo.environment["BREG_HOME"] ?? NSHomeDirectory() + "/.breg"
let corePath = home + "/core/breg.py"
typealias JSON = [String: Any]

struct Conversation: Identifiable {
    let id, kind, title, ask, reply: String
    let askRecord, replyRecord: JSON
    let out, quiet, isNew, answered: Bool
    let at: Date
}
struct ModelOption: Identifiable, Hashable {
    let id, name: String
    let efforts: [String]
}
struct Session: Identifiable {
    let id, title, place: String
    let at: Date
}

/// The UI writes config.json and reads state.json. It never touches the mailbox or an agent itself: the daemon does that,
/// or breg.py for what the user clicks.
final class Store: ObservableObject {
    @Published var conf: JSON = [:]
    @Published var state: JSON = [:]
    @Published var toast: String?
    var frozen = false
    private var timer: Timer?
    private var confStamp = Date.distantPast, stateStamp = Date.distantPast
    var onChange: (() -> Void)?
    /// Folder picker hook: start directory, page to return to, and a callback for the selection.
    var pickFolders: ((String?, Page, @escaping ([String]) -> Void) -> Void)?

    func start() {
        reload()
        timer = Timer.scheduledTimer(withTimeInterval: 1, repeats: true) { [weak self] _ in self?.reload() }
    }
    private func load(_ name: String, _ stamp: inout Date) -> JSON? {
        let p = home + "/" + name
        guard let m = (try? FileManager.default.attributesOfItem(atPath: p))?[.modificationDate] as? Date, m != stamp,
            let d = FileManager.default.contents(atPath: p), let o = try? JSONSerialization.jsonObject(with: d) as? JSON
        else { return nil }
        stamp = m
        return o
    }
    func reload() {
        if frozen { return }
        if let c = load("config.json", &confStamp) {
            conf = c
            applySize()
        }
        if let s = load("state.json", &stateStamp) { state = s }
        onChange?()
    }

    // Config access. `path` is dot-separated, e.g. answer.model
    func value(_ path: String) -> Any? {
        var cur: Any? = conf
        for k in path.split(separator: ".") { cur = (cur as? JSON)?[String(k)] }
        return cur
    }
    @discardableResult
    func set(_ path: String, _ v: Any, also related: JSON = [:]) -> Bool {
        func put(_ d: JSON, _ ks: ArraySlice<String>) -> JSON {
            var d = d
            let k = ks.first!
            d[k] = ks.count == 1 ? v : put(d[k] as? JSON ?? [:], ks.dropFirst())
            return d
        }
        // One edit can change two top-level lists. Readers must see both changes together.
        let base = conf.merging(related) { _, new in new }
        let next = put(base, path.split(separator: ".").map(String.init)[...])
        // The daemon trusts the file. Never show a switch as off or install hooks for a change it won't see.
        guard frozen || writeSettings(next) else {
            confStamp = .distantPast
            reload()
            say(t("Couldn't save settings. Check config.json and try again"))
            return false
        }
        conf = next
        applySize()
        if !frozen { onChange?() }
        return true
    }
    private func writeSettings(_ next: JSON) -> Bool {
        let url = URL(fileURLWithPath: home + "/config.json")
        do {
            // Another writer may have disconnected since the last reload. Don't replace their newer settings.
            let current = try JSONSerialization.jsonObject(with: Data(contentsOf: url))
            guard current as? NSDictionary == conf as NSDictionary else { return false }
            let data = try JSONSerialization.data(
                withJSONObject: next, options: [.prettyPrinted, .sortedKeys, .withoutEscapingSlashes])
            try data.write(to: url, options: .atomic)
            return true
        } catch {
            return false
        }
    }
    private func applySize() { Metrics.size = Metrics.Size(rawValue: str("size", "medium")) ?? .medium }
    func str(_ p: String, _ d: String = "") -> String { value(p) as? String ?? d }
    func int(_ p: String, _ d: Int) -> Int { (value(p) as? NSNumber)?.intValue ?? d }
    func bool(_ p: String, _ d: Bool = false) -> Bool { (value(p) as? NSNumber)?.boolValue ?? d }
    func bind(_ p: String, _ d: Bool = false) -> Binding<Bool> {
        Binding(get: { self.bool(p, d) }, set: { self.set(p, $0) })
    }
    func bind(_ p: String, _ d: String) -> Binding<String> {
        Binding(get: { self.str(p, d) }, set: { self.set(p, $0) })
    }
    func bind(_ p: String, _ d: Int, _ r: ClosedRange<Int>) -> Binding<Int> {
        Binding(get: { self.int(p, d) }, set: { self.set(p, min(max($0, r.lowerBound), r.upperBound)) })
    }

    // Localization
    var zh: Bool {
        switch str("lang", "auto") {
        case "zh": return true
        case "en": return false
        default: return systemLang.hasPrefix("zh")
        }
    }
    /// Everything here is written in English. Translations live in app/translations, keyed by the English text. They
    /// aren't at the top level of the bundle, or macOS would put its own dialogs in Chinese for everyone.
    private static let chinese = Bundle(path: Bundle.main.bundlePath + "/Contents/Resources/translations/zh-Hans.lproj")
    func t(_ text: String.LocalizationValue) -> String {
        String(localized: text, table: zh ? nil : "none", bundle: Self.chinese ?? .main)
    }
    /// What the daemon or the other side said, in the language of the interface if it's a sentence we have a
    /// translation for. `name` is whoever the sentence is about.
    func said(_ text: String, about name: String = "") -> String {
        guard zh, let chinese = Self.chinese else { return text }
        let whole = "\\b" + NSRegularExpression.escapedPattern(for: name) + "\\b"
        let key = name.isEmpty ? text : text.replacingOccurrences(of: whole, with: "%@", options: .regularExpression)
        let found = chinese.localizedString(forKey: key, value: "", table: nil)
        return found.isEmpty ? text : found.replacingOccurrences(of: "%@", with: name)
    }

    // State
    var on: Bool { bool("connected", true) }
    var me: String { str("me_name", "Me") }
    var peer: String { str("peer_name", "Peer") }
    var mode: String { str("mode", "ask") }
    var link: String {
        if !on { return "off" }
        if let a = num(state["at"]), Date().timeIntervalSince1970 - a > 20, !frozen { return "stopped" }
        return state["link"] as? String ?? "connecting"
    }
    var unread: Int { num(state["unread"]).map(Int.init) ?? 0 }
    var working: JSON? { state["working"] as? JSON }
    func num(_ a: Any?) -> Double? { (a as? NSNumber)?.doubleValue }
    func used(_ k: String) -> Int { Int(num((state["used"] as? JSON)?[k]) ?? 0) }
    func actual(_ k: String) -> String? { (state["actual"] as? JSON)?[k] as? String }
    var update: JSON { state["update"] as? JSON ?? [:] }
    var news: [String] { update["news"] as? [String] ?? [] }
    var updateStatus: String {
        if !news.isEmpty { return news.prefix(3).joined(separator: "\n") }
        if (update["apart"] as? NSNumber)?.boolValue ?? false {
            return t("The source repository doesn't continue the version that runs here, so it isn't offered as an update. To switch to it anyway, run python3 ~/.breg/core/breg.py update switch")
        }
        if let failed = update["failed"] as? String {
            return t("\(failed) didn't start, so the previous version was restored")
        }
        guard let at = num(update["at"]) else { return t("Not checked yet") }
        let when = ago(Date(timeIntervalSince1970: at))
        return t("Up to date, checked \(when)")
    }
    var hooksOn: Bool { (state["hooks"] as? NSNumber)?.boolValue ?? false }
    var threads: [Conversation] {
        (state["threads"] as? [JSON] ?? []).map { d in
            let quiet = (d["quiet"] as? NSNumber)?.boolValue ?? false
            let record = d["reply_record"] as? JSON ?? [:]
            var r = d["reply"] as? String
            if let text = r, quiet || record["model"] == nil {  // BREG's own words, not an agent's
                r = said(text, about: record["from"] as? String ?? "")
            }
            return Conversation(
                id: d["id"] as? String ?? "", kind: d["kind"] as? String ?? "", title: d["title"] as? String ?? "",
                ask: d["ask"] as? String ?? "", reply: r ?? "",
                askRecord: d["ask_record"] as? JSON ?? [:], replyRecord: record,
                out: d["dir"] as? String == "out", quiet: quiet,
                isNew: (d["new"] as? NSNumber)?.boolValue ?? false, answered: r != nil,
                at: Date(timeIntervalSince1970: num(d["at"]) ?? 0))
        }
    }
    var models: [ModelOption] {
        (state["models"] as? [JSON] ?? []).map {
            ModelOption(
                id: $0["id"] as? String ?? "", name: $0["name"] as? String ?? "",
                efforts: $0["efforts"] as? [String] ?? [])
        }
    }
    var sessions: [Session] {
        (state["sessions"] as? [JSON] ?? []).map {
            Session(
                id: $0["id"] as? String ?? "", title: $0["title"] as? String ?? "",
                place: $0["place"] as? String ?? "",
                at: Date(timeIntervalSince1970: num($0["at"]) ?? 0))
        }
    }

    enum PeerStatus { case online, notAnswering, offline, neverSeen }

    /// Peer presence. Heartbeat every 10 minutes; treated as offline after 20 minutes of silence.
    var peerStatus: PeerStatus {
        guard let presence = state["presence"] as? JSON, let at = num(presence["at"]) else { return .neverSeen }
        let isFresh = Date().timeIntervalSince1970 - at < 1200
        guard isFresh, (presence["on"] as? NSNumber)?.boolValue ?? false else { return .offline }
        return (presence["accept"] as? NSNumber)?.boolValue ?? true ? .online : .notAnswering
    }
    var peerStatusText: String {
        switch peerStatus {
        case .online: return t("\(peer) is online")
        case .notAnswering: return t("\(peer) is online, not answering")
        case .offline: return t("\(peer) is offline; messages will wait")
        case .neverSeen: return t("\(peer) hasn't joined yet")
        }
    }

    func run(_ args: [String], done: ((Bool, String) -> Void)? = nil) {
        if frozen { return }
        DispatchQueue.global().async {
            let p = Process()
            p.executableURL = URL(fileURLWithPath: "/usr/bin/python3")
            p.arguments = [corePath] + args
            let o = Pipe()
            p.standardOutput = o
            p.standardError = o
            var ok = false
            var s = ""
            if (try? p.run()) != nil {
                s = String(data: o.fileHandleForReading.readDataToEndOfFile(), encoding: .utf8) ?? ""
                p.waitUntilExit()
                ok = p.terminationStatus == 0
            }
            DispatchQueue.main.async {
                done?(ok, s.trimmingCharacters(in: .whitespacesAndNewlines).components(separatedBy: "\n").last ?? "")
            }
        }
    }
    /// Full timestamp down to the second, converted from the record's UTC offset to local time.
    func fullTime(_ stamp: Any?) -> String? {
        guard let text = stamp as? String, let date = ISO8601DateFormatter().date(from: text) else { return nil }
        let format = DateFormatter()
        format.locale = Locale(identifier: zh ? "zh_CN" : "en_US")
        format.setLocalizedDateFormatFromTemplate("MMMdHHmmss")
        return format.string(from: date)
    }
    func poke() { FileManager.default.createFile(atPath: home + "/run/poke", contents: nil) }
    func say(_ s: String) {
        let s = said(s)
        toast = s
        DispatchQueue.main.asyncAfter(deadline: .now() + 6) { if self.toast == s { self.toast = nil } }
    }
    func setMode(_ m: String) {
        guard set("mode", m) else { return }
        if m != "ask" && !hooksOn {
            run(["hooks", "install"]) { ok, s in
                self.say(
                    ok
                        ? (self.str("harness") == "codex"
                            ? self.t("Hooks installed. Trust them in Codex under Settings → Hooks, or type /hooks in the CLI")
                            : self.t("Hooks installed; applies from your next message")) : s)
            }
        }
    }
    func ago(_ d: Date) -> String {
        let s = Int(Date().timeIntervalSince(d))
        if s < 60 { return t("now") }
        if s < 3600 { return t("\(s / 60)m ago") }
        if s < 86400 { return t("\(s / 3600)h ago") }
        return t("\(s / 86400)d ago")
    }
}
