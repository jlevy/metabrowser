import Foundation

/// Reports why automatic discovery found no usable metab and where the app watches for it.
public nonisolated struct SetupGuide: Equatable, Sendable {
    public static let uvInstallCommand = "curl -LsSf https://astral.sh/uv/install.sh | sh"
    public static let metabInstallCommand = "uv tool install --python 3.14+gil 'metabrowser[yaml-accelerator]@latest'"
    public static let ghInstallCommand = "brew install gh"
    public static let ghUpgradeCommand = "brew upgrade gh"
    public static let ghLoginCommand = "gh auth login --hostname github.com"
    public static let ghRefreshScopeCommand = "gh auth refresh --hostname github.com --scopes repo"
    public static let skillInstallCommand = "metab skill install --global"

    public var binDirectory: String
    public var home: String
    public var notices: [String]
    public var tried: [CandidateOutcome]
    public var minimumIsReleased: Bool
    public var situation: StartupSetupPrompt.Situation
    /// Whether `UvToolDirectory.survey` found a trusted `uv` binary already on this Mac.
    public var uvInstalled: Bool
    /// Path to the trusted `uv` binary when found.
    public var uvPath: String?
    /// Path to `gh` when resolved before `metab` is installed.
    public var ghPath: String?

    public init(
        tried: [CandidateOutcome], binDirectory: String, home: String,
        minimumIsReleased: Bool = MetabRequirement.isReleased, refusedUv: [UvRefusal] = [],
        uvInstalled: Bool = false, uvPath: String? = nil, ghPath: String? = nil
    ) {
        self.binDirectory = binDirectory
        self.home = home
        self.tried = tried
        self.minimumIsReleased = minimumIsReleased
        self.situation = StartupSetupPrompt.classify(tried: tried, home: home)
        self.uvInstalled = uvInstalled
        self.uvPath = uvPath
        self.ghPath = ghPath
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

    /// Tailored heading for Settings > CLI Setup based on what automatic discovery found.
    public var heading: String {
        switch situation {
        case .missing, .welcome:
            "Install the metab CLI"
        case .outdated:
            "Update metab to \(MetabRequirement.minimum) or later"
        case .untrusted:
            "Confirm or install metab \(MetabRequirement.minimum) or later"
        case .unavailable:
            "Choose or install metab \(MetabRequirement.minimum) or later"
        }
    }

    /// Situation-specific lead paragraph replacing generic first-run boilerplate.
    public var lead: String {
        switch situation {
        case .missing, .welcome:
            if uvInstalled {
                return "Metabrowser needs the metab CLI (version \(MetabRequirement.minimum) or later) to browse folders and GitHub repositories. uv is already installed; install metab below to get started."
            }
            return "Metabrowser needs the metab CLI (version \(MetabRequirement.minimum) or later) to browse folders and GitHub repositories. Install uv and metab below to get started."
        case .outdated:
            return "This version of Metabrowser requires metab \(MetabRequirement.minimum) or later. Run the update command below in your terminal, then click Refresh."
        case .untrusted:
            return "Automatic discovery skipped an installed metab in a shared folder. Click Choose metab… below if you trust it, or install a private copy with uv."
        case .unavailable:
            return "Metabrowser could not run the installed metab CLI. Reinstall or update metab below, or pick a working copy with Choose metab…."
        }
    }

    /// Whether discovery saw a rejected candidate that may indicate a newer `metab` CLI
    /// requiring an updated Metabrowser macOS app from GitHub Releases.
    public var suggestsAppUpdate: Bool {
        if case .unavailable = situation { return true }
        return false
    }

    /// Minimal setup and CLI usage instructions suitable for pasting into a coding agent.
    public func agentInstructions(app: AppIdentity) -> String {
        Self.agentInstructions(
            app: app, currentSetup: nil, tried: tried, home: home,
            minimumIsReleased: minimumIsReleased)
    }

    /// Formats minimal, control-character-safe instructions for a coding agent to install or
    /// update `metab` so the native macOS app works and to use `metab` from the command line
    /// (targeting either the discovered native app or a web browser).
    public static func agentInstructions(
        app: AppIdentity,
        currentSetup: RuntimeSetup?,
        tried: [CandidateOutcome],
        home: String,
        minimumIsReleased: Bool = MetabRequirement.isReleased
    ) -> String {
        let appName = DoctorRun.display(app.name)
        let minimum = MetabRequirement.minimum

        var lines: [String] = []
        if let setup = currentSetup {
            let version = DoctorRun.display(setup.runtime.version)
            lines.append(
                "Set up and use the Metabrowser CLI (`metab` >= \(minimum), currently \(version)) for the \(appName) macOS app and from the command line:"
            )
        } else {
            lines.append(
                "Set up and use the Metabrowser CLI (`metab` >= \(minimum)) for the \(appName) macOS app and from the command line:"
            )
            let situation = StartupSetupPrompt.classify(tried: tried, home: home)
            switch situation {
            case .missing, .welcome:
                break
            case .outdated(let foundVersion, let path, let shortfall):
                let detail = shortfall.map { DoctorRun.display($0) } ?? "needs >= \(minimum)"
                lines.append("Status: found metab \(foundVersion) at \(path) (\(detail)).")
            case .unavailable(let summary), .untrusted(let summary):
                lines.append("Status: \(summary)")
            }
        }

        lines += [
            "1. Install or update metab (required): install uv if needed (\(ProjectLinks.uvInstallation.absoluteString)), then run `\(metabInstallCommand)`.",
        ]
        if !minimumIsReleased {
            lines.append(
                "   (Note: metab \(minimum) is pending on PyPI; from a local checkout, choose .venv/bin/metab in Settings > CLI Setup.)"
            )
        }
        lines += [
            "2. Optional GitHub CLI (local files and Git work without gh): install gh (`\(ghInstallCommand)` or \(ProjectLinks.ghInstallation.absoluteString)) and sign in (`\(ghLoginCommand)`).",
            "3. Optional Agent Skill: install with `\(skillInstallCommand)` (or `--project` / `--claude`).",
            "4. Verify with `metab doctor` (`metab --help` for usage; `metab docs` lists manuals), then click Refresh in Settings > CLI Setup.",
            "Usage: `metab open <target>` opens folders, files, or GitHub URLs in the native app when discovered or in a browser (`--open-in auto|app|browser`; `metab serve` starts a local web server).",
        ]

        if currentSetup == nil, hasRejectedCandidate(tried) {
            lines.append(
                "If metab is newer than this app (\(DoctorRun.display(app.aboutApplicationVersion))), update \(appName): \(ProjectLinks.releases.absoluteString)"
            )
        }

        return lines.joined(separator: "\n")
    }

    private static func hasRejectedCandidate(_ tried: [CandidateOutcome]) -> Bool {
        tried.contains {
            if case .rejected = $0.result { return true }
            return false
        }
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

/// Compact summary of `Places looked` for Settings > CLI Setup: keeps every standard
/// location and every non-missing executable found on disk, while collapsing long runs
/// of missing login-shell `$PATH` entries into one trailing note.
public nonisolated struct PlacesLookedSummary: Equatable, Sendable {
    public static let defaultMaxMissingLoginShell = 3

    public var shown: [CandidateOutcome]
    public var omittedLoginShellMissingCount: Int

    public var omittedNote: String? {
        guard omittedLoginShellMissingCount > 0 else { return nil }
        let noun = omittedLoginShellMissingCount == 1 ? "location" : "locations"
        return "… and the rest of your $PATH (\(omittedLoginShellMissingCount) more \(noun) not found)"
    }

    public static func summarize(
        _ tried: [CandidateOutcome],
        maxMissingLoginShell: Int = defaultMaxMissingLoginShell
    ) -> PlacesLookedSummary {
        var shown: [CandidateOutcome] = []
        var keptLoginShellMissing = 0
        var omitted = 0
        for candidate in tried {
            if candidate.source == .loginShell, candidate.result == .missing {
                if keptLoginShellMissing < maxMissingLoginShell {
                    shown.append(candidate)
                    keptLoginShellMissing += 1
                } else {
                    omitted += 1
                }
            } else {
                shown.append(candidate)
            }
        }
        return PlacesLookedSummary(shown: shown, omittedLoginShellMissingCount: omitted)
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
