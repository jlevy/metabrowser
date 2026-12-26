import Darwin
import Foundation
import Testing
@testable import ShellCore

@Suite struct ProtectedLocationsTests {
    private let home = "/Homes/me"

    @Test func foldersMacOSAsksAboutAreProtected() {
        for path in [
            "/Homes/me/Desktop", "/Homes/me/Documents/notes", "/Homes/me/Downloads/x/y",
            "/Homes/me/Library/Mobile Documents/com~apple~CloudDocs/notes",
            "/Homes/me/Library/CloudStorage/Dropbox", "/Homes/me/Library/Containers/com.example.app",
            "/Homes/me/Library/Group Containers/group.x", "/Volumes/USB", "/Volumes/Share/docs", "/Network/Servers/x",
        ] {
            #expect(ProtectedLocations.contains(path, home: home), "\(path)")
        }
    }

    @Test func aFolderThatHoldsOneIsProtectedSinceServingItReadsThem() {
        for path in ["/Homes/me", "/Homes", "/", "/Homes/me/Library"] {
            #expect(ProtectedLocations.contains(path, home: home), "\(path)")
        }
    }

    /// Review D1: macOS volumes are usually case-insensitive, and the Data volume's
    /// firmlinks give every protected location a second spelling.
    @Test func caseVariantsAndDataVolumeSpellingsAreProtectedToo() {
        for path in [
            "/volumes/usb", "/VOLUMES", "/System/Volumes/Data/Volumes/usb", "/Homes/me/documents",
            "/System/Volumes/Data/Homes/me/Documents/x", "/system/volumes/data/homes/ME/desktop",
            "/System/Volumes/Data", "/homes",
        ] {
            #expect(ProtectedLocations.contains(path, home: home), "\(path)")
        }
        #expect(ProtectedLocations.isInside("/volumes/x", home: home))
        #expect(ProtectedLocations.isInside("/System/Volumes/Data/Homes/me/Downloads", home: home))
        #expect(!ProtectedLocations.isInside("/System/Volumes/Data", home: home), "it holds them, and may be opened")
        #expect(!ProtectedLocations.isInside("/homes/me", home: home))
    }

    @Test func everythingElseIsNot() {
        for path in [
            "/Homes/me/wrk/github/fdu", "/Homes/me/Desktop-old", "/Homes/me/Documentsx", "/Homes/me/Library/Logs",
            "/opt/data", "/private/tmp/x", "/Homes/other/Documents", "/Volumesx",
        ] {
            #expect(!ProtectedLocations.contains(path, home: home), "\(path)")
        }
    }
}

@Suite struct RestoreQueueTests {
    private func window(_ roots: [String], selected: Int = 0) -> SavedWindow {
        SavedWindow(pages: roots.map { SavedPage(root: $0, page: nil) }, selected: selected, frame: nil)
    }

    private func drain(_ queue: inout RestoreQueue) -> [String] {
        var started: [String] = []
        while let next = queue.next() { started.append(next) }
        return started
    }

    @Test func theFrontTabStartsFirstThenTheShownTabsThenTheRest() {
        let session = SavedSession(windows: [
            window(["/a", "/b", "/c"], selected: 1),
            window(["/d", "/e"], selected: 1),
            window(["/f"]),
        ])
        var queue = RestoreQueue(session, isProtected: { _ in false })
        #expect(drain(&queue) == ["/b", "/e", "/f", "/a", "/c", "/d"])
    }

    @Test func eachRootStartsOnceHoweverManyTabsShowIt() {
        let session = SavedSession(windows: [window(["/a", "/b", "/a"], selected: 2), window(["/b", "/a"])])
        var queue = RestoreQueue(session, isProtected: { _ in false })
        #expect(drain(&queue) == ["/a", "/b"])
    }

    @Test func aProtectedRootWaitsUntilItsTabIsSelected() {
        let session = SavedSession(windows: [
            window(["/docs", "/a"], selected: 1),
            window(["/desk"]),
        ])
        let isProtected = { (root: String) in root == "/docs" || root == "/desk" }
        var queue = RestoreQueue(session, isProtected: isProtected)
        #expect(drain(&queue) == ["/a"])
        #expect(queue.deferred == ["/desk", "/docs"])
        let moved = queue.select("/docs")
        #expect(moved)
        #expect(drain(&queue) == ["/docs"])
        #expect(queue.deferred == ["/desk"])
    }

