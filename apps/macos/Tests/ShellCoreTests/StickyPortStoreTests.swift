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

    @Test func assignsDeterministicPortInsideLowerHalfOfLaneAndPersistsAcrossReload() throws {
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
        #expect(folderRange.upperBound <= 8443)
        #expect(!folderRange.overlaps(repoRange))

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

    @Test func evictsOldestEntriesWhenExceedingMaxEntries() throws {
        let dir = try tempDir()
        defer { try? FileManager.default.removeItem(at: dir) }

        var tick: TimeInterval = 1000
        let store = StickyPortStore(directory: dir, now: {
            tick += 1
            return tick
        })
        for i in 0..<(StickyPortStore.maxEntries + 10) {
            let root = SessionRoot.folder(URL(filePath: "/tmp/lru-folder-\(i)", directoryHint: .isDirectory))
            _ = store.preferredBasePort(for: root, lane: .folders)
        }
        let file = dir.appendingPathComponent("sticky-ports.json")
        let data = try Data(contentsOf: file)
        let json = try #require(JSONSerialization.jsonObject(with: data) as? [String: Any])
        let entries = try #require(json["entries"] as? [String: Any])
        #expect(entries.count == StickyPortStore.maxEntries)
        #expect(entries["/tmp/lru-folder-0"] == nil)
        #expect(entries["/tmp/lru-folder-\(StickyPortStore.maxEntries + 9)"] != nil)
    }
}
