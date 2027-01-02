import Foundation

/// The non-modal startup prompt shown when automatic discovery finds no usable `metab` CLI,
/// on first launch of a new app version, or when a prioritized update action is needed.
///
/// Classifies discovery outcomes into `.missing`, `.outdated`, `.unavailable`, or
/// `.untrusted`, and supports unified Welcome + prioritized update paragraphs (native app
/// updates first, then CLI setup/update) without importing AppKit.
public nonisolated struct StartupSetupPrompt: Equatable, Sendable {
    public enum Situation: Equatable, Sendable {
        case missing
        case outdated(foundVersion: String, path: String, shortfall: String?)
        case unavailable(summary: String)
        case untrusted(summary: String)
        case welcome
    }

    public enum ActionTarget: Equatable, Sendable {
        case openCLISetup
        case openCheckSetup
        case openWebsite(URL)
        case dismiss
    }

    public struct ActionButton: Equatable, Sendable {
        public var title: String
        public var target: ActionTarget

        public init(title: String, target: ActionTarget) {
            self.title = title
            self.target = target
        }
    }

    public struct ActionSection: Equatable, Sendable, Identifiable {
        public var id: String
        public var title: String
        public var body: String
        public var buttonTitle: String
        public var target: ActionTarget

        public init(id: String, title: String, body: String, buttonTitle: String, target: ActionTarget) {
            self.id = id
            self.title = title
            self.body = body
            self.buttonTitle = buttonTitle
            self.target = target
        }
    }

    /// Concise menu guidance shown on first-launch Welcome prompts instead of external
    /// website and documentation links so users know where Settings and Help live anytime.
    public static let welcomeGuidanceNotes: [String] = [
        "Manage the metab CLI, optional GitHub CLI (gh), and Agent Skill in Settings… > CLI Setup (⌘,).",
        "Run Help > Check Setup… anytime for full diagnostics, or find the website and documentation in the Help menu.",
    ]

    public var situation: Situation
    public var windowTitle: String
    public var headline: String
    public var leadText: String
    public var detailText: String?
    public var primaryActionLabel: String
    public var secondaryActionLabel: String?
    public var primaryTarget: ActionTarget
    public var auxiliaryAction: ActionButton?
    public var setupGuideURL: URL?
    public var releasesURL: URL?
    public var guidanceNotes: [String]
    /// Prioritized update paragraphs rendered in order (native macOS app first, then CLI).
    public var actionSections: [ActionSection]

    /// Classifies discovery outcomes so both the startup prompt and Settings > CLI Setup
    /// agree on the primary problem, with paths, versions, and reasons sanitized for display.
    public static func classify(tried: [CandidateOutcome], home: String) -> Situation {
        if let outdated = tried.first(where: {
            if case .tooOld = $0.result { return true }
            return false
        }), case .tooOld(let version) = outdated.result {
            let found = DoctorRun.display(MetabVersion(version)?.text ?? version)
            let path = DoctorRun.display(FolderIdentity.abbreviatingHome(outdated.path, home: home))
            return .outdated(foundVersion: found, path: path, shortfall: MetabRequirement.flagShortfall(version))
        }

        if let rejected = tried.first(where: {
            if case .rejected = $0.result { return true }
            return false
        }), case .rejected(let reason) = rejected.result {
            let path = DoctorRun.display(FolderIdentity.abbreviatingHome(rejected.path, home: home))
            let cleanReason = DoctorRun.display(reason)
            return .unavailable(summary: "\(path) could not be used: \(cleanReason).")
        }

        if let untrusted = tried.first(where: {
            if case .untrusted = $0.result { return true }
            return false
        }), case .untrusted(let reason) = untrusted.result {
            let path = DoctorRun.display(FolderIdentity.abbreviatingHome(untrusted.path, home: home))
            let cleanReason = DoctorRun.display(reason)
            return .untrusted(summary: "Automatic discovery skipped \(path): \(cleanReason).")
        }

        return .missing
    }

    public init(
        tried: [CandidateOutcome],
        home: String,
        minimum: String = MetabRequirement.minimum
    ) {
        let minimum = DoctorRun.display(minimum)
        let situation = Self.classify(tried: tried, home: home)
        self.situation = situation
        self.windowTitle = "Metabrowser CLI Setup"
        self.primaryActionLabel = "Open CLI Setup"
        self.secondaryActionLabel = "Not Now"
        self.primaryTarget = .openCLISetup
        self.auxiliaryAction = nil
        self.setupGuideURL = ProjectLinks.installationGuide
        self.guidanceNotes = []
        self.actionSections = []

        switch situation {
        case .missing:
            self.headline = "Set up the metab CLI"
            self.leadText =
                "Metabrowser needs the metab CLI to browse folders and GitHub repositories. Open CLI Setup to install it."
            self.detailText = nil
            self.releasesURL = nil

        case .outdated(let foundVersion, let path, let shortfall):
            self.headline = "Update metab to \(minimum) or later"
            let cleanVersion = DoctorRun.display(MetabVersion(foundVersion)?.releaseText ?? foundVersion)
            if shortfall != nil {
                self.leadText =
                    "Metabrowser found an earlier development build of metab \(cleanVersion) that is not compatible with this app. Open CLI Setup for the update command."
            } else {
                self.leadText =
                    "Metabrowser found metab \(cleanVersion), which is older than the \(minimum) required by this app. Open CLI Setup for the update command."
            }
            self.detailText = "Found at \(path)."
            self.releasesURL = nil

        case .unavailable(let summary):
            self.headline = "Could not verify metab"
            self.leadText =
                "Metabrowser could not run the installed metab CLI. Open CLI Setup to inspect or update it, or check GitHub Releases if this app needs an update."
            self.detailText = summary
            self.auxiliaryAction = ActionButton(title: "Check Setup…", target: .openCheckSetup)
            self.releasesURL = ProjectLinks.releases

        case .untrusted(let summary):
            self.headline = "Confirm your metab location"
            self.leadText =
                "Automatic discovery skipped the installed metab because its folder is writable by other users or groups (common with Homebrew). Open CLI Setup and use Choose metab… if you trust it."
            self.detailText = summary
            self.releasesURL = nil

        case .welcome:
            self.headline = "Welcome to Metabrowser"
            self.leadText = "Metabrowser and metab are ready to use."
            self.detailText = nil
            self.setupGuideURL = nil
            self.releasesURL = nil
            self.guidanceNotes = Self.welcomeGuidanceNotes
        }
    }

    private init(
        situation: Situation,
        windowTitle: String,
        headline: String,
        leadText: String,
        detailText: String?,
        primaryActionLabel: String,
        secondaryActionLabel: String?,
        primaryTarget: ActionTarget,
        auxiliaryAction: ActionButton? = nil,
        setupGuideURL: URL?,
        releasesURL: URL?,
        guidanceNotes: [String],
        actionSections: [ActionSection]
    ) {
        self.situation = situation
        self.windowTitle = windowTitle
        self.headline = headline
        self.leadText = leadText
        self.detailText = detailText
        self.primaryActionLabel = primaryActionLabel
        self.secondaryActionLabel = secondaryActionLabel
        self.primaryTarget = primaryTarget
        self.auxiliaryAction = auxiliaryAction
        self.setupGuideURL = setupGuideURL
        self.releasesURL = releasesURL
        self.guidanceNotes = guidanceNotes
        self.actionSections = actionSections
    }

    /// Builds the unified Welcome / Update prompt after a background `metab updates` check.
    ///
    /// Returns `nil` on subsequent normal launches when everything is current or only an
    /// optional CLI patch update is available (so users are never nagged on routine launches).
    /// On the first launch of a new app version when everything is current, shows a concise
    /// Welcome confirmation with guidance pointing to `Settings…` (`⌘,`) and the `Help` menu.
    /// On returning launches, pops up only for `required` recommendations or native
    /// `app_update` recommendations, rendered with native macOS app updates first.
    public static func welcome(
        appVersion: String?,
        report: UpdateReport,
        isFirstLaunchOfVersion: Bool
    ) -> StartupSetupPrompt? {
        let cleanAppVersion = appVersion.map(DoctorRun.display)
        let welcomeHeading = cleanAppVersion.map { "Welcome to Metabrowser \($0)" } ?? "Welcome to Metabrowser"

        let eligibleRecommendations = isFirstLaunchOfVersion
            ? report.recommendations
            : report.recommendations.filter { $0.severity == "required" || $0.isAppUpdate }

        if eligibleRecommendations.isEmpty {
            guard isFirstLaunchOfVersion else { return nil }
            let lead = report.isUpToDate
                ? "Metabrowser and metab are up to date."
                : "Metabrowser and metab are ready to use."
            return StartupSetupPrompt(
                situation: .welcome,
                windowTitle: "Welcome to Metabrowser",
                headline: welcomeHeading,
                leadText: lead,
                detailText: nil,
                primaryActionLabel: "Continue",
                secondaryActionLabel: nil,
                primaryTarget: .dismiss,
                setupGuideURL: nil,
                releasesURL: nil,
                guidanceNotes: Self.welcomeGuidanceNotes,
                actionSections: [])
        }

        let ordered = eligibleRecommendations.sorted { $0.priority < $1.priority }
        var sections: [ActionSection] = []
        for rec in ordered {
            if rec.isAppUpdate {
                let targetURL = rec.resolvedURL ?? report.app.resolvedWebsiteURL
                sections.append(ActionSection(
                    id: rec.id,
                    title: DoctorRun.display(rec.title),
                    body: "\(DoctorRun.display(rec.summary)) \(DoctorRun.display(rec.action))",
                    buttonTitle: "Open metabrowser.dev",
                    target: .openWebsite(targetURL)))
            } else if rec.isCLIUpdate {
                sections.append(ActionSection(
                    id: rec.id,
                    title: DoctorRun.display(rec.title),
                    body: "\(DoctorRun.display(rec.summary)) \(DoctorRun.display(rec.action))",
                    buttonTitle: "Open CLI Setup",
                    target: .openCLISetup))
            }
        }
        guard let first = sections.first else { return nil }

        let headline = isFirstLaunchOfVersion ? welcomeHeading : first.title
        let leadText: String
        let detailText: String?
        if sections.count == 1 {
            if isFirstLaunchOfVersion {
                leadText = first.title
                detailText = first.body
            } else {
                leadText = first.body
                detailText = nil
            }
        } else {
            leadText = "Updates are available. Update Metabrowser first, then update the metab CLI."
            detailText = nil
        }

        // With 1 recommendation, the single footer CTA carries the action without duplicating
        // a card button above it; with 2+, each prioritized section card carries its own CTA.
        let shownSections = sections.count > 1 ? sections : []
        return StartupSetupPrompt(
            situation: .welcome,
            windowTitle: isFirstLaunchOfVersion ? "Welcome to Metabrowser" : "Metabrowser Updates",
            headline: headline,
            leadText: leadText,
            detailText: detailText,
            primaryActionLabel: first.buttonTitle,
            secondaryActionLabel: "Not Now",
            primaryTarget: first.target,
            setupGuideURL: nil,
            releasesURL: nil,
            guidanceNotes: isFirstLaunchOfVersion ? Self.welcomeGuidanceNotes : [],
            actionSections: shownSections)
    }

    /// Enriches a local CLI setup prompt with a Priority 1 native macOS app update card
    /// when a non-blocking manifest-only check discovers a newer Metabrowser.app.
    /// Returns `nil` when `report` has no macOS app update.
    public func withAppUpdate(_ report: UpdateReport) -> StartupSetupPrompt? {
        guard situation != .welcome,
            report.hasAppUpdate,
            let appRec = report.recommendations.first(where: \.isAppUpdate)
        else { return nil }
        let appTargetURL = appRec.resolvedURL ?? report.app.resolvedWebsiteURL
        let appSection = ActionSection(
            id: appRec.id,
            title: DoctorRun.display(appRec.title),
            body: "\(DoctorRun.display(appRec.summary)) \(DoctorRun.display(appRec.action))",
            buttonTitle: "Open metabrowser.dev",
            target: .openWebsite(appTargetURL))
        let cliBody = detailText.map { "\(leadText) \($0)" } ?? leadText
        let cliSection = ActionSection(
            id: "cli_setup",
            title: headline,
            body: cliBody,
            buttonTitle: primaryActionLabel,
            target: .openCLISetup)
        return StartupSetupPrompt(
            situation: situation,
            windowTitle: "Metabrowser Updates",
            headline: "Updates are available",
            leadText: "Update Metabrowser first, then finish setting up the metab CLI.",
            detailText: nil,
            primaryActionLabel: appSection.buttonTitle,
            secondaryActionLabel: "Not Now",
            primaryTarget: appSection.target,
            auxiliaryAction: auxiliaryAction,
            setupGuideURL: setupGuideURL,
            releasesURL: releasesURL,
            guidanceNotes: guidanceNotes,
            actionSections: [appSection, cliSection])
    }
}

