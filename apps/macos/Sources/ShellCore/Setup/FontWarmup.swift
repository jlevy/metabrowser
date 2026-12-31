import Foundation

/// Warms Metabrowser's local font cache (`metab font pull --all`) in the background once
/// a compatible runtime is adopted so curated fontsets (`kpress`, `public`, `hanken`,
/// `hyperlegible`, `noto`, `plex`) stay offline-ready.
/// Failures (offline, older `metab`, or timeout) are silent: browsing continues cleanly
/// on fallback fonts.
public nonisolated enum FontWarmup {
    public static let arguments = ["font", "pull", "--all"]
    public static let timeout = Duration.seconds(60)

    /// Uses the same executable and environment as a new folder server.
    public static func spec(setup: RuntimeSetup, inherited: [String: String]) -> LaunchSpec {
        LaunchSpec(
            executable: setup.runtime.executable,
            arguments: arguments,
            environment: ChildEnvironment.build(
                inherited: inherited, toolDirectories: setup.tools.directories
            )
        )
    }
}
