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

    /// The dotted release numbers alone (`"0.21.0"` for `"0.21.0.dev14+bca77e9"`), for
    /// reader-facing alerts where commit hashes and dev suffixes add noise.
    public var releaseText: String {
        release.map(String.init).joined(separator: ".")
    }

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

/// The `metab` requirement for this app build.
///
/// App release preparation selects the latest published CLI, including a patch release.
/// Below this recorded minimum the app starts no server and shows the upgrade requirement.
/// `isReleased` stays false while a required development version is pending on PyPI.
/// "Choosing a Version" in `docs/dev-publishing.md` describes the release process, and
/// `tests/test_macos_app_pins.py` checks the declared values.
public nonisolated enum MetabRequirement {
    public static let minimumRelease = [0, 23, 0]

    /// The root flags a `metab` must take that its version number cannot show
    /// (`flagShortfall`), oldest first: `RuntimeDiscovery.validate` passes
    /// `requiredProbeArguments` with `--version` (`probeArguments`), distinguishing
    /// post-redesign subcommand builds from pre-redesign `.devN` builds of the same minor version.
    public static let requiredFlags = [RuntimeDiscovery.colorFlag]

    /// The flag-and-value arguments `RuntimeDiscovery.probeArguments` passes before
    /// `--version`, matching `[[command]] version-probe` in `metab-contract.toml`.
    public static let requiredProbeArguments = [RuntimeDiscovery.colorFlag, "never"]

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
    /// meets the minimum: "incompatible development build". Nil when its number is below the
    /// minimum, which then says why. `validate` finds a build that meets the number too old
    /// only when it rejects one of `requiredFlags` as an unknown option
    /// (`RuntimeDiscovery.rejectsServeFlag`), so the screens that name one say that, rather
    /// than compare its number with a minimum it meets.
    public static func flagShortfall(_ version: String) -> String? {
        guard let parsed = MetabVersion(version), accepts(parsed), requiredFlags.last != nil else { return nil }
        return "incompatible development build"
    }

}
