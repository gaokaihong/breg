import SwiftUI

/// A place that can be opened up to the peer. config.json only holds the switches; live info (name, worktrees)
/// comes from the daemon.
struct Place {
    struct Worktree {
        let path, branch: String
        var name: String { (path as NSString).lastPathComponent }
        var shortPath: String { (path as NSString).abbreviatingWithTildeInPath }
    }
    let path, url, note, tags: String
    let isOn, isRepository: Bool
    let worktrees: [Worktree]
    let warning: String?

    var isCloud: Bool { !url.isEmpty }
    var name: String { (path as NSString).lastPathComponent }
    var shortPath: String { (path as NSString).abbreviatingWithTildeInPath }
    var icon: String { isCloud ? "cloud" : isRepository ? "arrow.triangle.branch" : "folder" }
}

/// Reads and edits the access scope. The rules live in access.py: most specific path wins, so closing a
/// subfolder is just another entry with `on: false`.
extension Store {
    private var items: [JSON] { value("access") as? [JSON] ?? [] }
    @discardableResult
    private func save(_ items: [JSON]) -> Bool { set("access", items) }
    private func path(_ item: JSON) -> String { item["path"] as? String ?? "" }
    private func flag(_ item: JSON, _ key: String) -> Bool { (item[key] as? NSNumber)?.boolValue ?? false }

    /// Top level of the list: places picked directly. Closed entries nested inside another place show up one page
    /// deeper.
    var topPlaces: [Place] {
        let described = state["access"] as? JSON ?? [:]
        return items.filter { !isInnerClosed($0) }.map { item in
            let path = path(item)
            let info = described[path] as? JSON ?? [:]
            let trees = (info["worktrees"] as? [JSON] ?? []).map {
                Place.Worktree(path: $0["path"] as? String ?? "", branch: $0["branch"] as? String ?? "")
            }
            let url = item["url"] as? String ?? ""
            return Place(
                path: path, url: url, note: url.isEmpty ? (path as NSString).abbreviatingWithTildeInPath : url,
                tags: tags(item, trees.count), isOn: flag(item, "on"),
                isRepository: flag(info, "repo"), worktrees: trees, warning: warning(item, info))
        }
    }
    private func tags(_ item: JSON, _ worktrees: Int) -> String {
        var tags: [String] = []
        if worktrees > 0 {
            tags.append(worktrees == 1 ? t("1 worktree") : t("\(worktrees) worktrees"))
        }
        if flag(item, "on") && flag(item, "listen") && mode != "ask" { tags.append(t("shared")) }
        return tags.joined(separator: t(", "))
    }
    private func warning(_ item: JSON, _ info: JSON) -> String? {
        guard flag(item, "on"), !info.isEmpty else { return nil }
        if let problem = info["problem"] as? String, !problem.isEmpty {
            return t("Couldn't fetch: ") + said(problem)
        }
        if !flag(info, "exists") {
            return item["url"] == nil ? t("This folder is gone") : t("Fetching…")
        }
        return flag(info, "broad") ? t("Very broad: includes all your files") : nil
    }
    private func isInnerClosed(_ item: JSON) -> Bool {
        if flag(item, "on") { return false }
        let mine = path(item)
        let trees = (state["access"] as? JSON ?? [:]).values.flatMap { ($0 as? JSON)?["worktrees"] as? [JSON] ?? [] }
        return items.contains { mine.hasPrefix(path($0) + "/") } || trees.contains { $0["path"] as? String == mine }
    }

    var recentPlaces: [Place] {
        let chosen = Set(items.map(path))
        return (state["places"] as? [JSON] ?? []).compactMap { row in
            guard let path = row["path"] as? String, !chosen.contains(path) else { return nil }
            let at = Date(timeIntervalSince1970: num(row["at"]) ?? 0)
            let short = (path as NSString).abbreviatingWithTildeInPath
            return Place(
                path: path, url: "", note: short, tags: ago(at), isOn: false,
                isRepository: flag(row, "repo"), worktrees: [], warning: nil)
        }
    }

