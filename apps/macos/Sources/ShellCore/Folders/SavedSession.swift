import Darwin
import Foundation

/// The folder windows open when the app last saved, front window first, and the folders
/// open in the background, which the next launch recreates.
///
/// Each window shows one folder's page. The file's names for a window's pages, `tabs` and
/// `selected`, are an earlier build's, which could put several folders in one window's
/// tabs (`SavedWindow`).
public nonisolated struct SavedSession: Codable, Equatable, Sendable {
    public var windows: [SavedWindow]
    /// The folders no window showed, the one shown most recently first
    /// (`OpenFolders.byRecency`), each with its one page. A launch reopens them without a
    /// window or a server, in this order; each starts when a window first shows it.
    public var background: [SavedPage]

    public init(windows: [SavedWindow], background: [SavedPage] = []) {
        self.windows = windows
        self.background = background
    }

    private enum CodingKeys: String, CodingKey {
        case windows, background
    }

    /// A file saved before folders could be open in the background has no `background`,
    /// and the release that wrote it is on users' Macs: it reads as none.
    public init(from decoder: any Decoder) throws {
        let container = try decoder.container(keyedBy: CodingKeys.self)
        windows = try container.decode([SavedWindow].self, forKey: .windows)
        background = try container.decodeIfPresent([SavedPage].self, forKey: .background) ?? []
    }

    /// Admits one saved root: a canonical GitHub repository URL
    /// (`PresentPlan.repositoryURL`) bypasses filesystem `RootAdmission` and is `.open`
    /// only when `isCachedRepository` confirms its mirror is still published in `metab`'s
    /// cache, returning `.gone` otherwise so evicted caches never trigger unasked cold
    /// clones on launch. Every other root is admitted as a local folder path.
    public static func admitRoot(
        _ root: String,
        local: (String) -> RootAdmission,
        isCachedRepository: (URL) -> Bool = { _ in false }
    ) -> RootAdmission {
        if let repository = PresentPlan.repositoryURL(root) {
            return isCachedRepository(repository) ? .open(repository.absoluteString) : .gone
        }
        return local(root)
    }

    /// Admits local folder roots with `local` and repository roots against
    /// `cachedRepositories` without touching the filesystem for repository entries.
    public func admitted(
        local: (String) -> RootAdmission,
        cachedRepositories: Set<URL> = []
    ) -> AdmittedSession {
        admitted { Self.admitRoot($0, local: local, isCachedRepository: cachedRepositories.contains) }
    }

    /// Every distinct canonical GitHub repository URL referenced by this session's windows
    /// or background pages, in order.
    public var repositoryURLs: [URL] {
        var seen = Set<URL>()
        var urls: [URL] = []
        for root in roots {
            if let repository = PresentPlan.repositoryURL(root), seen.insert(repository).inserted {
                urls.append(repository)
            }
        }
        return urls
    }

    /// The session with each page's root admitted (`RootAdmission`): an open root takes its
    /// canonical identity, so aliases of one folder share one session and one server, a
    /// deferred root keeps the identity it resolved to, and a page whose root is gone or
    /// invalid is dropped, as is a window left with no page. Each window's selection stays
    /// on its page, or moves to the nearest one kept. Each distinct root is admitted once.
    /// A background folder is admitted the same way, and dropped if a window shows it or
    /// an earlier background folder is the same one.
    public func admitted(_ admit: (String) -> RootAdmission) -> AdmittedSession {
        var admissions: [String: RootAdmission] = [:]
        var deferred: Set<String> = []
        var windows: [SavedWindow] = []
        for window in self.windows {
            var pages: [SavedPage] = []
            var selected = 0
            for (index, page) in window.pages.enumerated() {
                let admission = admissions[page.root] ?? admit(page.root)
                admissions[page.root] = admission
                let root: String
                switch admission {
                case .open(let canonical):
                    root = canonical
                case .deferred(let resolved):
                    root = resolved
                    deferred.insert(resolved)
                case .gone, .invalid:
                    continue
                }
                if index <= window.selected { selected = pages.count }
                pages.append(SavedPage(root: root, page: page.page))
            }
            guard !pages.isEmpty else { continue }
            windows.append(SavedWindow(pages: pages, selected: selected, frame: window.frame))
        }
        var seen = Set(windows.flatMap { $0.pages.map(\.root) })
        var background: [SavedPage] = []
        for page in self.background {
            let admission = admissions[page.root] ?? admit(page.root)
            admissions[page.root] = admission
            let root: String
            switch admission {
            case .open(let canonical):
                root = canonical
            case .deferred(let resolved):
                root = resolved
                deferred.insert(resolved)
            case .gone, .invalid:
                continue
            }
            guard seen.insert(root).inserted else { continue }
            background.append(SavedPage(root: root, page: page.page))
        }
        return AdmittedSession(session: SavedSession(windows: windows, background: background), deferred: deferred)
    }

    /// The session cut to `budget`: its front windows, and in each its first pages and the
    /// one it shows, until the budget's windows or pages run out; then the background
    /// folders shown most recently, each a page, while pages remain.
    public func limited(to budget: RestoreBudget) -> SavedSession {
        var windows: [SavedWindow] = []
        var pagesLeft = budget.pages
        for window in self.windows.prefix(budget.windows) where pagesLeft > 0 {
            guard window.pages.count > pagesLeft else {
                windows.append(window)
                pagesLeft -= window.pages.count
                continue
            }
            var pages = Array(window.pages.prefix(pagesLeft))
            var selected = window.selected
            if !pages.indices.contains(selected), window.pages.indices.contains(selected) {
                pages[pages.count - 1] = window.pages[selected]
                selected = pages.count - 1
            }
            windows.append(SavedWindow(pages: pages, selected: selected, frame: window.frame))
            pagesLeft = 0
        }
        return SavedSession(windows: windows, background: Array(background.prefix(pagesLeft)))
    }

    /// Every page of every window, and every background folder's page.
    public var pageCount: Int { windows.reduce(background.count) { $0 + $1.pages.count } }

    /// Every root once, in the order the restore opens their folders (`OpenFolders`): each
    /// window's pages, front window first, then the background folders.
    public var roots: [String] {
        var seen = Set<String>()
        return (windows.flatMap { $0.pages.map(\.root) } + background.map(\.root)).filter { seen.insert($0).inserted }
    }

    /// The session as the restore builds it. One with folders in the background and no
    /// window, which a quit after the last window closed saves, or a launch finds when
    /// every saved window's folder is gone, would open to nothing: neither a window nor
    /// the Open panel, since folders are open. Its first background folder, the one shown
    /// most recently, gets a window of its own instead, placed as a new folder's is, and
    /// is the front window's page, which starts first (`RestoreQueue`).
    public var withFrontWindow: SavedSession {
        guard windows.isEmpty, let front = background.first else { return self }
        return SavedSession(
            windows: [SavedWindow(pages: [front], selected: 0, frame: nil)], background: Array(background.dropFirst()))
    }
}