/// Pure state machine governing when the startup CLI setup / Welcome prompt opens, defers
/// behind `LaunchLocationNotice`, or closes, preventing stacking with Settings and repeated
/// prompts during in-Settings refreshes.
public nonisolated struct StartupPromptPolicy: Equatable, Sendable {
    public enum Action: Equatable, Sendable {
        case none
        case showPrompt(StartupSetupPrompt)
        case openOrKeepSettings
        case closePrompt
        case closePromptAndOpenCLISetup
    }

    public private(set) var isLaunchNoticeActive: Bool = false
    public private(set) var hasHandledStartupPrompt: Bool = false
    public private(set) var isPromptVisible: Bool = false
    public private(set) var deferredPrompt: StartupSetupPrompt?

    public init() {}

    public mutating func launchNoticeWillShow() {
        isLaunchNoticeActive = true
    }

    public mutating func launchNoticeDidClose() -> Action {
        isLaunchNoticeActive = false
        guard let prompt = deferredPrompt else { return .none }
        deferredPrompt = nil
        isPromptVisible = true
        return .showPrompt(prompt)
    }

    public mutating func discoveryNotFound(
        _ prompt: StartupSetupPrompt, isSettingsVisible: Bool
    ) -> Action {
        if isSettingsVisible {
            hasHandledStartupPrompt = true
            deferredPrompt = nil
            return .openOrKeepSettings
        }
        // Refresh the currently open prompt in place if background discovery runs again
        // (for example, SetupWatch detecting an incompatible candidate while the user
        // reads the prompt) instead of yanking Settings open unexpectedly.
        if isPromptVisible {
            return .showPrompt(prompt)
        }
        if isLaunchNoticeActive, deferredPrompt != nil {
            deferredPrompt = prompt
            return .none
        }
        if hasHandledStartupPrompt {
            return .openOrKeepSettings
        }
        hasHandledStartupPrompt = true
        if isLaunchNoticeActive {
            deferredPrompt = prompt
            return .none
        }
        isPromptVisible = true
        return .showPrompt(prompt)
    }

    /// Presents a startup Welcome or update prompt once per launch without stacking over
    /// Settings or `LaunchLocationNotice`.
    public mutating func welcomeReady(
        _ prompt: StartupSetupPrompt, isSettingsVisible: Bool
    ) -> Action {
        guard !isSettingsVisible, !hasHandledStartupPrompt, !isPromptVisible else { return .none }
        hasHandledStartupPrompt = true
        if isLaunchNoticeActive {
            deferredPrompt = prompt
            return .none
        }
        isPromptVisible = true
        return .showPrompt(prompt)
    }

    /// Enriches a deferred prompt waiting behind `LaunchLocationNotice` without changing
    /// presentation timing.
    public mutating func updateDeferredPrompt(_ transform: (StartupSetupPrompt) -> StartupSetupPrompt?) {
        if let deferred = deferredPrompt, let updated = transform(deferred) {
            deferredPrompt = updated
        }
    }

    public mutating func settingsWillOpen() -> Action {
        hasHandledStartupPrompt = true
        deferredPrompt = nil
        guard isPromptVisible else { return .none }
        isPromptVisible = false
        return .closePrompt
    }

    public mutating func userContinued() -> Action {
        hasHandledStartupPrompt = true
        deferredPrompt = nil
        isPromptVisible = false
        return .closePromptAndOpenCLISetup
    }

    public mutating func userDismissed() -> Action {
        hasHandledStartupPrompt = true
        deferredPrompt = nil
        guard isPromptVisible else { return .none }
        isPromptVisible = false
        return .closePrompt
    }

    public mutating func runtimeAdopted() -> Action {
        deferredPrompt = nil
        guard isPromptVisible else { return .none }
        isPromptVisible = false
        return .closePrompt
    }
}
