import CryptoKit
import Darwin
import Foundation

/// A port hint for a warm WebKit cache across launches. A root can lose its port to
/// another server, so a port never identifies a root or its pages.
public final class StickyPortStore {
    public static let stickySlotCount = 16
    static let fileName = "sticky-ports.json"
    static let maxAge: TimeInterval = 30 * 24 * 60 * 60

    private struct Entry: Codable {
        let identifier: Data
        let port: Int
        let boundAt: TimeInterval
    }

    private struct StoreFile: Codable {
        var version = 2
        var salt = UUID()
        var entries: [Entry] = []

        func identifier(for root: SessionRoot) -> Data {
            Data(SHA256.hash(data: Data((salt.uuidString + root.key).utf8)))
        }
    }

    private let fileURL: URL?
    private let now: () -> TimeInterval
    private var store = StoreFile()
    private var generation = UUID()

    public init(
        directory: URL? = nil, inherited: [String: String] = [:],
        now: @escaping () -> TimeInterval = { Date().timeIntervalSinceReferenceDate }
    ) {
        self.now = now
        let url = directory?.appending(path: Self.fileName)
        let setting = inherited[RecentTargets.recordVariable]?.trimmingCharacters(in: .whitespacesAndNewlines).lowercased()
        // Match metab's recent recording switch. Purge even when there is no folder
        // to restore. In particular v1 files contained literal paths and URLs.
        if let setting, ["0", "false", "no", "off"].contains(setting) {
            fileURL = nil
            if let url { unlink(url.path(percentEncoded: false)) }
            return
        }
        fileURL = url
        load()
    }

    /// The port range eligible for sticky assignments in `lane`, or `nil` for lanes that do
    /// not persist sticky ports (one-time cold clones).
    ///
    /// Every port `p` in `stickyRange(for: lane)` has its full `metab serve` port walk
    /// `p ..< (p + CLIServeLaunch.portSearchCount)` strictly disjoint from `8443`, every
    /// default `LaunchLane.ports` range, and every walk starting from any other lane's
    /// sticky range.
    public static func stickyRange(for lane: LaunchLane) -> Range<Int>? {
        let walk = CLIServeLaunch.portSearchCount
        let foldersBase = CLIServeLaunch.cloningRepositoryBasePort + walk
        let repositoriesBase = foldersBase + stickySlotCount + walk
        switch lane {
        case .folders:
            return foldersBase..<(foldersBase + stickySlotCount)
        case .repositories:
            return repositoriesBase..<(repositoriesBase + stickySlotCount)
        case .cloningRepositories:
            return nil
        }
    }

    /// Choosing a candidate never records a visit. Prefer unclaimed slots, then
    /// the least recently bound slot whose server is no longer running.
    public func preferredBasePort(for root: SessionRoot, lane: LaunchLane, excluding inUsePorts: Set<Int> = []) -> Int {
        guard let range = Self.stickyRange(for: lane) else { return lane.basePort }
        expire()
        let identifier = store.identifier(for: root)
        let available = range.filter { !inUsePorts.contains($0) }
        let candidates = store.entries.filter { available.contains($0.port) }
        if let match = candidates.first(where: { $0.identifier == identifier }) { return match.port }
        let free = available.filter { port in !candidates.contains { $0.port == port } }
        if !free.isEmpty { return free[Int(identifier[0]) % free.count] }
        return candidates.min { $0.boundAt < $1.boundAt }?.port ?? range.lowerBound
    }

    /// Clearing recent items also invalidates callbacks from launches already
    /// queued and retries of servers opened before the clear.
    public func onBoundPort(for root: SessionRoot, lane: LaunchLane) -> (Int) -> Void {
        { [weak self, generation] port in
            guard let self, self.generation == generation else { return }
            self.recordBoundPort(port, for: root, lane: lane)
        }
    }

    func recordBoundPort(_ port: Int, for root: SessionRoot, lane: LaunchLane) {
        guard let range = Self.stickyRange(for: lane), range.contains(port) else { return }
        expire()
        let identifier = store.identifier(for: root)
        store.entries.removeAll { $0.identifier == identifier || $0.port == port }
        store.entries.append(Entry(identifier: identifier, port: port, boundAt: now()))
        save()
    }

    public func clear() {
        generation = UUID()
        store = StoreFile()
        if let fileURL { unlink(fileURL.path(percentEncoded: false)) }
    }

    private func load() {
        guard let fileURL else { return }
        do {
            guard let data = try SessionStore.readFile(fileURL, limit: 16 * 1024) else { return }
            let loaded = try JSONDecoder().decode(StoreFile.self, from: data)
            guard loaded.version == 2,
                  loaded.entries.count <= 2 * Self.stickySlotCount,
                  Set(loaded.entries.map(\.port)).count == loaded.entries.count,
                  loaded.entries.allSatisfy({ entry in
                      entry.identifier.count == SHA256.Digest.byteCount &&
                          LaunchLane.allCases.contains { Self.stickyRange(for: $0)?.contains(entry.port) == true }
                  })
            else { return clear() }
            store = loaded
            expire()
        } catch {
            // This file is only a hint. Discard untrusted or pre-upgrade state.
            clear()
        }
    }

    private func expire() {
        let cutoff = now()
        let count = store.entries.count
        store.entries.removeAll { $0.boundAt > cutoff || cutoff - $0.boundAt >= Self.maxAge }
        if store.entries.count != count { save() }
    }

    private func save() {
        guard let fileURL else { return }
        if store.entries.isEmpty {
            unlink(fileURL.path(percentEncoded: false))
        } else if let data = try? JSONEncoder().encode(store) {
            try? SessionStore.writeFile(data, to: fileURL)
        }
    }
}
