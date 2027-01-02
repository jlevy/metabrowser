import Foundation

/// The plugin backends discovered for a served folder and their trust status in
/// `backends.toml`, reported by `metab backends list --root <root> --json`.
public nonisolated struct BackendInventory: Decodable, Equatable, Sendable {
    public struct Backend: Decodable, Equatable, Sendable, Identifiable {
        public var id: String
        public var name: String
        public var description: String
        public var source: String
        public var execCwd: String
        public var servedRoot: String
        public var launchDigest: String
        public var status: String
        public var error: String?
        public var inheritedFromPrimary: Bool
        public var trustStatus: String
        public var approvedDigest: String?
        public var decision: String?

        /// True only when `backends.toml` approves this backend's current `launch_digest`.
        public var isApproved: Bool { trustStatus == "approved" }

        /// True when the backend awaits operator review or its launch command changed.
        public var needsApproval: Bool {
            trustStatus == "unapproved" || trustStatus == "digest_changed"
        }

        enum CodingKeys: String, CodingKey {
            case id = "id"
            case name = "name"
            case description = "description"
            case source = "source"
            case execCwd = "exec_cwd"
            case servedRoot = "served_root"
            case launchDigest = "launch_digest"
            case status = "status"
            case error = "error"
            case inheritedFromPrimary = "inherited_from_primary"
            case trustStatus = "trust_status"
            case approvedDigest = "approved_digest"
            case decision = "decision"
        }
    }

    public var root: String
    public var primaryCheckout: String
    public var isLinkedWorktree: Bool
    public var backends: [Backend]
    public var count: Int

    enum CodingKeys: String, CodingKey {
        case root = "root"
        case primaryCheckout = "primary_checkout"
        case isLinkedWorktree = "is_linked_worktree"
        case backends = "backends"
        case count = "count"
    }

    public enum Answer: Equatable, Sendable {
        case inventory(BackendInventory)
        case unavailable(String)
    }

    public static let timeout = Duration.seconds(20)

    public static func arguments(root: String) -> [String] {
        ["backends", "list", "--root", root, "--json"]
    }

    /// Use the same executable and environment as a folder server.
    public static func spec(
        setup: RuntimeSetup, root: String, inherited: [String: String]
    ) -> LaunchSpec {
        LaunchSpec(
            executable: setup.runtime.executable,
            arguments: arguments(root: root),
            environment: ChildEnvironment.build(
                inherited: inherited, toolDirectories: setup.tools.directories))
    }

    public static func answer(_ result: CommandResult) -> Answer {
        if let launchError = result.launchError {
            return .unavailable("Could not run metab: \(launchError)")
        }
        if result.timedOut {
            return .unavailable("Backend discovery timed out.")
        }
        switch JSONAnswer.object(in: result.output) {
        case .success(let data):
            if let inventory = try? JSONDecoder().decode(Self.self, from: data) {
                return .inventory(inventory)
            }
            return .unavailable("metab returned a backend list this app cannot read.")
        case .failure(let problem):
            return .unavailable("Could not read the backend list: \(problem.description).")
        }
    }
}
