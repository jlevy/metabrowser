import Foundation
import Testing
@testable import ShellCore

@Suite struct StickyPortStoreTests {
    private func tempDir() throws -> URL {
        let url = FileManager.default.temporaryDirectory
            .appendingPathComponent("sticky-port-tests-\(UUID().uuidString)", isDirectory: true)
        try FileManager.default.createDirectory(at: url, withIntermediateDirectories: true)
        return url
    }

    @Test func boundPortsInSeparateLanesPersistAcrossReload() throws {
        let dir = try tempDir()
        defer { try? FileManager.default.removeItem(at: dir) }

        let folder = SessionRoot.folder(URL(filePath: "/tmp/project-alpha", directoryHint: .isDirectory))
        let repo = SessionRoot.repository(try #require(URL(string: "https://github.com/octo/demo")))

        let store1 = StickyPortStore(directory: dir)
        let folderPort = store1.preferredBasePort(for: folder, lane: .folders)
        let repoPort = store1.preferredBasePort(for: repo, lane: .repositories)

        let folderRange = try #require(StickyPortStore.stickyRange(for: .folders))
        let repoRange = try #require(StickyPortStore.stickyRange(for: .repositories))
        #expect(folderRange.contains(folderPort))
        #expect(repoRange.contains(repoPort))

        // Every full 32-port `metab serve` walk from any sticky slot stays strictly disjoint
        // from 8443, every default LaunchLane range, and every other lane's sticky walk.
        let walk = CLIServeLaunch.portSearchCount
        let folderMaxWalk = folderRange.lowerBound..<(folderRange.upperBound - 1 + walk)
        let repoMaxWalk = repoRange.lowerBound..<(repoRange.upperBound - 1 + walk)
        #expect(!folderMaxWalk.contains(8443))
        #expect(!repoMaxWalk.contains(8443))
        #expect(!folderMaxWalk.overlaps(repoMaxWalk))
        for lane in LaunchLane.allCases {
            #expect(!folderMaxWalk.overlaps(lane.ports))
            #expect(!repoMaxWalk.overlaps(lane.ports))
        }

        store1.recordBoundPort(folderPort, for: folder, lane: .folders)
        store1.recordBoundPort(repoPort, for: repo, lane: .repositories)
        // Reloading from disk returns the exact same sticky ports even if requested in reverse order.
        let store2 = StickyPortStore(directory: dir)
        #expect(store2.preferredBasePort(for: repo, lane: .repositories) == repoPort)
        #expect(store2.preferredBasePort(for: folder, lane: .folders) == folderPort)
    }

    @Test func avoidsInUsePortsAndRemembersActualBoundPortWithinStickyRange() throws {
        let dir = try tempDir()
        defer { try? FileManager.default.removeItem(at: dir) }

        let rootA = SessionRoot.folder(URL(filePath: "/tmp/sticky-a", directoryHint: .isDirectory))
        let rootB = SessionRoot.folder(URL(filePath: "/tmp/sticky-b", directoryHint: .isDirectory))
        let store = StickyPortStore(directory: dir)

        let portA = store.preferredBasePort(for: rootA, lane: .folders)
        let portB = store.preferredBasePort(for: rootB, lane: .folders, excluding: [portA])
        #expect(portB != portA)

        // If rootA had to walk +1 at bind time (still inside the sticky range), future launches start there.
        let folderRange = try #require(StickyPortStore.stickyRange(for: .folders))
        let shifted = folderRange.contains(portA + 1) ? portA + 1 : folderRange.lowerBound
        store.recordBoundPort(shifted, for: rootA, lane: .folders)

        let reloaded = StickyPortStore(directory: dir)
        #expect(reloaded.preferredBasePort(for: rootA, lane: .folders) == shifted)

        // A port outside the sticky range is ignored by recordBoundPort.
        reloaded.recordBoundPort(8442, for: rootA, lane: .folders)
        #expect(reloaded.preferredBasePort(for: rootA, lane: .folders) == shifted)
    }

    @Test func cloningLaneAlwaysUsesLaneBasePortWithoutPersisting() throws {
        let dir = try tempDir()
        defer { try? FileManager.default.removeItem(at: dir) }

        let repo = SessionRoot.repository(try #require(URL(string: "https://github.com/octo/fresh")))
        let store = StickyPortStore(directory: dir)
        #expect(StickyPortStore.stickyRange(for: .cloningRepositories) == nil)
        #expect(store.preferredBasePort(for: repo, lane: .cloningRepositories) == LaunchLane.cloningRepositories.basePort)
    }

    private struct Hints: Decodable {
        struct Entry: Decodable {
            let identifier: Data
            let port: Int
        }
        let entries: [Entry]

        init(at url: URL) throws {
            self = try JSONDecoder().decode(Self.self, from: Data(contentsOf: url))
        }
    }

    @Test func successfulBindsUsePrivatePerInstallationHintsAndEvictOnReuse() throws {
        let dir = try tempDir()
        defer { try? FileManager.default.removeItem(at: dir) }

        let file = dir.appending(path: StickyPortStore.fileName)
        var tick: TimeInterval = 1000
        let store = StickyPortStore(directory: dir, now: { tick })
        let count = StickyPortStore.stickySlotCount
        let roots = (0...count).map { SessionRoot.folder(URL(filePath: "/tmp/private-folder-\($0)")) }
        let repo = SessionRoot.repository(try #require(URL(string: "https://github.com/octo/private-project")))
        for root in roots { _ = store.preferredBasePort(for: root, lane: .folders) }
        let repoPort = store.preferredBasePort(for: repo, lane: .repositories)
        #expect(!FileManager.default.fileExists(atPath: file.path))
        store.onBoundPort(for: repo, lane: .repositories)(repoPort)
        var ports: [Int] = []
        for root in roots {
            tick += 1
            let port = store.preferredBasePort(for: root, lane: .folders)
            store.onBoundPort(for: root, lane: .folders)(port)
            ports.append(port)
        }
        #expect(Set(ports).count == count)
        #expect(ports.first == ports.last)
        let hints = try Hints(at: file)
        #expect(hints.entries.count == count + 1)
        #expect(Set(hints.entries.map(\.port)).count == count + 1)
        let saved = try String(contentsOf: file, encoding: .utf8)
        #expect(!saved.contains("private-folder"))
        #expect(!saved.contains("github.com"))
        #expect(!saved.contains("private-project"))
        let mode = try FileManager.default.attributesOfItem(atPath: file.path)[.posixPermissions] as? Int
        #expect(mode == 0o600)

        let other = dir.appending(path: "second-install")
        StickyPortStore(directory: other).recordBoundPort(repoPort, for: repo, lane: .repositories)
        let otherHints = try Hints(at: other.appending(path: StickyPortStore.fileName))
        #expect(hints.entries.first?.identifier != otherHints.entries.first?.identifier)
    }

    @Test func clearsLegacyRecordsAndRejectsLateBindingsAfterClear() throws {
        let dir = try tempDir()
        defer { try? FileManager.default.removeItem(at: dir) }
        let file = dir.appending(path: StickyPortStore.fileName)
        let legacy = #"{"version":1,"entries":{"/tmp/old":{"port":8411,"lane":"folders","lastUsed":1}}}"#
        try Data(legacy.utf8).write(to: file)
        let store = StickyPortStore(directory: dir)
        #expect(!FileManager.default.fileExists(atPath: file.path))
        let root = SessionRoot.folder(URL(filePath: "/tmp/old"))
        let port = store.preferredBasePort(for: root, lane: .folders)
        let bind = store.onBoundPort(for: root, lane: .folders)
        bind(port)
        let before = try Hints(at: file)
        store.clear()
        bind(port)
        #expect(!FileManager.default.fileExists(atPath: file.path))
        store.onBoundPort(for: root, lane: .folders)(port)
        let after = try Hints(at: file)
        #expect(before.entries.first?.identifier != after.entries.first?.identifier)
    }

    @Test func recordingOffPurgesOldHintsAndNeverWritesNewOnes() throws {
        let dir = try tempDir()
        defer { try? FileManager.default.removeItem(at: dir) }
        let file = dir.appending(path: StickyPortStore.fileName)
        let root = SessionRoot.folder(URL(filePath: "/tmp/private"))
        for value in ["0", " False ", "NO", "off"] {
            let before = StickyPortStore(directory: dir)
            let port = before.preferredBasePort(for: root, lane: .folders)
            before.recordBoundPort(port, for: root, lane: .folders)
            #expect(FileManager.default.fileExists(atPath: file.path))

            let off = StickyPortStore(directory: dir, inherited: [RecentTargets.recordVariable: value])
            #expect(!FileManager.default.fileExists(atPath: file.path))
            let preferred = off.preferredBasePort(for: root, lane: .folders)
            off.onBoundPort(for: root, lane: .folders)(preferred)
            #expect(!FileManager.default.fileExists(atPath: file.path))
        }
    }

    @Test func onlySuccessfulBindsRenewTheThirtyDayExpiry() throws {
        let dir = try tempDir()
        defer { try? FileManager.default.removeItem(at: dir) }
        let file = dir.appending(path: StickyPortStore.fileName)
        let root = SessionRoot.folder(URL(filePath: "/tmp/expiry"))
        var tick: TimeInterval = 1000
        let store = StickyPortStore(directory: dir, now: { tick })
        let port = store.preferredBasePort(for: root, lane: .folders)
        store.recordBoundPort(port, for: root, lane: .folders)
        tick += StickyPortStore.maxAge - 1
        store.recordBoundPort(port, for: root, lane: .folders)
        tick += StickyPortStore.maxAge - 1
        let reopened = StickyPortStore(directory: dir, now: { tick })
        #expect(reopened.preferredBasePort(for: root, lane: .folders) == port)
        #expect(FileManager.default.fileExists(atPath: file.path))
        tick += 1
        _ = StickyPortStore(directory: dir, now: { tick })
        #expect(!FileManager.default.fileExists(atPath: file.path))
    }

    @Test func doesNotFollowLinksOrLoadOversizedHints() throws {
        let dir = try tempDir()
        defer { try? FileManager.default.removeItem(at: dir) }
        let file = dir.appending(path: StickyPortStore.fileName)
        let other = dir.appending(path: "other")
        try Data("untouched".utf8).write(to: other)
        try FileManager.default.createSymbolicLink(at: file, withDestinationURL: other)
        _ = StickyPortStore(directory: dir)
        #expect(!FileManager.default.fileExists(atPath: file.path))
        #expect(try String(contentsOf: other, encoding: .utf8) == "untouched")

        try Data(repeating: 32, count: 17 * 1024).write(to: file)
        _ = StickyPortStore(directory: dir)
        #expect(!FileManager.default.fileExists(atPath: file.path))
    }

    @Test func recoversCleanlyFromCorruptedOrUnknownVersionStoreFiles() throws {
        let dir = try tempDir()
        defer { try? FileManager.default.removeItem(at: dir) }

        let file = dir.appendingPathComponent("sticky-ports.json")
        let root = SessionRoot.folder(URL(filePath: "/tmp/corrupt-recovery", directoryHint: .isDirectory))
        let folderRange = try #require(StickyPortStore.stickyRange(for: .folders))

        // Malformed JSON falls back cleanly without throwing or crashing.
        try Data("{not valid json".utf8).write(to: file)
        let store1 = StickyPortStore(directory: dir)
        let port1 = store1.preferredBasePort(for: root, lane: .folders)
        #expect(folderRange.contains(port1))

        // Unknown future schema version is ignored rather than trusting incompatible entries.
        try Data(#"{"version":999,"entries":{"/tmp/corrupt-recovery":{"port":8411,"lane":"folders","lastUsed":1}}}"#.utf8)
            .write(to: file)
        let store2 = StickyPortStore(directory: dir)
        let port2 = store2.preferredBasePort(for: root, lane: .folders)
        #expect(folderRange.contains(port2))
    }
}
