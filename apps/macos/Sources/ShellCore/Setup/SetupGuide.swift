import Foundation

/// Reports why automatic discovery found no usable metab and where the app watches for it.
public nonisolated struct SetupGuide: Equatable, Sendable {
    public static let uvInstallCommand = "curl -LsSf https://astral.sh/uv/install.sh | sh"
    public static let uvHomebrewCommand = "brew install uv"
    public static let metabInstallCommand = "uv tool install metabrowser@latest"

    public var binDirectory: String
    public var home: String
    public var notices: [String]
    public var tried: [CandidateOutcome]
    public var minimumIsReleased: Bool
    public var situation: StartupSetupPrompt.Situation

    public init(
        tried: [CandidateOutcome], binDirectory: String, home: String,
        minimumIsReleased: Bool = MetabRequirement.isReleased, refusedUv: [UvRefusal] = []
    ) {
        self.binDirectory = binDirectory
        self.home = home
        self.tried = tried
        self.minimumIsReleased = minimumIsReleased
        self.situation = StartupSetupPrompt.classify(tried: tried, home: home)
        notices = tried.compactMap { outcome in
            let path = FolderIdentity.abbreviatingHome(outcome.path, home: home)
            switch outcome.result {
            case .tooOld(let version):
                let found = MetabVersion(version)?.text ?? version
                let reason = MetabRequirement.flagShortfall(version) ?? "the app needs \(MetabRequirement.minimum) or later"
                return "\(path) is metab \(found). It is incompatible: \(reason)."
            case .rejected(let reason):
                return "\(path) could not be used: \(reason)."
            case .untrusted(let reason):
                return "Automatic discovery skipped \(path): \(reason). Choose metab… if you trust this file."
            case .valid, .missing:
                return nil
            }
        }
        if !minimumIsReleased {
            notices.append("This preview needs metab \(MetabRequirement.minimum) or later. That version is pending on PyPI.")
        }
        notices += refusedUv.map { "Automatic discovery skipped \($0.path): \($0.reason)." }
    }

    /// Tailored heading for Settings → CLI Setup based on what automatic discovery found.
    public var heading: String {
        switch situation {
        case .missing:
            "Install the metab CLI"
        case .outdated:
            "Update metab to \(MetabRequirement.minimum) or later"
        case .unavailable:
            "Choose or install metab \(MetabRequirement.minimum) or later"
        }
    }

    /// Whether discovery saw a rejected candidate that may indicate a newer `metab` CLI
    /// requiring an updated Metabrowser macOS app from GitHub Releases.
    public var suggestsAppUpdate: Bool {
        if case .unavailable(_, let suggestAppUpdate) = situation { return suggestAppUpdate }
        return false
    }

    /// Self-contained setup instructions suitable for pasting into a coding agent.
    public func agentInstructions(app: AppIdentity) -> String {
        Self.agentInstructions(
            app: app, currentSetup: nil, tried: tried, binDirectory: binDirectory, home: home,
            minimumIsReleased: minimumIsReleased)
    }

    /// Formats self-contained, control-character-safe setup or upgrade instructions for a
    /// coding agent, usable both when no runtime is selected and from the healthy CLI Setup
    /// upgrade disclosure.
    public static func agentInstructions(
        app: AppIdentity,
        currentSetup: RuntimeSetup?,
        tried: [CandidateOutcome],
        binDirectory: String,
        home: String,
        minimumIsReleased: Bool = MetabRequirement.isReleased
    ) -> String {
        let appName = DoctorRun.display(app.name)
        let appVersion = DoctorRun.display(app.aboutApplicationVersion)
        let minimum = MetabRequirement.minimum
        let watchDir = sanitizedPath(binDirectory, home: home)

        var lines: [String] = [
            "Install or upgrade the Metabrowser CLI (`metab`) for the \(appName) macOS app (\(appVersion)), which requires `metab` \(minimum) or later.",
            "",
        ]

        if let setup = currentSetup {
            let version = DoctorRun.display(setup.runtime.version)
            let path = sanitizedPath(setup.runtime.executable, home: home)
            let source = DoctorRun.display(setup.runtime.source.label)
            lines.append(
                "Current status: \(appName) is currently using `metab` \(version) at `\(path)` (found: \(source))."
            )
        } else {
            let situation = StartupSetupPrompt.classify(tried: tried, home: home)
            switch situation {
            case .missing:
                lines.append("Current status: No usable `metab` CLI was found by automatic discovery.")
            case .outdated(let foundVersion, let path, let shortfall):
                if let shortfall {
                    lines.append(
                        "Current status: Found incompatible `metab` \(foundVersion) at `\(path)` (\(DoctorRun.display(shortfall)); app requires \(minimum) or later)."
                    )
                } else {
                    lines.append(
                        "Current status: Found outdated `metab` \(foundVersion) at `\(path)` (app requires \(minimum) or later)."
                    )
                }
            case .unavailable(let summary, _):
                lines.append("Current status: \(summary)")
            }

            let extraNotes = secondaryDiscoveryNotes(tried: tried, primary: situation, home: home)
            for note in extraNotes {
                lines.append("- \(note)")
            }
        }

        lines += [
            "",
            "1. Check whether `uv` is installed with `command -v uv`.",
            "   If `uv` is missing, install it following \(ProjectLinks.uvInstallation.absoluteString):",
            "   - Standalone installer: `\(uvInstallCommand)`",
            "   - Or with Homebrew: `\(uvHomebrewCommand)` (then run `uv tool update-shell` once and open a new shell so `~/.local/bin` is on `PATH`).",
            "",
        ]

        if minimumIsReleased {
            lines += [
                "2. Install or upgrade the Metabrowser CLI:",
                "   `\(metabInstallCommand)`",
                "",
            ]
        } else {
            lines += [
                "2. Note: `metab` \(minimum) is pending on PyPI, so `\(metabInstallCommand)` may not install a compatible release yet.",
                "   To run an unreleased build from a local source checkout, install the checkout environment and select its `.venv/bin/metab` via Choose metab… in \(appName) → Settings → CLI Setup.",
                "   Once `metab` \(minimum) is published on PyPI, run:",
                "   `\(metabInstallCommand)`",
                "",
            ]
        }

        lines += [
            "3. Verify the installation:",
            "   - `metab --version` (confirm it reports >= \(minimum))",
            "   - `metab doctor`",
            "",
            "4. Click **Refresh** in **\(appName) → Settings → CLI Setup** (the app also watches `\(watchDir)` automatically).",
        ]

        if currentSetup == nil, hasRejectedCandidate(tried) {
            lines += [
                "",
                "Note: If a newer `metab` CLI is already installed and failing validation against this app build, check \(ProjectLinks.releases.absoluteString) for a newer \(appName) macOS app release.",
            ]
        }

        lines += [
            "",
            "Setup guide: \(ProjectLinks.macosSetupGuide.absoluteString)",
            "Review local paths in these instructions before sharing them outside your machine.",
        ]

        return lines.joined(separator: "\n")
    }

    private static func sanitizedPath(_ path: String, home: String) -> String {
        DoctorRun.display(FolderIdentity.abbreviatingHome(path, home: home))
    }

    private static func hasRejectedCandidate(_ tried: [CandidateOutcome]) -> Bool {
        tried.contains {
            if case .rejected = $0.result { return true }
            return false
        }
    }

    private static func secondaryDiscoveryNotes(
        tried: [CandidateOutcome], primary: StartupSetupPrompt.Situation, home: String
    ) -> [String] {
        var skippedPrimary = false
        var notes: [String] = []
        for outcome in tried {
            let path = sanitizedPath(outcome.path, home: home)
            switch outcome.result {
            case .tooOld(let version):
                if !skippedPrimary, case .outdated = primary {
                    skippedPrimary = true
                    continue
                }
                let found = DoctorRun.display(MetabVersion(version)?.text ?? version)
                notes.append("Also found outdated `metab` \(found) at `\(path)`.")
            case .rejected(let reason):
                if !skippedPrimary, case .unavailable(_, true) = primary {
                    skippedPrimary = true
                    continue
                }
                notes.append("`\(path)` could not be used: \(DoctorRun.display(reason)).")
            case .untrusted(let reason):
                if !skippedPrimary, case .unavailable(_, false) = primary {
                    skippedPrimary = true
                    continue
                }
                notes.append(
                    "Automatic discovery skipped `\(path)`: \(DoctorRun.display(reason)) (use Choose metab… if you trust this file)."
                )
            case .valid, .missing:
                continue
            }
        }
        return notes
    }

    /// Where uv may be, in order: where its installer puts it (`XDG_BIN_HOME`, then
    /// `XDG_DATA_HOME/../bin`, then `~/.local/bin`), the Homebrew prefixes, and then the
    /// login shell's `PATH`, which reaches any other install the user's Terminal finds.
    /// The app runs only one that passes `ExecutableTrust`.
    public static func uvCandidates(home: String, environment: [String: String], loginPath: [String]?) -> [String] {
        var directories: [String] = []
        if let directory = environment["XDG_BIN_HOME"], directory.hasPrefix("/") { directories.append(directory) }
        if let data = environment["XDG_DATA_HOME"], data.hasPrefix("/") {
            directories.append((data as NSString).deletingLastPathComponent + "/bin")
        }
        directories.append(home + "/.local/bin")
        directories += RuntimeDiscovery.homebrewBins + (loginPath ?? [])
        var candidates: [String] = []
        for directory in directories where !candidates.contains(directory + "/uv") {
            candidates.append(directory + "/uv")
        }
        return candidates
    }
}