/// A saved session after admission, and the roots in it whose servers wait for one of
/// their windows to be brought forward.
public nonisolated struct AdmittedSession: Equatable, Sendable {
    public var session: SavedSession
    public var deferred: Set<String>
}

/// How much of a saved session a launch rebuilds; the rest is dropped.
///
/// Measured on macOS 26.5.2 by building windows that each hold a never-loaded web view,
/// as a restore builds them, as main-thread time and the footprint added to the app:
///
/// - 20 separate windows: 187 ms, 16 MB
/// - 20 tabs in one window: 588 ms, 23 MB
/// - 50 tabs in one window: 1.76 s, 55 MB
/// - 100 tabs in one window: 4.47 s, 113 MB
///
/// The tabs are an earlier build's, which could put pages in one window's tabs; each page
/// now has a window of its own. Each window's shown page then loads, one WebContent
/// process of 111 to 143 MB (`PageDiscardPolicy`), and each distinct root starts a server
/// of about 65 MB (the server-topology brief). The standard budget keeps a launch under
/// two seconds of building and under 3 GB of pages at the measured upper figure: far past
/// an everyday session, and a bound on an edited or corrupted file. An earlier build's
/// window of tabs reopens as a window per tab, of which only the one it showed loads at
/// launch (`FolderWindows.restore`), so the bound holds for its file too.
public nonisolated struct RestoreBudget: Equatable, Sendable {
    public static let standard = RestoreBudget(windows: 20, pages: 50)

    public var windows: Int
    public var pages: Int

    public init(windows: Int, pages: Int) {
        self.windows = windows
        self.pages = pages
    }
}