    @Test func theFrontTabStartsEvenInAProtectedLocationSinceItIsSelected() {
        let session = SavedSession(windows: [window(["/docs"]), window(["/desk"])])
        var queue = RestoreQueue(session, isProtected: { $0 != "/a" })
        #expect(drain(&queue) == ["/docs"])
        #expect(queue.deferred == ["/desk"])
    }

    @Test func aSelectedTabJumpsTheQueue() {
        let session = SavedSession(windows: [window(["/a", "/b", "/c", "/d"])])
        var queue = RestoreQueue(session, isProtected: { _ in false })
        let first = queue.next()
        #expect(first == "/a")
        let selected = [queue.select("/d"), queue.select("/a"), queue.select("/z")]
        #expect(selected == [true, false, false], "/a has started, and /z is not part of the restore")
        #expect(drain(&queue) == ["/d", "/b", "/c"])
    }

    /// A background root whose launch was refused at the last check waits for its window, and
    /// starts once that is selected.
    @Test func aRootRefusedAtLaunchWaitsForItsTab() {
        let session = SavedSession(windows: [window(["/front", "/b"])])
        var queue = RestoreQueue(session, isProtected: { _ in false })
        let started = [queue.next(), queue.next()]
        #expect(started == ["/front", "/b"])
        queue.hold("/b")
        queue.hold("/front")  // selected: it never waits
        #expect(queue.deferred == ["/b"])
        let selected = queue.select("/b")
        let next = queue.next(stillOpen: { _ in false })
        #expect(selected && next == "/b")
    }

    @Test func aRootWhoseTabsAllClosedIsForgotten() {
        let session = SavedSession(windows: [window(["/a", "/b", "/docs"])])
        var queue = RestoreQueue(session, isProtected: { $0 == "/docs" })
        queue.remove("/b")
        queue.remove("/docs")
        #expect(drain(&queue) == ["/a"])
        #expect(queue.deferred.isEmpty)
        let moved = queue.select("/docs")
        #expect(!moved)
    }
}

@Suite struct SavedSessionTests {
    private func savedPage(_ root: String, _ page: PageAddress? = nil) -> SavedPage { SavedPage(root: root, page: page) }