/// A uv the app found and would not run, and why (`ExecutableTrust`).
public nonisolated struct UvRefusal: Equatable, Sendable {
    public var path: String
    public var reason: String

    public init(path: String, reason: String) {
        self.path = path
        self.reason = reason
    }
}

/// Asks uv where `uv tool install` puts executables, which is where the app waits for
/// `metab`.
public nonisolated enum UvToolDirectory {
    public enum Answer: Equatable, Sendable {
        case directory(String)
        case failed(String)
    }

    static let timeout: Duration = .seconds(15)
    /// The variables uv's rule for the directory reads. The rest of the app's
    /// environment is left out, as it is for every child.
    static let locationVariables = ["UV_TOOL_BIN_DIR", "XDG_BIN_HOME", "XDG_DATA_HOME"]

    public static func spec(uv: String, home: String, inherited: [String: String]) -> LaunchSpec {
        var environment = ChildEnvironment.build(inherited: inherited, toolDirectories: [])
        for name in locationVariables {
            if let value = inherited[name] { environment[name] = value }
        }
        return LaunchSpec(
            executable: uv, arguments: ["tool", "dir", "--bin"], environment: environment, workingDirectory: home)
    }

    /// The last line uv printed, which must be an absolute path.
    public static func parse(_ result: CommandResult) -> Answer {
        if let error = result.launchError { return .failed("could not run uv: \(error)") }
        if result.timedOut { return .failed("uv tool dir --bin did not finish within \(timeout)") }
        let last = result.output.last(where: { !$0.trimmingCharacters(in: .whitespaces).isEmpty }) ?? "nothing"
        guard result.succeeded, last.hasPrefix("/") else { return .failed("uv tool dir --bin printed: \(last)") }
        return .directory(last)
    }

    public static func ask(uv: String, env: DiscoveryEnvironment) async -> Answer {
        parse(await env.run(spec(uv: uv, home: env.home, inherited: env.environment), timeout))
    }

    /// Where to watch for metab, and any problems locating its directory with uv.
    public struct Survey: Equatable, Sendable {
        /// The uv the app ran: the first found that the trust check passed.
        public var run: String?
        /// The uvs found before that one, which the app did not run, and why.
        public var refused: [UvRefusal]
        /// Where uv puts `metab`: its own answer, else uv's documented rule.
        public var binDirectory: String
        /// Why the uv that ran gave no answer, when it gave none.
        public var failure: String?
    }

    /// Finds uv among `candidates` and asks the first one `refusal` passes where it puts
    /// `metab`. A candidate refused is never run.
    public static func survey(
        _ candidates: [String], env: DiscoveryEnvironment, refusal: @Sendable (String) -> String?
    ) async -> Survey {
        var survey = Survey(
            run: nil, refused: [], binDirectory: RuntimeDiscovery.uvToolBinDirectory(env), failure: nil)
        for candidate in candidates where env.isExecutable(candidate) {
            if let reason = refusal(candidate) {
                survey.refused.append(UvRefusal(path: candidate, reason: reason))
                continue
            }
            survey.run = candidate
            break
        }
        if let uv = survey.run {
            switch await ask(uv: uv, env: env) {
            case .directory(let directory): survey.binDirectory = directory
            case .failed(let reason): survey.failure = reason
            }
        }
        return survey
    }
}
