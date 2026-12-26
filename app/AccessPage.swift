import SwiftUI

/// Access scope. The peer can ask about anything switched on; our agent can't read the rest. Takes effect
/// immediately, no save step.
struct AccessPage: View {
    @ObservedObject var store: Store
    @Binding var page: Page
    let fromSettings: Bool
    @State private var isAddingRepository = false
    @State private var address = ""
    @FocusState private var isTyping: Bool

    var body: some View {
        Text(
            store.t("\(store.peer)'s side can ask about what's on here. My agent can't read anything else. Changes apply at once.")
        ).font(.system(size: pt(12))).foregroundStyle(Palette.onBase).fixedSize(horizontal: false, vertical: true)
            .padding(.horizontal, ui(4))
            .onAppear { store.refreshPlaces() }
        if let problem = store.state["problem"] as? String, !problem.isEmpty {
            Text(store.t("Last reply failed: ") + store.said(problem)).font(.system(size: pt(11)))
                .foregroundStyle(Palette.signalText).fixedSize(horizontal: false, vertical: true).padding(
                    .horizontal, ui(4))
        }
        section(store.t("Chosen")) {
            if store.topPlaces.isEmpty {
                Text(store.t("Nothing yet. Pick one below or add a folder.")).font(
                    .system(size: pt(12))
                ).foregroundStyle(.secondary)
            }
            rows(store.topPlaces) { place in
                PlaceRow(store: store, place: place, isOn: store.bindPlace(place.path, "on")) {
                    page = .place(place.path, fromSettings: fromSettings)
                }
            }
        }
        if !store.recentPlaces.isEmpty {
            section(store.t("Recently used")) {
                rows(store.recentPlaces) { place in
                    PlaceRow(
                        store: store, place: place,
                        isOn: Binding(get: { false }, set: { if $0 { store.addPlace(place.path) } }), open: nil)
                }
            }
        }
        HStack(spacing: ui(8)) {
            Button(store.t("Add folder…")) {
                store.pickFolders?(nil, .access(fromSettings: fromSettings)) { $0.forEach { store.addPlace($0) } }
            }
            Button(store.t("Add cloud repo…")) {
                isAddingRepository.toggle()
                isTyping = isAddingRepository
            }
        }.controlSize(.small).padding(.leading, ui(4))
        if isAddingRepository { repositoryField }
    }
    private var repositoryField: some View {
        Card {
            VStack(alignment: .leading, spacing: ui(6)) {
                HStack(spacing: ui(6)) {
                    TextField("github.com/ann/web", text: $address).textFieldStyle(.plain).font(.system(size: pt(13)))
                        .focused($isTyping).onSubmit(addRepository)
                        .padding(.horizontal, ui(8)).frame(height: ui(26))
                        .background(RoundedRectangle(cornerRadius: ui(6), style: .continuous).fill(Palette.well))
                    Button(store.t("Add"), action: addRepository).controlSize(.small).disabled(address.isEmpty)
                }
                Text(
                    store.t("Keeps a read-only copy on this computer and refreshes it now and then, using the Git sign-in you already have.")
                ).font(.system(size: pt(11))).foregroundStyle(.secondary).fixedSize(horizontal: false, vertical: true)
            }
        }
    }
    private func addRepository() {
        guard store.addRepository(address) else {
            return store.say(store.t("That doesn't look like a repository address"))
        }
        address = ""
        isAddingRepository = false
    }
    private func section<C: View>(_ title: String, @ViewBuilder _ content: () -> C) -> some View {
        VStack(alignment: .leading, spacing: ui(6)) {
            SectionTitle(text: title)
            Card { VStack(alignment: .leading, spacing: 0) { content() } }
        }
    }
    private func rows<Row: View>(_ places: [Place], @ViewBuilder _ row: @escaping (Place) -> Row) -> some View {
        ForEach(Array(places.enumerated()), id: \.element.path) { index, place in
            if index > 0 { Separator() }
            row(place)
        }
    }
}

