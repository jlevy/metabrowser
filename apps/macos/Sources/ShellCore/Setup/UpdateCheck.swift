import Foundation

/// Local `metab` discovery state, kept separate from permission to execute the candidate.
/// Lets Welcome, CLI Setup, and Updates agree on what was found when no runnable CLI is
/// available (for example, `0.21.0` installed and rejected by a `0.22.0` app).
public nonisolated enum DiscoveredCLI: Equatable, Sendable {
    case missing
    case runnable(version: String)
    case tooOld(version: String, path: String, shortfall: String?)
    case untrusted(path: String, reason: String)
    case unusable(path: String, reason: String)

    public var discoveredVersion: String? {
        switch self {
        case .runnable(let version), .tooOld(let version, _, _): version
        case .missing, .untrusted, .unusable: nil
        }
    }

    public static func classify(setup: RuntimeSetup?, tried: [CandidateOutcome]) -> DiscoveredCLI {
        if let setup {
            return .runnable(version: setup.runtime.version)
        }
        if let outdated = tried.first(where: {
            if case .tooOld = $0.result { return true }
            return false
        }), case .tooOld(let version) = outdated.result {
            let clean = MetabVersion(version)?.releaseText ?? version
            return .tooOld(
                version: clean,
                path: outdated.path,
                shortfall: MetabRequirement.flagShortfall(version))
        }
        if let rejected = tried.first(where: {
            if case .rejected = $0.result { return true }
            return false
        }), case .rejected(let reason) = rejected.result {
            return .unusable(path: rejected.path, reason: reason)
        }
        if let untrusted = tried.first(where: {
            if case .untrusted = $0.result { return true }
            return false
        }), case .untrusted(let reason) = untrusted.result {
            return .untrusted(path: untrusted.path, reason: reason)
        }
        return .missing
    }
}

