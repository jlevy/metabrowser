import Foundation

/// The non-modal startup prompt shown when automatic discovery finds no usable `metab` CLI.
///
/// Classifies the discovery outcomes into missing, outdated, or unavailable, providing
/// sanitized copy and destination URLs for the native prompt window without importing AppKit.
public nonisolated struct StartupSetupPrompt: Equatable, Sendable {
    public enum Situation: Equatable, Sendable {
        case missing
        case outdated(foundVersion: String, path: String, shortfall: String?)
        case unavailable(summary: String, suggestAppUpdate: Bool)
    }

    public var situation: Situation
    public var windowTitle: String
    public var headline: String
    public var leadText: String
    public var detailText: String?
    public var moreHelpText: String
    public var primaryActionLabel: String
    public var secondaryActionLabel: String
    public var uvLinkURL: URL
    public var setupGuideURL: URL
    public var releasesURL: URL?

    /// Classifies discovery outcomes so both the startup prompt and Settings → CLI Setup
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
            return .unavailable(summary: "\(path) could not be used: \(cleanReason).", suggestAppUpdate: true)
        }

        if let untrusted = tried.first(where: {
            if case .untrusted = $0.result { return true }
            return false
        }), case .untrusted(let reason) = untrusted.result {
            let path = DoctorRun.display(FolderIdentity.abbreviatingHome(untrusted.path, home: home))
            let cleanReason = DoctorRun.display(reason)
            return .unavailable(
                summary: "Automatic discovery skipped \(path): \(cleanReason).",
                suggestAppUpdate: false)
        }

        return .missing
    }

    public init(
        tried: [CandidateOutcome],
        home: String,
        minimum: String = MetabRequirement.minimum,
        minimumIsReleased: Bool = MetabRequirement.isReleased
    ) {
        let minimum = DoctorRun.display(minimum)
        let situation = Self.classify(tried: tried, home: home)
        self.situation = situation
        self.windowTitle = "Metabrowser CLI Setup"
        self.moreHelpText = "You can find more setup instructions on GitHub."
        self.primaryActionLabel = "Continue"
        self.secondaryActionLabel = "Not Now"
        self.uvLinkURL = ProjectLinks.uvHome
        self.setupGuideURL = ProjectLinks.macosSetupGuide

        switch situation {
        case .missing:
            self.headline = "Metabrowser requires the metab CLI"
            self.leadText =
                "Metabrowser requires the metab CLI installed, which is a Python package you can install via uv. Continue to open Settings, which will guide you through this one-time process."
            self.detailText = minimumIsReleased
                ? nil
                : "This preview needs metab \(minimum) or later, which is pending on PyPI. You can choose a source checkout’s metab in Settings."
            self.releasesURL = nil

        case .outdated(let foundVersion, let path, let shortfall):
            self.headline = "Metabrowser requires metab \(minimum) or later"
            if let shortfall {
                self.leadText =
                    "Metabrowser found metab \(foundVersion) (\(DoctorRun.display(shortfall))), which is incompatible with this app (requires metab \(minimum) or later). Continue to open Settings, which will guide you through updating metab via uv."
            } else {
                self.leadText =
                    "Metabrowser found metab \(foundVersion), but this app requires metab \(minimum) or later. Continue to open Settings, which will guide you through updating metab via uv."
            }
            let location = "Found at \(path)."
            self.detailText = minimumIsReleased
                ? location
                : "\(location) metab \(minimum) is pending on PyPI; you can choose a source checkout’s metab in Settings."
            self.releasesURL = nil

        case .unavailable(let summary, let suggestAppUpdate):
            self.headline = "Metabrowser could not use the installed metab CLI"
            if suggestAppUpdate {
                self.leadText =
                    "Metabrowser found a metab executable, but could not validate it for this app (requires metab \(minimum) or later). Continue to open Settings to install or choose a working metab via uv, or check GitHub Releases if a newer metab CLI requires a newer Metabrowser app."
                self.releasesURL = ProjectLinks.releases
            } else {
                self.leadText =
                    "Metabrowser skipped an installed metab executable during automatic discovery. Continue to open Settings to install metab via uv or choose the executable explicitly if you trust it."
                self.releasesURL = nil
            }
            self.detailText = minimumIsReleased
                ? summary
                : "\(summary) This preview needs metab \(minimum) or later, which is pending on PyPI."
        }
    }
}

/// Pure state machine governing when the startup CLI setup prompt opens, defers behind
/// `LaunchLocationNotice`, or closes—preventing stacking with Settings and repeated prompts
/// during in-Settings refreshes.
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
