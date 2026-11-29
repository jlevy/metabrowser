import Foundation

/// A `metab` version as `metab --version` prints it, in the normalized PEP 440 forms
/// this project's builds produce: a release (`0.12.0`), then optionally a pre-release
/// (`rc1`), a post-release (`.post2`), a development build (`.dev214`), and a local
/// label (`+8b0603f7`). A checkout prints a description after the version, such as
/// `(+214 commits, 8b0603f78)`, which is not part of it.
public nonisolated struct MetabVersion: Equatable, Sendable, CustomStringConvertible {
    /// The release segments: `[0, 12, 1]` for `0.12.1.dev214`.
    public let release: [Int]
    /// The version alone, without the description after it.
    public let text: String

    public init?(_ printed: String) {
        let text = String(printed.prefix { !$0.isWhitespace })
        guard let match = text.wholeMatch(of: Self.pattern) else { return nil }
        var release: [Int] = []
        for segment in match.output.1.split(separator: ".") {
            guard let number = Int(segment) else { return nil }
            release.append(number)
        }
        self.release = release
        self.text = text
    }

    public var description: String { text }

    /// Whether the release segments are `minimum`'s or later, missing segments counting
    /// as zero. Pre-release, post-release, and development parts are not compared.
    public func hasRelease(atLeast minimum: [Int]) -> Bool {
        for index in 0..<max(release.count, minimum.count) {
            let mine = index < release.count ? release[index] : 0
            let theirs = index < minimum.count ? minimum[index] : 0
            if mine != theirs { return mine > theirs }
        }
        return true
    }

    nonisolated(unsafe) private static let pattern =
        #/([0-9]+(?:\.[0-9]+)*)(?:(?:a|b|rc)[0-9]+)?(?:\.post[0-9]+)?(?:\.dev[0-9]+)?(?:\+[a-z0-9]+(?:\.[a-z0-9]+)*)?/#
}

/// The oldest `metab` this app runs, and what it tells a user whose `metab` is older.
///
/// A CLI install updates independently of the app, so this is the app's side of a
/// versioned boundary: below the minimum the app starts no server and shows
/// the requirement. The host-protocol version replaces it once host mode exists.
///
/// The contract is at the minor release: `minimumRelease` is always `X.Y.0`, at most the
/// next minor release after the latest one, and `isReleased` stays false until it is on
/// PyPI. "Choosing a Version" in `docs/publishing.md` has the rule and its reason, and
/// `tests/test_macos_app_pins.py` checks it.
public nonisolated enum MetabRequirement {
    /// The first native release needs the file-opening contract in `metab-contract.toml`:
    /// the PDF view marks Open links for the app, and `/raw` supplies the media type used
    /// to name a downloaded copy. The 0.13 series already has the identity and source-link
    /// routes and the launch flags below.
    public static let minimumRelease = [0, 14, 0]

    /// The flags a `metab` must take that its number cannot show (`flagShortfall`), oldest
    /// first: `RuntimeDiscovery.validate` passes them all with `--version`. `--exit-on-eof`
    /// ends a server with the app, `--present` resolves a GitHub link, and `--recent` lists
    /// the recent targets.
    public static let requiredFlags = [CLIServeLaunch.exitOnEOF, PresentDryRun.flag, RecentTargets.listFlag]

    public static var minimum: String { minimumRelease.map(String.init).joined(separator: ".") }

    /// Whether `minimum` is on PyPI, so that uv can install a `metab` this app runs. Until
    /// it is, setup reports that the required version is pending on PyPI.
    /// Set it with the release that publishes `minimum`, and
    /// back to false whenever `minimumRelease` is raised to an unpublished release.
    public static let isReleased = false

    /// A pre-release or development build of the minimum counts as the minimum. A source
    /// checkout reports the next release with `.devN`, which PEP 440 orders before that
    /// release. Discovery also probes the candidate with `requiredFlags`, since a development
    /// version by itself cannot establish which flags the checkout accepts.
    public static func accepts(_ version: MetabVersion) -> Bool {
        version.hasRelease(atLeast: minimumRelease)
    }

    /// What a `metab` that `RuntimeDiscovery.validate` found too old lacks when its number
    /// meets the minimum: "built before --recent". Nil when its number is below the
    /// minimum, which then says why. `validate` finds a build that meets the number too old
    /// only when it rejects one of `requiredFlags` as an unknown option
    /// (`RuntimeDiscovery.rejectsServeFlag`), and a build without any of them was built
    /// before the newest, so the screens that name one say that, rather than compare its
    /// number with a minimum it meets.
    public static func flagShortfall(_ version: String) -> String? {
        guard let parsed = MetabVersion(version), accepts(parsed), let newest = requiredFlags.last else { return nil }
        return "built before \(newest)"
    }

}
