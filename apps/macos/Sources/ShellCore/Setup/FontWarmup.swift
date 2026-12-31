import Foundation

/// Only unmodified bundled fontsets may download automatically. Custom sources need
/// an explicit pull, and browsing uses fallback fonts if the warmup cannot run.
public nonisolated enum FontWarmup {
    public static let arguments = ["font", "pull", "--all", "--builtins-only"]
    public static let timeout = Duration.seconds(60)

    /// Wait for a usable network path. A manual offline request takes precedence
    /// over any connectivity hint, including a return to Wi-Fi or a wake from sleep.
    public static func spec(
        setup: RuntimeSetup, inherited: [String: String], network: NetworkSnapshot?
    ) -> LaunchSpec? {
        guard let network, network.isSatisfied, !network.isConstrained else { return nil }
        let offline = inherited[ChildEnvironment.offlineVariable]?
            .trimmingCharacters(in: .whitespacesAndNewlines).lowercased() ?? ""
        guard !["1", "true", "yes", "on"].contains(offline) else { return nil }
        return LaunchSpec(
            executable: setup.runtime.executable,
            arguments: arguments,
            environment: ChildEnvironment.build(
                inherited: inherited, toolDirectories: setup.tools.directories
            )
        )
    }
}
