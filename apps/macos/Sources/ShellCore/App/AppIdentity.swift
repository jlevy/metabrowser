import Foundation

/// Which build of the app is running, read from its bundle's property list.
///
/// Both variants are named Metabrowser. Their bundle identifiers differ, which keeps
/// their user defaults, recent folders, privacy grants, and LaunchServices records apart.
/// Their logs and saved session go to folders named for the app, which both share, and
/// the variant the build stamps says in the About box which build this is (see
/// README.md, Variants).
public nonisolated struct AppIdentity: Equatable, Sendable {
    public enum Variant: String, Equatable, Sendable {
        case dev
        case release
    }

    /// The property-list keys `scripts/build-app.sh` writes.
    public static let variantKey = "MetabrowserBuildVariant"
    public static let commitKey = "MetabrowserSourceCommit"

    /// How much of a commit ID a line shows: seven characters, as GitHub shows them
    /// (docs/design-system.md, "Short Commit IDs"). The package's copy is
    /// `SHORT_COMMIT_CHARS` in src/metabrowser/commit_ids.py, and
    /// tests/test_short_commit.py holds the two equal.
    public static let shortCommitChars = 7

    /// *commit* as a line names it: its first `shortCommitChars` characters, cut from the
    /// full ID the build records, with the build's `-dirty` mark kept.
    public static func shortCommit(_ commit: String) -> String {
        let dirty = "-dirty"
        if commit.hasSuffix(dirty) { return shortCommit(String(commit.dropLast(dirty.count))) + dirty }
        return String(commit.prefix(shortCommitChars))
    }

    public var name: String
    public var bundleIdentifier: String
    public var variant: Variant
    /// `CFBundleShortVersionString`, or nil outside a bundle.
    public var version: String?
    /// `CFBundleVersion`: the commit count of the build.
    public var build: String?
    /// The commit the build came from, its full ID, with `-dirty` if `apps/macos` had
    /// changes. A line shows it cut short (`shortCommit`).
    public var commit: String?

    /// Anything but the release variant counts as a development build: an unbundled run
    /// (the debug executable) has no property list, and only the release path writes
    /// the release variant.
    public init(infoDictionary info: [String: Any]) {
        func string(_ key: String) -> String? {
            (info[key] as? String).flatMap { $0.isEmpty ? nil : $0 }
        }
        variant = string(Self.variantKey).flatMap(Variant.init(rawValue:)) ?? .dev
        name = string("CFBundleName") ?? "Metabrowser"
        bundleIdentifier = string("CFBundleIdentifier") ?? "io.github.jlevy.metabrowser.dev"
        version = string("CFBundleShortVersionString")
        build = string("CFBundleVersion")
        commit = string(Self.commitKey)
    }

    /// This process's bundle.
    public static var current: AppIdentity { AppIdentity(infoDictionary: Bundle.main.infoDictionary ?? [:]) }

    /// "Development build · 0.1.0 (2466) · abc1234", or "Release · …": single-line summary
    /// for diagnostic reports.
    public var buildLine: String {
        let kind = variant == .release ? "Release" : "Development build"
        guard let version else { return "\(kind) · unbundled" }
        let numbered = build.map { "\(version) (\($0))" } ?? version
        return ([kind, numbered] + [commit.map(Self.shortCommit)].compactMap(\.self)).joined(separator: " · ")
    }

    /// The version string for AppKit's standard About panel (`.applicationVersion`):
    /// `"0.1.0-dev"` for development builds, `"0.1.0"` for releases, or `"dev"`/`"release"`
    /// when unbundled.
    public var aboutApplicationVersion: String {
        guard let version else { return variant == .release ? "release" : "dev" }
        return variant == .release ? version : "\(version)-dev"
    }

    /// The parenthesized build detail for AppKit's standard About panel (`.version`):
    /// `"2466 · abc1234"` (with `-dirty` preserved), omitting whichever part is absent,
    /// or `"unbundled"` when unbundled.
    public var aboutBuildVersion: String {
        let short = commit.map(Self.shortCommit)
        guard version != nil else {
            return (["unbundled"] + [short].compactMap(\.self)).joined(separator: " · ")
        }
        return [build, short].compactMap(\.self).joined(separator: " · ")
    }

    /// Single-line backend version summary for the About panel (`"metab CLI v0.19.0"`),
    /// or `nil` when no verified `metab` CLI backend is connected.
    public static func aboutCLIVersionLine(metabVersion: String?) -> String? {
        guard let raw = metabVersion?.trimmingCharacters(in: .whitespacesAndNewlines), !raw.isEmpty else {
            return nil
        }
        let normalized = (raw.hasPrefix("v") || raw.hasPrefix("V")) ? String(raw.dropFirst()) : raw
        guard !normalized.isEmpty else { return nil }
        return "metab CLI v\(normalized)"
    }

    /// `~/Library/Logs/Metabrowser/`, named for the app, for either variant; Console.app
    /// lists it under Log Reports. Copies running at once, a development build and a
    /// release among them, keep their servers' logs apart in it (`ServerLogLease`).
    public func logsDirectory(home: URL = URL(filePath: NSHomeDirectory())) -> URL {
        home.appending(path: "Library/Logs/\(name)", directoryHint: .isDirectory)
    }

    /// `~/.cache/metabrowser/`, the repository cache directory (`application_cache` in
    /// `metabrowser.home`, `DEFAULT_CACHE_NAME = ".cache/metabrowser"`). Because
    /// `ChildEnvironment` passes `HOME` through and strips cache-directory overrides,
    /// every `metab` server the app starts resolves `Path.home() / ".cache/metabrowser"`.
    public func cacheDirectory(
        home: URL? = nil,
        environment: [String: String] = ProcessInfo.processInfo.environment
    ) -> URL {
        let base = home
            ?? environment["HOME"].flatMap { $0.isEmpty ? nil : URL(filePath: $0, directoryHint: .isDirectory) }
            ?? URL(filePath: NSHomeDirectory(), directoryHint: .isDirectory)
        return base.appending(path: ".cache/metabrowser", directoryHint: .isDirectory)
    }

    /// `~/Library/Application Support/Metabrowser/`, named for the app rather than the
    /// bundle identifier, for either variant, so a development build and a release
    /// restore the same windows (`SessionStore`). Settings stay apart, in the user
    /// defaults the bundle identifier names, and so do the recent folders macOS keeps for
    /// it. A copy with another name, such as the setup check's, keeps its own.
    public func supportDirectory(home: URL = URL(filePath: NSHomeDirectory())) -> URL {
        home.appending(path: "Library/Application Support/\(name)", directoryHint: .isDirectory)
    }
}