/// One place: icon, name, location, switch. Click the name to drill down.
struct PlaceRow: View {
    @ObservedObject var store: Store
    let place: Place
    @Binding var isOn: Bool
    let open: (() -> Void)?
    var body: some View {
        HStack(spacing: ui(10)) {
            if let open {
                Button(action: open) { label }.buttonStyle(.plain)
            } else {
                label
            }
            SwitchControl(l: place.name, on: $isOn)
        }.frame(minHeight: ui(34))
    }
    private var label: some View {
        HStack(spacing: ui(10)) {
            Image(systemName: place.icon).font(.system(size: pt(13))).frame(width: ui(18)).accessibilityHidden(true)
            VStack(alignment: .leading, spacing: ui(1)) {
                HStack(spacing: ui(4)) {
                    Text(place.name).font(.system(size: pt(13))).lineLimit(1).truncationMode(.middle)
                    if open != nil {
                        Image(systemName: "chevron.right").font(.system(size: pt(9), weight: .semibold))
                            .foregroundStyle(.tertiary)
                    }
                }
                if let warning = place.warning {
                    Text(warning).foregroundStyle(Palette.signalText).fixedSize(horizontal: false, vertical: true)
                } else {
                    HStack(spacing: ui(6)) {
                        Text(place.note).lineLimit(1).truncationMode(.middle)
                        if !place.tags.isEmpty { Text(place.tags).lineLimit(1).fixedSize() }
                    }.foregroundStyle(.secondary)
                }
            }.font(.system(size: pt(11)))
            Spacer(minLength: 0)
        }.contentShape(Rectangle()).help(place.path)
    }
}

/// The layers inside a place: sharing, past conversations, worktrees, closed subfolders, single conversations.
struct PlacePage: View {
    @ObservedObject var store: Store
    @Binding var page: Page
    let path: String
    let fromSettings: Bool
    @State private var isShowingAllKeyFiles = false