/// Structured result of `metab updates --json`, shared by Settings > Updates,
/// Settings > CLI Setup, and the unified startup Welcome prompt.
public nonisolated struct UpdateReport: Decodable, Equatable, Sendable {
    public struct CLIStatus: Decodable, Equatable, Sendable {
        public var installed: String?
        public var appMinimum: String?
        public var latest: String?
        public var behindAppMinimum: Bool
        public var updateAvailable: Bool
        public var updateCommand: String

        enum CodingKeys: String, CodingKey {
            case installed = "installed"
            case appMinimum = "app_minimum"
            case latest = "latest"
            case behindAppMinimum = "behind_app_minimum"
            case updateAvailable = "update_available"
            case updateCommand = "update_command"
        }

        public init(
            installed: String?,
            appMinimum: String?,
            latest: String?,
            behindAppMinimum: Bool,
            updateAvailable: Bool,
            updateCommand: String = SetupGuide.metabInstallCommand
        ) {
            self.installed = installed
            self.appMinimum = appMinimum
            self.latest = latest
            self.behindAppMinimum = behindAppMinimum
            self.updateAvailable = updateAvailable
            self.updateCommand = updateCommand
        }
    }

    public struct AppStatus: Decodable, Equatable, Sendable {
        public var installed: String?
        public var cliMinimum: String?
        public var latest: String?
        public var latestMinimumCLI: String?
        public var behindCLIMinimum: Bool
        public var updateAvailable: Bool
        public var downloadURL: String?
        public var releaseURL: String?
        public var websiteURL: String

        enum CodingKeys: String, CodingKey {
            case installed = "installed"
            case cliMinimum = "cli_minimum"
            case latest = "latest"
            case latestMinimumCLI = "latest_minimum_cli"
            case behindCLIMinimum = "behind_cli_minimum"
            case updateAvailable = "update_available"
            case downloadURL = "download_url"
            case releaseURL = "release_url"
            case websiteURL = "website_url"
        }

        public init(
            installed: String?,
            cliMinimum: String? = nil,
            latest: String? = nil,
            latestMinimumCLI: String? = nil,
            behindCLIMinimum: Bool = false,
            updateAvailable: Bool = false,
            downloadURL: String? = nil,
            releaseURL: String? = nil,
            websiteURL: String = ProjectLinks.website.absoluteString
        ) {
            self.installed = installed
            self.cliMinimum = cliMinimum
            self.latest = latest
            self.latestMinimumCLI = latestMinimumCLI
            self.behindCLIMinimum = behindCLIMinimum
            self.updateAvailable = updateAvailable
            self.downloadURL = downloadURL
            self.releaseURL = releaseURL
            self.websiteURL = websiteURL
        }

        public var resolvedWebsiteURL: URL {
            URL(string: websiteURL).flatMap { $0.scheme == "https" ? $0 : nil } ?? ProjectLinks.website
        }

        public var resolvedReleaseURL: URL? {
            releaseURL.flatMap(URL.init(string:)).flatMap { $0.scheme == "https" ? $0 : nil }
        }
    }

    public struct Recommendation: Decodable, Equatable, Sendable, Identifiable {
        public var id: String
        public var priority: Int
        public var severity: String
        public var title: String
        public var summary: String
        public var action: String
        public var command: String?
        public var url: String?

        enum CodingKeys: String, CodingKey {
            case id = "id"
            case priority = "priority"
            case severity = "severity"
            case title = "title"
            case summary = "summary"
            case action = "action"
            case command = "command"
            case url = "url"
        }

        public init(
            id: String,
            priority: Int,
            severity: String,
            title: String,
            summary: String,
            action: String,
            command: String? = nil,
            url: String? = nil
        ) {
            self.id = id
            self.priority = priority
            self.severity = severity
            self.title = title
            self.summary = summary
            self.action = action
            self.command = command
            self.url = url
        }

        public var resolvedURL: URL? {
            url.flatMap(URL.init(string:)).flatMap { $0.scheme == "https" ? $0 : nil }
        }

        public var isAppUpdate: Bool { id == "app_update" }
        public var isCLIUpdate: Bool { id == "cli_minimum" || id == "cli_update" }
    }

    public var schemaVersion: Int
    public var status: String
    public var remoteStatus: String
    public var checkedAt: String?
    public var cli: CLIStatus
    public var app: AppStatus
    public var recommendations: [Recommendation]
    public var remoteErrors: [String]

    enum CodingKeys: String, CodingKey {
        case schemaVersion = "schema_version"
        case status = "status"
        case remoteStatus = "remote_status"
        case checkedAt = "checked_at"
        case cli = "cli"
        case app = "app"
        case recommendations = "recommendations"
        case remoteErrors = "remote_errors"
    }

    public init(
        schemaVersion: Int = 1,
        status: String,
        remoteStatus: String,
        checkedAt: String?,
        cli: CLIStatus,
        app: AppStatus,
        recommendations: [Recommendation],
        remoteErrors: [String] = []
    ) {
        self.schemaVersion = schemaVersion
        self.status = status
        self.remoteStatus = remoteStatus
        self.checkedAt = checkedAt
        self.cli = cli
        self.app = app
        self.recommendations = recommendations
        self.remoteErrors = remoteErrors
    }

    public var hasAppUpdate: Bool {
        app.updateAvailable || app.behindCLIMinimum || recommendations.contains(where: \.isAppUpdate)
    }

    public var hasCLIUpdate: Bool {
        cli.behindAppMinimum || cli.updateAvailable || recommendations.contains(where: \.isCLIUpdate)
    }

    public var isUpToDate: Bool {
        recommendations.isEmpty && (remoteStatus == "ok" || remoteStatus == "cached")
    }

    /// Synthesizes a local/manifest-backed report when no runnable `metab` CLI is available
    /// to run `metab updates --json`, preserving local discovery state offline and online.
    public static func localFallback(
        appVersion: String?,
        discoveredCLI: DiscoveredCLI,
        appMinimumCLI: String = MetabRequirement.minimum,
        manifest: ReleasesManifest? = nil,
        checkedAt: String? = nil,
        isOffline: Bool = false
    ) -> UpdateReport {
        let installedCLI = discoveredCLI.discoveredVersion
        let cliBehind: Bool
        switch discoveredCLI {
        case .runnable(let version):
            if let parsed = MetabVersion(version) {
                let minParts = appMinimumCLI.split(separator: ".").compactMap { Int($0) }
                cliBehind = !minParts.isEmpty && !parsed.hasRelease(atLeast: minParts)
            } else {
                cliBehind = false
            }
        case .tooOld, .missing, .untrusted, .unusable:
            cliBehind = true
        }

        let latestApp = manifest?.macos.latest
        let appOutdated: Bool
        if let appVersion, let latestApp,
            let installedParsed = MetabVersion(appVersion),
            let latestParsed = MetabVersion(latestApp)
        {
            appOutdated = !installedParsed.hasRelease(atLeast: latestParsed.release)
        } else {
            appOutdated = false
        }

        var recommendations: [Recommendation] = []
        if appOutdated, let latestApp, let appVersion {
            recommendations.append(Recommendation(
                id: "app_update",
                priority: 1,
                severity: "recommended",
                title: "Update Metabrowser to \(latestApp)",
                summary: "Metabrowser \(appVersion) is installed; \(latestApp) is available.",
                action: "Visit https://metabrowser.dev, download the latest disk image, quit Metabrowser, drag it to Applications to replace your current copy, and reopen.",
                command: nil,
                url: manifest?.websiteURL ?? ProjectLinks.website.absoluteString))
        }

        switch discoveredCLI {
        case .runnable(let version):
            if cliBehind {
                let shown = MetabVersion(version)?.releaseText ?? version
                recommendations.append(Recommendation(
                    id: "cli_minimum",
                    priority: 2,
                    severity: "required",
                    title: "Update metab to \(appMinimumCLI) or later",
                    summary: "metab \(shown) is older than \(appMinimumCLI), recommended by this Metabrowser app.",
                    action: "Update metab in your terminal or open Settings > CLI Setup.",
                    command: SetupGuide.metabInstallCommand,
                    url: ProjectLinks.installationGuide.absoluteString))
            }
        case .tooOld(let version, _, let shortfall):
            let shown = MetabVersion(version)?.releaseText ?? version
            let summary = shortfall != nil
                ? "Metabrowser found an earlier development build of metab \(shown) that is not compatible with this app."
                : "metab \(shown) is installed, which is older than \(appMinimumCLI) required by this Metabrowser app."
            recommendations.append(Recommendation(
                id: "cli_minimum",
                priority: 2,
                severity: "required",
                title: "Update metab to \(appMinimumCLI) or later",
                summary: summary,
                action: "Update metab in your terminal or open Settings > CLI Setup.",
                command: SetupGuide.metabInstallCommand,
                url: ProjectLinks.installationGuide.absoluteString))
        case .untrusted(let path, _):
            let cleanPath = DoctorRun.display(path)
            recommendations.append(Recommendation(
                id: "cli_minimum",
                priority: 2,
                severity: "required",
                title: "Confirm or install metab \(appMinimumCLI) or later",
                summary: "Automatic discovery skipped metab at \(cleanPath) because its folder is writable by other users or groups.",
                action: "Open Settings > CLI Setup and use Choose metab… if you trust it, or install a private copy with uv.",
                command: SetupGuide.metabInstallCommand,
                url: ProjectLinks.installationGuide.absoluteString))
        case .unusable(let path, _):
            let cleanPath = DoctorRun.display(path)
            recommendations.append(Recommendation(
                id: "cli_minimum",
                priority: 2,
                severity: "required",
                title: "Choose or install metab \(appMinimumCLI) or later",
                summary: "Metabrowser could not run the installed metab at \(cleanPath).",
                action: "Open Settings > CLI Setup to update metab or choose a working copy.",
                command: SetupGuide.metabInstallCommand,
                url: ProjectLinks.installationGuide.absoluteString))
        case .missing:
            recommendations.append(Recommendation(
                id: "cli_minimum",
                priority: 2,
                severity: "required",
                title: "Install the metab CLI (\(appMinimumCLI)+)",
                summary: "Metabrowser needs the metab CLI (\(appMinimumCLI) or later) to browse folders and GitHub repositories.",
                action: "Open Settings > CLI Setup to install metab.",
                command: SetupGuide.metabInstallCommand,
                url: ProjectLinks.installationGuide.absoluteString))
        }

        let remoteStatus: String
        if manifest != nil {
            remoteStatus = "partial"
        } else if isOffline {
            remoteStatus = "offline"
        } else {
            remoteStatus = "unavailable"
        }

        let status: String
        if recommendations.contains(where: { $0.severity == "required" }) {
            status = "action_required"
        } else if !recommendations.isEmpty {
            status = "update_available"
        } else if isOffline {
            status = "offline"
        } else {
            status = "partial"
        }

        return UpdateReport(
            schemaVersion: 1,
            status: status,
            remoteStatus: remoteStatus,
            checkedAt: checkedAt,
            cli: CLIStatus(
                installed: installedCLI,
                appMinimum: appMinimumCLI,
                latest: nil,
                behindAppMinimum: cliBehind,
                updateAvailable: false,
                updateCommand: SetupGuide.metabInstallCommand),
            app: AppStatus(
                installed: appVersion,
                cliMinimum: nil,
                latest: latestApp,
                latestMinimumCLI: manifest?.macos.minimumCLI,
                behindCLIMinimum: false,
                updateAvailable: appOutdated,
                downloadURL: manifest?.macos.downloadURL,
                releaseURL: manifest?.macos.releaseURL,
                websiteURL: manifest?.websiteURL ?? ProjectLinks.website.absoluteString),
            recommendations: recommendations,
            remoteErrors: [])
    }

    public static func localFallback(
        appVersion: String?,
        installedCLI: String?,
        appMinimumCLI: String = MetabRequirement.minimum,
        manifest: ReleasesManifest? = nil,
        checkedAt: String? = nil,
        isOffline: Bool = false
    ) -> UpdateReport {
        localFallback(
            appVersion: appVersion,
            discoveredCLI: installedCLI.map { .runnable(version: $0) } ?? .missing,
            appMinimumCLI: appMinimumCLI,
            manifest: manifest,
            checkedAt: checkedAt,
            isOffline: isOffline)
    }
}