    @Test func admissionDropsWhatCannotBeShownAndClampsTheSelection() {
        let session = SavedSession(windows: [
            SavedWindow(
                pages: [savedPage("/gone"), savedPage("/bad/../x"), savedPage("/here", .view(of: "a.md")), savedPage("/docs")],
                selected: 7, frame: "f"),
            SavedWindow(pages: [savedPage("/gone")], selected: 0, frame: nil),
            SavedWindow(pages: [], selected: 0, frame: nil),
        ])
        let admitted = session.admitted { root in
            switch root {
            case "/here": .open("/here")
            case "/docs": .deferred("/docs")
            case "/gone": .gone
            default: .invalid
            }
        }
        #expect(admitted.session == SavedSession(windows: [
            SavedWindow(pages: [savedPage("/here", .view(of: "a.md")), savedPage("/docs")], selected: 1, frame: "f"),
        ]))
        #expect(admitted.deferred == ["/docs"])
    }

    @Test func theSelectionFollowsItsTabWhenEarlierTabsAreDropped() {
        let session = SavedSession(windows: [
            SavedWindow(pages: [savedPage("/gone"), savedPage("/a"), savedPage("/b")], selected: 2, frame: nil),
        ])
        let admitted = session.admitted { $0 == "/gone" ? .gone : .open($0) }
        #expect(admitted.session.windows.first?.selected == 1)
    }

    /// Aliases of one folder become one root, so they share one session and one server,
    /// and each root is resolved once however many pages name it.
    @Test func aliasesOfOneFolderBecomeOneRootResolvedOnce() {
        let session = SavedSession(windows: [
            SavedWindow(pages: [savedPage("/link"), savedPage("/wrk/app"), savedPage("/link")], selected: 0, frame: nil),
        ])
        var resolved: [String] = []
        let admitted = session.admitted { root in
            resolved.append(root)
            return .open("/wrk/app")
        }
        #expect(admitted.session.windows[0].pages.map(\.root) == ["/wrk/app", "/wrk/app", "/wrk/app"])
        #expect(resolved == ["/link", "/wrk/app"])
        var queue = RestoreQueue(admitted.session, isProtected: admitted.deferred.contains)
        #expect(queue.next() == "/wrk/app")
        #expect(queue.next() == nil)
    }

    /// The defect B1 and C1 describe, end to end through the queue: a background root that
    /// now resolves into a protected location waits for its window.
    @Test func aBackgroundRootThatResolvesIntoAProtectedLocationWaits() {
        let session = SavedSession(windows: [
            SavedWindow(pages: [savedPage("/wrk/app"), savedPage("/proj")], selected: 0, frame: nil),
        ])
        let admitted = session.admitted { $0 == "/proj" ? .deferred("/proj") : .open($0) }
        var queue = RestoreQueue(admitted.session, isProtected: admitted.deferred.contains)
        #expect(queue.next() == "/wrk/app")
        #expect(queue.next() == nil)
        #expect(queue.deferred == ["/proj"])
    }

    @Test func aSessionPastTheBudgetKeepsItsFrontWindowsAndEachWindowsShownTab() {
        let window = { (count: Int, selected: Int) in
            SavedWindow(pages: (0..<count).map { self.savedPage("/r\($0)") }, selected: selected, frame: nil)
        }
        let budget = RestoreBudget(windows: 2, pages: 5)
        let session = SavedSession(windows: [window(3, 0), window(4, 3), window(1, 0)])
        let kept = session.limited(to: budget)
        #expect(kept.windows.count == 2)
        #expect(kept.windows[0] == window(3, 0))
        // Two pages are left for the second window: its first, and the one it shows.
        #expect(kept.windows[1].pages.map(\.root) == ["/r0", "/r3"])
        #expect(kept.windows[1].selected == 1)
        #expect(session.limited(to: RestoreBudget(windows: 9, pages: 9)) == session)
    }

    /// Review B3's input: ten thousand windows in a file well under the byte limit. Only the
    /// budget's worth reach admission, window creation, or the queue.
    @Test func aHostileSessionBuildsOnlyTheBudget() throws {
        let session = SavedSession(windows: Array(repeating: SavedWindow(pages: [savedPage("/")], selected: 0, frame: nil), count: 10_000))
        #expect(try JSONEncoder().encode(session).count < SessionStore.byteLimit)
        var admissions = 0
        let admitted = session.limited(to: .standard).admitted { root in
            admissions += 1
            return .deferred(root)
        }
        #expect(admitted.session.windows.count == RestoreBudget.standard.windows)
        #expect(admissions == 1)
        let pages = SavedSession(windows: [SavedWindow(pages: (0..<10_000).map { savedPage("/r\($0)") }, selected: 0, frame: nil)])
        #expect(pages.limited(to: .standard).windows[0].pages.count == RestoreBudget.standard.pages)
    }

    /// Cached mirror windows share the unchanged `SavedPage.root: String` wire schema with
    /// local folders, bypass filesystem `RootAdmission`, and drop evicted repositories
    /// cleanly so launch never triggers unasked cold clones.
    @Test func cachedMirrorWindowsPersistWithUnchangedWireFormatAndSkipEvictedCaches() throws {
        let cached = URL(string: "https://github.com/octo/cached")!
        let evicted = URL(string: "https://github.com/octo/evicted")!
        let prPage = try #require(PageAddress(reference: "/pull/42?tab=files"))
        let session = SavedSession(
            windows: [
                SavedWindow(pages: [savedPage(evicted.absoluteString, .view(of: "README.md"))], selected: 0, frame: nil),
                SavedWindow(pages: [savedPage(cached.absoluteString, prPage)], selected: 0, frame: "0 0 900 700 0 0 1512 949 "),
                SavedWindow(pages: [savedPage("/wrk/app", .view(of: "notes.md"))], selected: 0, frame: nil),
            ],
            background: [
                savedPage(evicted.absoluteString, nil),
                savedPage("https://github.com/octo/cached/pull/99", nil),  // non-canonical: must be rejected
            ])

        // Wire format keeps `root` as a plain string compatible across dev and release builds.
        let encoded = try JSONEncoder().encode(session)
        let jsonObject = try #require(JSONSerialization.jsonObject(with: encoded) as? [String: Any])
        let encodedWindows = try #require(jsonObject["windows"] as? [[String: Any]])
        let tabs = try #require(encodedWindows[1]["tabs"] as? [[String: Any]])
        #expect(tabs[0]["root"] as? String == cached.absoluteString)
        #expect(tabs[0]["page"] as? String == "/pull/42?tab=files")
        #expect(try JSONDecoder().decode(SavedSession.self, from: encoded) == session)

        #expect(session.repositoryURLs == [evicted, cached])

        var localChecks: [String] = []
        let admitted = session.admitted(
            local: { root in
                localChecks.append(root)
                return root == "/wrk/app" ? .open(root) : .invalid
            },
            cachedRepositories: [cached])

        // Canonical repository URLs never reach filesystem admission.
        #expect(!localChecks.contains(cached.absoluteString))
        #expect(!localChecks.contains(evicted.absoluteString))
        #expect(localChecks.contains("/wrk/app"))
        #expect(admitted.deferred.isEmpty)
        #expect(admitted.session == SavedSession(
            windows: [
                SavedWindow(pages: [savedPage(cached.absoluteString, prPage)], selected: 0, frame: "0 0 900 700 0 0 1512 949 "),
                SavedWindow(pages: [savedPage("/wrk/app", .view(of: "notes.md"))], selected: 0, frame: nil),
            ],
            background: []))

        var queue = RestoreQueue(admitted.session, isProtected: admitted.deferred.contains)
        #expect(queue.next() == cached.absoluteString)
        #expect(queue.next() == "/wrk/app")
        #expect(queue.next() == nil)
    }
}