    var body: some View {
        if let place = store.topPlaces.first(where: { $0.path == path }) {
            VStack(alignment: .leading, spacing: ui(6)) {
                Text(place.isCloud ? place.url : place.shortPath).font(.system(size: pt(11))).foregroundStyle(
                    Palette.onBase
                ).textSelection(.enabled).fixedSize(horizontal: false, vertical: true).padding(.leading, ui(4))
                stack {
                    SettingRow(
                        title: store.t("\(store.peer)'s side can ask about it"),
                        note: store.t("My agent can read it when replying")
                    ) { SwitchControl(l: store.t("Can be asked about"), on: store.bindPlace(path, "on")) }
                    if !place.isCloud {
                        Separator()
                        SettingRow(
                            title: store.t("Include past conversations and memory"),
                            note: store.t("Conversations started in this folder")
                        ) {
                            SwitchControl(
                                l: store.t("Past conversations"), on: store.bindPlace(path, "history"))
                        }.disabled(!place.isOn)
                        Separator()
                        SettingRow(title: store.t("Share conversations here"), note: listenNote) {
                            SwitchControl(l: store.t("Share conversations"), on: store.bindPlace(path, "listen"))
                        }.disabled(!place.isOn)
                    }
                }
            }
            Group {
                if !place.worktrees.isEmpty { worktrees(place) }
                closedFolders
                keyFiles
                if !place.isCloud { conversations }
            }.disabled(!place.isOn).opacity(place.isOn ? 1 : 0.42)
            Button(store.t("Remove from list")) {
                store.removePlace(path)
                page = .access(fromSettings: fromSettings)
            }.controlSize(.small).padding(.leading, ui(4))
        }
    }
    private func stack<C: View>(@ViewBuilder _ content: () -> C) -> some View {
        Card { VStack(alignment: .leading, spacing: 0) { content() } }
    }
    private var listenNote: String {
        store.mode == "ask"
            ? store.t("Not used now: set to “Only when I ask”")
            : store.t("New conversations here are included")
    }
    private func worktrees(_ place: Place) -> some View {
        VStack(alignment: .leading, spacing: ui(6)) {
            SectionTitle(text: "Worktree")
            stack {
                ForEach(Array(place.worktrees.enumerated()), id: \.element.path) { index, tree in
                    if index > 0 { Separator() }
                    SettingRow(title: tree.branch.isEmpty ? tree.name : tree.branch, note: tree.shortPath) {
                        SwitchControl(
                            l: tree.name,
                            on: Binding(get: { !store.isClosed(tree.path) }, set: { store.setClosed(tree.path, !$0) }))
                    }
                }
            }
        }
    }
    @ViewBuilder private var conversations: some View {
        let sessions = store.sessions.filter { $0.place == path }
        if !sessions.isEmpty {
            VStack(alignment: .leading, spacing: ui(6)) {
                SectionTitle(
                    text: store.t("Recent conversations; off means neither shared nor searchable"))
                stack {
                    ForEach(Array(sessions.prefix(12).enumerated()), id: \.element.id) { index, session in
                        if index > 0 { Separator() }
                        SettingRow(
                            title: session.title.isEmpty ? store.t("Untitled") : session.title,
                            note: store.ago(session.at)
                        ) { SwitchControl(l: session.title, on: store.bindConversation(session)) }
                    }
                }
            }
        }
    }
    private var closedFolders: some View {
        let closed = store.closedFolders(in: path)
        return VStack(alignment: .leading, spacing: ui(6)) {
            SectionTitle(text: store.t("Folders and files inside to keep private"))
            Card {
                VStack(alignment: .leading, spacing: ui(4)) {
                    ForEach(closed, id: \.self) { folder in
                        SettingRow(title: String(folder.dropFirst(path.count + 1))) {
                            Button(store.t("Reopen")) { store.setClosed(folder, false) }.controlSize(.small)
                        }
                    }
                    Button(store.t("Choose…")) {
                        store.pickFolders?(path, .place(path, fromSettings: fromSettings)) { folders in
                            for folder in folders {
                                if folder.hasPrefix(path + "/") {
                                    store.setClosed(folder, true)
                                } else {
                                    store.say(store.t("Choose something inside this folder"))
                                }
                            }
                        }
                    }.controlSize(.small)
                }.frame(maxWidth: .infinity, alignment: .leading)
            }
        }
    }
    private var keyFiles: some View {
        let files = store.keyFiles(in: path)
        let few = 5
        let shown = (files ?? []).enumerated().filter { index, file in
            isShowingAllKeyFiles || index < few || store.bindKeyFile(file).wrappedValue
        }.map(\.element)
        let hidden = (files?.count ?? 0) - shown.count
        return VStack(alignment: .leading, spacing: ui(6)) {
            SectionTitle(text: store.t("Files that look like keys, blocked by default"))
            Card {
                VStack(alignment: .leading, spacing: 0) {
                    ForEach(shown, id: \.self) { file in
                        KeyFileRow(
                            name: (file as NSString).lastPathComponent, folder: folder(of: file),
                            isUnlocked: store.bindKeyFile(file)
                        ).help(file)
                        Separator()
                    }
                    if hidden > 0 {
                        Button(store.t("\(hidden) more…")) { isShowingAllKeyFiles = true }
                            .controlSize(.small).padding(.bottom, ui(8))
                    }
                    Text(keyFilesNote(files)).font(.system(size: pt(11))).foregroundStyle(.secondary).fixedSize(
                        horizontal: false, vertical: true)
                }.frame(maxWidth: .infinity, alignment: .leading)
            }
        }
    }
    private func keyFilesNote(_ files: [String]?) -> String {
        guard let files else {
            if store.cannotListKeyFiles(in: path) {
                return store.t("Blocked all the same, just not listed: macOS keeps BREG's background service (python3) out of this folder. Allow it in System Settings → Privacy & Security to switch files on one by one.")
            }
            return store.t("Looking; a big folder takes half a minute. They're blocked meanwhile.")
        }
        if files.isEmpty {
            return store.t("None right now. Any .env, private key or credentials file that shows up later is blocked too.")
        }
        return store.t("Switch one on to let my agent read it. Keys and passwords in it are still removed before anything is sent.")
    }
    private func folder(of file: String) -> String {
        let folder = (file as NSString).deletingLastPathComponent
        if folder == path { return store.t("Top level") }
        return folder.hasPrefix(path + "/")
            ? String(folder.dropFirst(path.count + 1)) : (folder as NSString).abbreviatingWithTildeInPath
    }
}

private struct KeyFileRow: View {
    let name, folder: String
    @Binding var isUnlocked: Bool
    var body: some View {
        HStack(spacing: ui(10)) {
            VStack(alignment: .leading, spacing: ui(1)) {
                Text(name).font(.system(size: pt(13)))
                Text(folder).font(.system(size: pt(11))).foregroundStyle(.secondary)
            }.lineLimit(1).truncationMode(.middle)
            Spacer(minLength: ui(8))
            SwitchControl(l: name, on: $isUnlocked)
        }.frame(minHeight: ui(30))
    }
}