/// Runs `metab updates --json` and decodes its structured update report.
public nonisolated enum UpdateCheck {
    public enum Answer: Equatable, Sendable {
        case report(UpdateReport)
        /// Reader-facing `reason` never includes raw OS/JSON parser details; `diagnostic`
        /// carries technical detail for `AppLog`.
        case unreadable(reason: String, diagnostic: String? = nil)
    }

    public static let timeout: Duration = .seconds(15)

    public static func arguments(
        appVersion: String?,
        appMinimumCLI: String = MetabRequirement.minimum,
        refresh: Bool = false
    ) -> [String] {
        var args = ["updates", "--json"]
        if refresh { args.append("--refresh") }
        if let appVersion, !appVersion.isEmpty {
            args += ["--app-version", appVersion]
        }
        args += ["--app-min-cli", appMinimumCLI]
        return args
    }

    public static func spec(
        setup: RuntimeSetup,
        appVersion: String?,
        appMinimumCLI: String = MetabRequirement.minimum,
        refresh: Bool = false,
        inherited: [String: String]
    ) -> LaunchSpec {
        LaunchSpec(
            executable: setup.runtime.executable,
            arguments: arguments(appVersion: appVersion, appMinimumCLI: appMinimumCLI, refresh: refresh),
            environment: ChildEnvironment.build(inherited: inherited, toolDirectories: setup.tools.directories))
    }

    public static func answer(_ result: CommandResult) -> Answer {
        if let launchError = result.launchError {
            return .unreadable(
                reason: "Could not run metab updates. Check CLI Setup or try again.",
                diagnostic: launchError)
        }
        if result.timedOut {
            return .unreadable(
                reason: "The update check timed out. Try again or check CLI Setup.",
                diagnostic: "timed out")
        }
        switch JSONAnswer.object(in: result.output) {
        case .success(let data):
            do {
                let report = try JSONDecoder().decode(UpdateReport.self, from: data)
                return .report(report)
            } catch {
                return .unreadable(
                    reason: "This version of Metabrowser could not read the update report from metab.",
                    diagnostic: String(describing: error))
            }
        case .failure(let problem):
            return .unreadable(
                reason: "Could not read the update check output from metab.",
                diagnostic: problem.description)
        }
    }

    /// Formats an ISO-8601 UTC timestamp (`2027-01-01T12:00:00Z`) for display in Settings > Updates.
    public static func formattedTimestamp(_ iso: String?, relativeTo now: Date = Date()) -> String? {
        guard let iso else { return nil }
        let parser = ISO8601DateFormatter()
        guard let date = parser.date(from: iso) else { return iso }
        let formatter = DateFormatter()
        formatter.dateStyle = .medium
        formatter.timeStyle = .short
        return formatter.string(from: date)
    }
}

/// Persists `lastWelcomedAppVersion` per bundle ID in `UserDefaults` so each new app
/// release shows a concise Welcome window once while subsequent normal launches stay quiet.
public nonisolated struct WelcomeStore: Sendable {
    public static let key = "MetabrowserLastWelcomedAppVersion"

    private let readValue: @Sendable () -> String?
    private let writeValue: @Sendable (String) -> Void

    public init(defaults: UserDefaults = .standard) {
        nonisolated(unsafe) let store = defaults
        self.readValue = { store.string(forKey: Self.key) }
        self.writeValue = { store.set($0, forKey: Self.key) }
    }

    public var lastWelcomedAppVersion: String? { readValue() }

    public func isFirstLaunchOfVersion(_ version: String?) -> Bool {
        guard let version = version?.trimmingCharacters(in: .whitespacesAndNewlines), !version.isEmpty else {
            return false
        }
        return lastWelcomedAppVersion != version
    }

    public func markWelcomed(_ version: String?) {
        guard let version = version?.trimmingCharacters(in: .whitespacesAndNewlines), !version.isEmpty else {
            return
        }
        writeValue(version)
    }
}
