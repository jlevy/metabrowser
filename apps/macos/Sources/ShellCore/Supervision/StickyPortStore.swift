import Foundation

/// Persists a deterministic sticky loopback port per `SessionRoot.key` within the lower
/// half of each `LaunchLane`'s port range so reopening a folder or cached repository keeps
/// the same `http://127.0.0.1:<port>` origin across launches.
///
/// Keeping the origin stable preserves WebKit's origin-keyed `localStorage` and HTTP disk
/// cache across relaunches even when windows open in a different order. Staying within the
/// lower `stickySlotCount` slots (`lane.basePort ..< lane.basePort + 16`) leaves headroom
/// inside `CLIServeLaunch.portSearchCount` (`32`) and keeps folder walks away from `8443`
/// without altering any pinned constant in `CLIServeLaunch`.
public final class StickyPortStore {
    /// Number of sticky port slots allocated at the start of each lane's range.
    public static let stickySlotCount = 16
    /// Maximum number of persisted root-to-port mappings retained on disk (LRU by `lastUsed`).
    public static let maxEntries = 256
    private static let fileName = "sticky-ports.json"

    private struct Entry: Codable, Equatable {
        var port: Int
        var lane: String
        var lastUsed: TimeInterval
    }

    private struct StoreFile: Codable {
        var version: Int
        var entries: [String: Entry]
    }

    private let fileURL: URL?
    private let now: () -> TimeInterval
    private var entries: [String: Entry] = [:]

    public init(directory: URL? = nil, now: @escaping () -> TimeInterval = { Date().timeIntervalSinceReferenceDate }) {
        self.fileURL = directory?.appendingPathComponent(Self.fileName, isDirectory: false)
        self.now = now
        load()
    }

    /// The port range eligible for sticky assignments in `lane`, or `nil` for lanes that do
    /// not persist sticky ports (one-time cold clones).
    public static func stickyRange(for lane: LaunchLane) -> Range<Int>? {
        switch lane {
        case .folders, .repositories:
            lane.basePort..<(lane.basePort + min(stickySlotCount, CLIServeLaunch.portSearchCount))
        case .cloningRepositories:
            nil
        }
    }

    private static func laneID(for lane: LaunchLane) -> String {
        switch lane {
        case .folders: "folders"
        case .repositories: "repositories"
        case .cloningRepositories: "cloningRepositories"
        }
    }

    /// Returns the preferred starting port for `root` in `lane`, avoiding ports already held
    /// by other running sessions (`inUsePorts`).
    public func preferredBasePort(for root: SessionRoot, lane: LaunchLane, excluding inUsePorts: Set<Int> = []) -> Int {
        guard let range = Self.stickyRange(for: lane) else {
            return lane.basePort
        }
        let key = root.key
        let laneName = Self.laneID(for: lane)
        if var existing = entries[key], existing.lane == laneName, range.contains(existing.port),
           !inUsePorts.contains(existing.port)
        {
            existing.lastUsed = now()
            entries[key] = existing
            save()
            return existing.port
        }

        let claimedByOthers = Set(
            entries
                .filter { $0.key != key && $0.value.lane == laneName }
                .map(\.value.port))
        let count = range.count
        let startOffset = Int(Self.fnv1a64(key) % UInt64(count))

        // Prefer an unclaimed, unused slot first; fall back to any unused slot in the range.
        let chosen: Int =
            (0..<count).lazy
                .map { range.lowerBound + ((startOffset + $0) % count) }
                .first { !inUsePorts.contains($0) && !claimedByOthers.contains($0) }
            ?? (0..<count).lazy
                .map { range.lowerBound + ((startOffset + $0) % count) }
                .first { !inUsePorts.contains($0) }
            ?? (range.lowerBound + startOffset)

        entries[key] = Entry(port: chosen, lane: laneName, lastUsed: now())
        trimIfNeeded()
        save()
        return chosen
    }

    /// Records the port `metab` actually bound for `root` when it falls inside `lane`'s
    /// sticky range, so future launches start directly on that port.
    public func recordBoundPort(_ port: Int, for root: SessionRoot, lane: LaunchLane) {
        guard let range = Self.stickyRange(for: lane), range.contains(port) else { return }
        let key = root.key
        let laneName = Self.laneID(for: lane)
        let current = entries[key]
        if current?.port == port && current?.lane == laneName {
            entries[key]?.lastUsed = now()
            return
        }
        entries[key] = Entry(port: port, lane: laneName, lastUsed: now())
        trimIfNeeded()
        save()
    }

    /// Deterministic 64-bit FNV-1a hash so the same root key hashes identically across launches
    /// (unlike `Swift.Hasher`, which is randomly seeded per process).
    public static func fnv1a64(_ text: String) -> UInt64 {
        var hash: UInt64 = 0xcbf29ce484222325
        for byte in text.utf8 {
            hash ^= UInt64(byte)
            hash &*= 0x100000001b3
        }
        return hash
    }

    private func trimIfNeeded() {
        guard entries.count > Self.maxEntries else { return }
        let ordered = entries.sorted { $0.value.lastUsed > $1.value.lastUsed }
        entries = Dictionary(uniqueKeysWithValues: ordered.prefix(Self.maxEntries).map { ($0.key, $0.value) })
    }

    private func load() {
        guard let fileURL, let data = try? Data(contentsOf: fileURL),
              let decoded = try? JSONDecoder().decode(StoreFile.self, from: data),
              decoded.version == 1
        else { return }
        entries = decoded.entries
    }

    private func save() {
        guard let fileURL else { return }
        let directory = fileURL.deletingLastPathComponent()
        try? FileManager.default.createDirectory(at: directory, withIntermediateDirectories: true)
        let payload = StoreFile(version: 1, entries: entries)
        guard let data = try? JSONEncoder().encode(payload) else { return }
        try? data.write(to: fileURL, options: .atomic)
    }
}