/// One window and the page it shows.
///
/// An earlier build could put several folders in one window's tabs, and saved them here
/// in tab-bar order, under the keys `tabs` and `selected`, which this build keeps: it saves
/// one page per window, and reopens each page of an earlier build's window in a window of
/// its own (`FolderWindows.restore`).
public nonisolated struct SavedWindow: Codable, Equatable, Sendable {
    /// The window's page: one, as this build saves it.
    public var pages: [SavedPage]
    /// The index of the page the window shows.
    public var selected: Int
    /// `NSWindow.frameDescriptor`, which `NSWindow.setFrame(from:)` reads back.
    public var frame: String?

    public init(pages: [SavedPage], selected: Int, frame: String?) {
        self.pages = pages
        self.selected = selected
        self.frame = frame
    }

    private enum CodingKeys: String, CodingKey {
        case pages = "tabs"
        case selected, frame
    }
}

public nonisolated struct SavedPage: Codable, Equatable, Sendable {
    /// The canonical path of a local folder, or the canonical URL of a cached GitHub
    /// repository (`PresentPlan.repositoryURL`), whose server serves the page. Kept as a
    /// plain string so dev and release builds share `session.json` cleanly.
    public var root: String
    /// The page shown, or nil for the entry page.
    public var page: PageAddress?

    public init(root: String, page: PageAddress?) {
        self.root = root
        self.page = page
    }
}