@Suite struct SessionStoreTests {
    private let session = SavedSession(windows: [
        SavedWindow(
            pages: [SavedPage(root: "/Homes/me/notes", page: .view(of: "plan.md")), SavedPage(root: "/opt/x", page: nil)],
            selected: 1, frame: "0 0 1200 820 0 0 1512 949 "),
    ])

    private func mode(_ path: String) throws -> Int? {
        try FileManager.default.attributesOfItem(atPath: path)[.posixPermissions] as? Int
    }

    @Test func savesPrivatelyAndReadsBack() throws {
        let directory = try temporaryDirectory()
        defer { try? FileManager.default.removeItem(at: directory) }
        let store = SessionStore(directory: directory.appending(path: "Application Support/app"))
        #expect(try store.load() == nil)
        try store.save(session)
        #expect(try store.load() == session)
        #expect(try mode(store.url.path(percentEncoded: false)) == 0o600)
        #expect(try mode(store.url.deletingLastPathComponent().path(percentEncoded: false)) == 0o700)
    }

    @Test func aSaveReplacesTheFileWholeAndLeavesNoTemporaryFile() throws {
        let directory = try temporaryDirectory()
        defer { try? FileManager.default.removeItem(at: directory) }
        let store = SessionStore(directory: directory)
        try store.save(session)
        try store.save(SavedSession(windows: []))
        #expect(try store.load() == SavedSession(windows: []))
        #expect(try FileManager.default.contentsOfDirectory(atPath: directory.path(percentEncoded: false))
            == [SessionStore.fileName])
    }

    @Test func aFailedSaveKeepsThePreviousFile() throws {
        let directory = try temporaryDirectory()
        defer {
            chmod(directory.path(percentEncoded: false), 0o700)
            try? FileManager.default.removeItem(at: directory)
        }
        let store = SessionStore(directory: directory)
        try store.save(session)
        chmod(directory.path(percentEncoded: false), 0o500)  // no new file can be created here
        #expect(throws: (any Error).self) { try store.save(SavedSession(windows: [])) }
        #expect(try store.load() == session)
    }

    /// mb-d71s: a development build and a release now share one session file, and two
    /// copies can run at once. Each save is a whole file renamed into place, so however
    /// their saves interleave, a launch reads one copy's session or the other's, never a
    /// mix, and no temporary file is left behind. The last save wins.
    @Test func twoCopiesSavingAtOnceNeverLeaveAMixedFile() async throws {
        let directory = try temporaryDirectory()
        defer { try? FileManager.default.removeItem(at: directory) }
        let small = session
        // Large enough that a write takes many system calls, so a torn file would show.
        let large = SavedSession(windows: (0..<200).map { index in
            SavedWindow(
                pages: [SavedPage(root: "/Homes/me/project-\(index)", page: .view(of: "notes/\(index).md"))],
                selected: 0, frame: "0 0 1200 820 0 0 1512 949 ")
        })
        try SessionStore(directory: directory).save(small)
        let rounds = 150
        let dev = Task.detached { try Self.save(small, to: directory, times: rounds) }
        let release = Task.detached { try Self.save(large, to: directory, times: rounds) }
        let launches = Task.detached {
            Self.unexpectedLoads(from: directory, times: rounds * 2, allowed: [small, large])
        }
        try await dev.value
        try await release.value
        #expect(await launches.value == [])
        let last = try SessionStore(directory: directory).load()
        #expect(last == small || last == large)
        #expect(try FileManager.default.contentsOfDirectory(atPath: directory.path(percentEncoded: false))
            == [SessionStore.fileName])
    }

    nonisolated private static func save(_ session: SavedSession, to directory: URL, times: Int) throws {
        let store = SessionStore(directory: directory)
        for _ in 0..<times { try store.save(session) }
    }

    /// What each load found that is not one of `allowed`: an error, nothing, or another
    /// session.
    nonisolated private static func unexpectedLoads(
        from directory: URL, times: Int, allowed: [SavedSession]
    ) -> [String] {
        let store = SessionStore(directory: directory)
        var unexpected: [String] = []
        for _ in 0..<times {
            do {
                let loaded = try store.load()
                if !allowed.contains(where: { $0 == loaded }) {
                    unexpected.append(loaded.map { "\($0.windows.count) window(s)" } ?? "no session")
                }
            } catch {
                unexpected.append(String(describing: error))
            }
        }
        return unexpected
    }

    @Test func anUnreadableFileIsAnErrorNotAnEmptySession() throws {
        let directory = try temporaryDirectory()
        defer { try? FileManager.default.removeItem(at: directory) }
        let store = SessionStore(directory: directory)
        try Data("{\"windows\": [{\"tabs\": 3}]}".utf8).write(to: store.url)
        #expect(throws: DecodingError.self) { try store.load() }
        try Data(repeating: 0x20, count: SessionStore.byteLimit + 1).write(to: store.url)
        #expect(throws: SessionStore.LoadError.tooLarge) { try store.load() }
    }

    /// A pipe would block the launch on open, and a link could point anywhere: neither is
    /// read.
    @Test func aPipeOrALinkIsNotASessionAndOpeningOneDoesNotBlock() throws {
        let directory = try temporaryDirectory()
        defer { try? FileManager.default.removeItem(at: directory) }
        let store = SessionStore(directory: directory)
        let path = store.url.path(percentEncoded: false)
        #expect(mkfifo(path, 0o600) == 0)
        #expect(throws: SessionStore.LoadError.notARegularFile) { try store.load() }
        unlink(path)
        let real = directory.appending(path: "elsewhere.json")
        try SessionStore(directory: directory.appending(path: "other")).save(session)
        try FileManager.default.moveItem(at: directory.appending(path: "other/session.json"), to: real)
        try FileManager.default.createSymbolicLink(at: store.url, withDestinationURL: real)
        #expect(throws: SessionStore.LoadError.notARegularFile) { try store.load() }
    }

    /// The defect: the size was checked on one lookup and the file read on another, with no
    /// bound on the read. Bytes appended after the file is opened and checked still count.
    @Test func theLimitBoundsTheBytesReadNotASizeCheckedBefore() throws {
        let directory = try temporaryDirectory()
        defer { try? FileManager.default.removeItem(at: directory) }
        let store = SessionStore(directory: directory)
        try store.save(session)
        #expect(throws: SessionStore.LoadError.tooLarge) {
            try store.load(afterOpening: {
                let handle = try FileHandle(forWritingTo: store.url)
                try handle.seekToEnd()
                try handle.write(contentsOf: Data(repeating: 0x20, count: SessionStore.byteLimit))
                try handle.close()
            })
        }
    }

    @Test func aReplacementAfterOpeningReadsTheFileThatWasOpened() throws {
        let directory = try temporaryDirectory()
        defer { try? FileManager.default.removeItem(at: directory) }
        let store = SessionStore(directory: directory)
        try store.save(session)
        let huge = directory.appending(path: "huge.json")
        try Data(repeating: 0x20, count: SessionStore.byteLimit * 2).write(to: huge)
        let loaded = try store.load(afterOpening: {
            guard rename(huge.path(percentEncoded: false), store.url.path(percentEncoded: false)) == 0 else {
                throw POSIXError(.EIO)
            }
        })
        #expect(loaded == session)
    }
}
