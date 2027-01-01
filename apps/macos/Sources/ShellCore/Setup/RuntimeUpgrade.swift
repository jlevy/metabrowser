/// What the app offers when the `metab` it runs is updated under its servers.
///
/// Updating `metab` in Terminal replaces the environment running servers load from, so
/// offering a clean restart reloads open folders with the new release.
public nonisolated enum RuntimeUpgrade {
    /// The indices of `started` whose servers started from `current`'s executable at
    /// another version. Each entry is the runtime a folder's server last started from,
    /// nil for one that never started, such as a restored folder waiting to be brought forward,
    /// which is never outdated. With no accepted runtime nothing is. A server started
    /// from another `metab` is not outdated by this one; Restart Server moves it over. A
    /// checkout's description after the version names its working tree, which changes
    /// with every commit, so it is not compared.
    public static func outdated(_ started: [Runtime?], current: Runtime?) -> [Int] {
        guard let current else { return [] }
        return started.indices.filter {
            guard let runtime = started[$0] else { return false }
            return runtime.executable == current.executable && shortVersion(runtime) != shortVersion(current)
        }
    }

    /// The indices of `started` whose servers started from either a different executable
    /// or a different version than `current`, used for the inline Restart Open Folders
    /// control in Settings > CLI Setup after switching `metab`.
    public static func differing(_ started: [Runtime?], current: Runtime?) -> [Int] {
        guard let current else { return [] }
        return started.indices.filter {
            guard let runtime = started[$0] else { return false }
            return runtime.executable != current.executable || shortVersion(runtime) != shortVersion(current)
        }
    }

    public struct Prompt: Equatable, Sendable {
        public var title: String
        public var message: String
        public var primaryButton: String
        public var secondaryButton: String
    }

    public static func prompt(outdated: [Runtime], current: Runtime) -> Prompt {
        let new = releaseVersion(current)
        let count = outdated.count
        if count == 1 {
            return Prompt(
                title: "Restart open folder for metab \(new)?",
                message: "1 open folder is still running an earlier version of metab. Restarting reloads its page with \(new).",
                primaryButton: "Restart Folder",
                secondaryButton: "Later")
        }
        return Prompt(
            title: "Restart open folders for metab \(new)?",
            message: "\(count) open folders are still running an earlier version of metab. Restarting reloads their pages with \(new).",
            primaryButton: "Restart Folders",
            secondaryButton: "Later")
    }

    /// The release number alone (`0.21.0`), stripping `.devN+sha` for reader-facing alerts.
    public static func releaseVersion(_ runtime: Runtime) -> String {
        MetabVersion(runtime.version)?.releaseText ?? shortVersion(runtime)
    }

    /// The version alone, without a checkout's description.
    private static func shortVersion(_ runtime: Runtime) -> String {
        MetabVersion(runtime.version)?.text ?? runtime.version
    }
}