/// The order a restored session's servers start in, one at a time.
///
/// The front window's page starts first, then the pages the other windows show, front to
/// back, then every other page, window by window: an earlier build's tabs that their
/// window did not show. Each root starts once, however many windows show it. A root is
/// **selected** once a window showing it becomes key, as the front window does at launch
/// and any other does when it is brought forward. A root in a protected location starts
/// only once it is selected, so a restore raises no privacy prompt for a folder nobody is
/// looking at; the front window's root is selected, so it starts even there. A selected
/// root starts next. A background root is checked again when its turn comes
/// (`next(stillOpen:)`), since its folder can change while the roots before it start. A
/// folder open in the background (`SavedSession.background`) has no window: it waits, as
/// a protected root does, until a window shows it.
public nonisolated struct RestoreQueue: Equatable, Sendable {
    /// The roots to start, in order.
    public private(set) var pending: [String] = []
    /// The roots waiting to be selected.
    public private(set) var deferred: [String] = []
    /// The roots selected, the front window's among them: they start as the
    /// user's choice, without the background check, before their turn or after it.
    public private(set) var selected: Set<String> = []
    /// The roots whose restored start launched, which a later selection still marks as
    /// selected.
    public private(set) var started: Set<String> = []
    /// The root `next` returned last, while its start is outstanding, until `finish`,
    /// `putBack`, `hold`, or `remove` settles it.
    private var outstanding: String?
    /// The roots selected while `outstanding`'s start was outstanding, in order, its own
    /// included, which `putBack` keeps ahead of it.
    private var selectedWhileOutstanding: [String] = []

    public init(_ session: SavedSession, isProtected: (String) -> Bool) {
        let shown = session.windows.compactMap { window in
            window.pages.indices.contains(window.selected) ? window.pages[window.selected].root : nil
        }
        let rest = session.windows.flatMap { $0.pages.map(\.root) }
        for (index, root) in (shown + rest).enumerated() where !pending.contains(root) && !deferred.contains(root) {
            if index > 0, isProtected(root) {
                deferred.append(root)
            } else {
                pending.append(root)
                if index == 0 { selected.insert(root) }
            }
        }
        for root in session.background.map(\.root) where !pending.contains(root) && !deferred.contains(root) {
            deferred.append(root)
        }
    }

    public var isEmpty: Bool { pending.isEmpty && deferred.isEmpty }

    /// Whether `root` is the one `next` returned last and its start is not yet settled.
    public func isOutstanding(_ root: String) -> Bool { outstanding == root }

    /// The next root to start, outstanding until its start is settled. A background root
    /// that `stillOpen` no longer admits waits to be selected instead, and the next one is
    /// tried.
    public mutating func next(stillOpen: (String) -> Bool = { _ in true }) -> String? {
        settle()
        while !pending.isEmpty {
            let root = pending.removeFirst()
            if selected.contains(root) || stillOpen(root) {
                outstanding = root
                return root
            }
            deferred.append(root)
        }
        return nil
    }

    /// `root` was selected: it starts next. Returns false if `root` is not
    /// waiting to start, because its start is outstanding, it has started, or it is not
    /// part of the restore. A root whose start is outstanding, or that has started, is
    /// recorded as selected, so if it is put back or requeued it starts as the user's
    /// choice, without the background check.
    @discardableResult
    public mutating func select(_ root: String) -> Bool {
        if root == outstanding {
            selected.insert(root)
            selectedWhileOutstanding.append(root)
            return false
        }
        guard pending.contains(root) || deferred.contains(root) else {
            if started.contains(root) { selected.insert(root) }
            return false
        }
        pending.removeAll { $0 == root }
        deferred.removeAll { $0 == root }
        pending.insert(root, at: 0)
        selected.insert(root)
        if outstanding != nil { selectedWhileOutstanding.append(root) }
        return true
    }

    /// `root`'s launch was refused at the last check before spawning, at its turn or at a
    /// later restart: it waits to be selected, unless it was.
    public mutating func hold(_ root: String) {
        if root == outstanding { settle() }
        guard !selected.contains(root), !deferred.contains(root) else { return }
        pending.removeAll { $0 == root }
        deferred.append(root)
    }

    /// `root`, just taken with `next`, found no runtime to start from: it is next again,
    /// after any root selected while it waited, unless it was itself selected after
    /// those. Once a runtime is accepted it is admitted again in its turn, keeps its
    /// place, and a selection can still put another root before it.
    public mutating func putBack(_ root: String) {
        guard !pending.contains(root), !deferred.contains(root) else { return }
        var ahead: Set<String> = []
        if root == outstanding {
            let since = selectedWhileOutstanding.lastIndex(of: root).map { $0 + 1 } ?? 0
            ahead = Set(selectedWhileOutstanding[since...])
            settle()
        }
        // The roots selected meanwhile are at the front, the latest first.
        pending.insert(root, at: pending.prefix { ahead.contains($0) }.count)
    }

    /// `root`, taken with `next`, started. A start that `remove` (or another settle)
    /// already ended is not this one: a root whose pages all closed while its start waited
    /// is forgotten, even if that start then reports it launched.
    public mutating func finish(_ root: String) {
        guard root == outstanding else { return }
        settle()
        started.insert(root)
    }

    /// `root`, selected, had a later start refused at the moment of spawning, as a restart
    /// whose saved path now leads to another folder is: it starts next again, as the
    /// user's choice, so it is resolved again. One not selected waits to be selected (`hold`).
    public mutating func requeue(_ root: String) {
        guard selected.contains(root), root != outstanding, !pending.contains(root) else { return }
        deferred.removeAll { $0 == root }
        pending.insert(root, at: 0)
    }

    /// Every page of `root` closed, before its server started or after.
    public mutating func remove(_ root: String) {
        if root == outstanding { settle() }
        pending.removeAll { $0 == root }
        deferred.removeAll { $0 == root }
        selected.remove(root)
        started.remove(root)
    }

    /// The user chose to start `saved`, whose path now leads to the folder `canonical`
    /// (`RootActivation`), and its pages moved to that folder's session: `saved` leaves the
    /// restore, and `canonical` starts next as the user's choice, whether it waited to
    /// start or to be selected, or has no session yet. One that is open already (`isOpen`)
    /// and not waiting here is left as it is: starting, running, failed, or waiting for a
    /// runtime.
    public mutating func redirect(_ saved: String, to canonical: String, isOpen: Bool) {
        remove(saved)
        guard !select(canonical), !isOpen else { return }
        pending.insert(canonical, at: 0)
        selected.insert(canonical)
    }

    private mutating func settle() {
        outstanding = nil
        selectedWhileOutstanding = []
    }
}