    func bindPlace(_ target: String, _ key: String) -> Binding<Bool> {
        Binding(
            get: { self.items.first { self.path($0) == target }.map { self.flag($0, key) } ?? false },
            set: { isOn in
                self.save(
                    self.items.map { item in
                        self.path(item) == target ? item.merging([key: isOn]) { _, new in new } : item
                    })
            })
    }
    func addPlace(_ path: String) {
        let tooBroad = ["/", "/Users", "/Volumes", "/System", "/Library", "/Applications", NSHomeDirectory()]
        if tooBroad.contains(path) { return say(t("Too broad. Choose a specific folder")) }
        // Picking a folder again must not opt its conversations or history back in.
        if items.contains(where: { self.path($0) == path }) {
            bindPlace(path, "on").wrappedValue = true
        } else {
            save(items + [["path": path, "on": true, "listen": true, "history": true]])
        }
    }
    /// An overlapping place or its worktree may still need a closed subfolder. Forget only exclusions
    /// that lose their last covering place, along with this place's key exceptions.
    func removePlace(_ path: String) {
        let files = Set(keyFiles(in: path) ?? [])
        let removed = roots(of: path)
        let unlocked = (value("unlocked") as? [String] ?? []).filter { file in
            !files.contains(file) && !removed.contains { file.hasPrefix($0 + "/") }
        }
        let roots = topPlaces.filter { $0.path != path }.flatMap { [$0.path] + $0.worktrees.map(\.path) }
        let remaining = items.filter { item in
            let target = self.path(item)
            if target == path { return false }
            if flag(item, "on") || !target.hasPrefix(path + "/") { return true }
            return roots.contains { target == $0 || target.hasPrefix($0 + "/") }
        }
        set("access", remaining, also: ["unlocked": unlocked])
    }
    func addRepository(_ text: String) -> Bool {
        func invalid() -> Bool {
            say(t("That doesn't look like a repository address"))
            return false
        }
        var url = text.trimmingCharacters(in: .whitespacesAndNewlines)
        let isFull = url.contains("://") || url.range(of: #"^[\w.-]+@?[\w.-]*:"#, options: .regularExpression) != nil
        if !isFull { url = "https://" + url }
        let parts = url.split(whereSeparator: { "/:".contains($0) }).map(String.init)
        guard parts.count >= 3, !url.contains(" "), !url.hasPrefix("-"), let last = parts.last else { return invalid() }
        let name = last.hasSuffix(".git") ? String(last.dropLast(4)) : last
        guard !name.isEmpty, !name.hasPrefix(".") else { return invalid() }
        // Different hosts can share the same owner and name. Removed repositories also leave their copies here.
        let stem = home + "/repos/" + parts[parts.count - 2] + "_" + name
        var copy = stem
        if let existing = items.first(where: { $0["url"] as? String == url }) {
            copy = path(existing)
        } else {
            let taken = Set(items.map { path($0).lowercased() })
            var number = 1
            while taken.contains(copy.lowercased()) || FileManager.default.fileExists(atPath: copy) {
                number += 1
                copy = stem + "_\(number)"
            }
        }
        let rest = items.filter { path($0) != copy }
        return save(rest + [["path": copy, "url": url, "on": true, "listen": false, "history": false]])
    }

    // Closed entries nested inside an open place
    func isClosed(_ target: String) -> Bool { items.contains { path($0) == target && !flag($0, "on") } }
    func setClosed(_ target: String, _ isClosed: Bool) {
        let rest = items.filter { path($0) != target }
        save(isClosed ? rest + [["path": target, "on": false]] : rest)
    }
    func closedFolders(in outer: String) -> [String] {
        items.filter { !flag($0, "on") }.map(path).filter { $0.hasPrefix(outer + "/") }.sorted()
    }

    private func roots(of place: String) -> [String] {
        let info = (state["access"] as? JSON)?[place] as? JSON
        let trees = info?["worktrees"] as? [JSON] ?? []
        return [place] + trees.compactMap { $0["path"] as? String }
    }

    /// The scan can be pending or truncated. Exceptions are live even then, including on linked worktrees.
    func keyFiles(in outer: String) -> [String]? {
        let found = ((state["access"] as? JSON)?[outer] as? JSON)?["keys"] as? [String]
        let here = roots(of: outer)
        let unlocked = (value("unlocked") as? [String] ?? []).filter { file in
            here.contains { file.hasPrefix($0 + "/") }
        }
        if found == nil && unlocked.isEmpty { return nil }
        // As in access.py, a more specific opening can override a closed ancestor. A tie stays closed.
        let open = items.filter { flag($0, "on") }.flatMap { roots(of: path($0)) }
        let closed = items.filter { !flag($0, "on") }.map(path)
        return Set((found ?? []) + unlocked).filter { file in
            let wall = closed.filter { file == $0 || file.hasPrefix($0 + "/") }.map(\.count).max() ?? -1
            return open.contains { $0.count > wall && file.hasPrefix($0 + "/") }
        }.sorted()
    }
    /// macOS keeps the daemon out of this place, so it can't tell which key files are there.
    func cannotListKeyFiles(in outer: String) -> Bool {
        flag((state["access"] as? JSON)?[outer] as? JSON ?? [:], "unlisted")
    }
    func bindKeyFile(_ file: String) -> Binding<Bool> {
        let unlocked = { self.value("unlocked") as? [String] ?? [] }
        return Binding(
            get: { unlocked().contains(file) },
            set: { isOn in self.set("unlocked", unlocked().filter { $0 != file } + (isOn ? [file] : [])) })
    }

    /// Per-conversation override. No override means it follows its folder.
    func bindConversation(_ session: Session) -> Binding<Bool> {
        let ids = { (key: String) in self.value(key) as? [String] ?? [] }
        let followsFolder = bindPlace(session.place, "listen").wrappedValue
        return Binding(
            get: { !ids("muted").contains(session.id) && (followsFolder || ids("sessions").contains(session.id)) },
            set: { isOn in
                let muted = ids("muted").filter { $0 != session.id } + (isOn ? [] : [session.id])
                let shared = ids("sessions").filter { $0 != session.id } + (isOn && !followsFolder ? [session.id] : [])
                self.set("muted", muted, also: ["sessions": shared])
            })
    }

    /// One-line summary for the main and settings pages. The second value is true when it needs the user's attention.
    var accessSummary: (String, Bool) {
        let open = topPlaces.filter(\.isOn).count
        if open == 0 { return (t("None yet. Choose"), true) }
        let hears =
            items.contains { flag($0, "on") && flag($0, "listen") } || !(value("sessions") as? [String] ?? []).isEmpty
        if mode != "ask" && !hears { return (t("\(open) open, none shared"), true) }
        return (t("\(open) open"), false)
    }
    func refreshPlaces() { FileManager.default.createFile(atPath: home + "/run/poke_places", contents: nil) }
}