/// The saved session: one JSON file, owner-only, in the app's Application Support folder
/// (`AppIdentity.supportDirectory`), which both variants share.
///
/// A save publishes atomically: it writes a private temporary file beside the session,
/// named uniquely, and renames it over the old one, so a reader, the next launch after a
/// crash included, finds the previous session or the new one and never part of one.
/// Two copies of the app running at once, a development build and a release or two
/// development builds, therefore never mix their saves: the last one wins. It promises
/// atomic visibility, not durability: a power loss may lose the last save, which costs
/// only the windows of that moment.
public nonisolated struct SessionStore: Sendable {
    public static let fileName = "session.json"
    /// A session of a hundred pages is about 20 KB; a file past this is not one.
    public static let byteLimit = 1 << 20

    public enum LoadError: Error, Equatable {
        /// More than `byteLimit` bytes.
        case tooLarge
        /// A link, a pipe, or anything else but a regular file.
        case notARegularFile
    }

    /// Bytes asked of each `read(2)`.
    static let readChunk = 64 * 1024

    public let url: URL

    public init(directory: URL) {
        url = directory.appending(path: Self.fileName)
    }

    /// The saved session, or nil if there is none.
    ///
    /// The file is opened once, without following a link and without waiting on a pipe,
    /// checked through that descriptor to be a regular file, and read through it to at
    /// most one byte past `byteLimit`, so neither a replacement nor growth after the check
    /// can make the read larger.
    public func load() throws -> SavedSession? {
        try load(afterOpening: nil)
    }

    /// `afterOpening` runs between the check and the read: the seam the tests use to
    /// replace or grow the file there.
    func load(afterOpening: (() throws -> Void)?) throws -> SavedSession? {
        guard let data = try Self.readFile(url, limit: Self.byteLimit, afterOpening: afterOpening) else { return nil }
        return try JSONDecoder().decode(SavedSession.self, from: data)
    }

    /// The same bounded read protects the app's port hints.
    static func readFile(_ url: URL, limit: Int, afterOpening: (() throws -> Void)? = nil) throws -> Data? {
        let fd = open(url.path(percentEncoded: false), O_RDONLY | O_NOFOLLOW | O_NONBLOCK | O_CLOEXEC)
        guard fd >= 0 else {
            switch errno {
            case ENOENT: return nil
            case ELOOP: throw LoadError.notARegularFile
            default: throw POSIXError(POSIXErrorCode(rawValue: errno) ?? .EIO)
            }
        }
        defer { close(fd) }
        var info = stat()
        guard fstat(fd, &info) == 0 else { throw POSIXError(POSIXErrorCode(rawValue: errno) ?? .EIO) }
        guard info.st_mode & S_IFMT == S_IFREG else { throw LoadError.notARegularFile }
        try afterOpening?()
        var data = Data()
        var buffer = [UInt8](repeating: 0, count: Self.readChunk)
        while data.count <= limit {
            let count = read(fd, &buffer, min(buffer.count, limit + 1 - data.count))
            if count < 0 {
                if errno == EINTR { continue }
                throw POSIXError(POSIXErrorCode(rawValue: errno) ?? .EIO)
            }
            if count == 0 { break }
            data.append(contentsOf: buffer[..<count])
        }
        guard data.count <= limit else { throw LoadError.tooLarge }
        return data
    }

    public func save(_ session: SavedSession) throws {
        let encoder = JSONEncoder()
        encoder.outputFormatting = [.prettyPrinted, .sortedKeys, .withoutEscapingSlashes]
        try Self.writeFile(encoder.encode(session), to: url)
    }

    static func writeFile(_ data: Data, to url: URL) throws {
        let directory = url.deletingLastPathComponent()
        try FileManager.default.createDirectory(
            at: directory, withIntermediateDirectories: true, attributes: [.posixPermissions: 0o700])
        let temporary = directory.appending(path: ".\(url.lastPathComponent).\(UUID().uuidString)")
        let temporaryPath = temporary.path(percentEncoded: false)
        let fd = open(temporaryPath, O_WRONLY | O_CREAT | O_EXCL | O_NOFOLLOW | O_CLOEXEC, 0o600)
        guard fd >= 0 else { throw POSIXError(POSIXErrorCode(rawValue: errno) ?? .EIO) }
        var published = false
        defer { if !published { unlink(temporaryPath) } }
        let written = data.withUnsafeBytes { bytes in
            var offset = 0
            while offset < bytes.count {
                let count = write(fd, bytes.baseAddress! + offset, bytes.count - offset)
                if count < 0 {
                    if errno == EINTR { continue }
                    return false
                }
                offset += count
            }
            return true
        }
        let writeError = errno
        guard close(fd) == 0, written else {
            throw POSIXError(POSIXErrorCode(rawValue: written ? errno : writeError) ?? .EIO)
        }
        guard rename(temporaryPath, url.path(percentEncoded: false)) == 0 else {
            throw POSIXError(POSIXErrorCode(rawValue: errno) ?? .EIO)
        }
        published = true
    }
}
