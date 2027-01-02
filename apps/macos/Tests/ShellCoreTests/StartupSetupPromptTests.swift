import Foundation
import Testing
@testable import ShellCore

@Suite struct StartupSetupPromptTests {
    private let home = "/Volumes/Home"

    @Test func missingSituationWhenNoCandidatesOrOnlyMissing() {
        let missingCandidates = [
            CandidateOutcome(path: "\(home)/.local/bin/metab", source: .localBin, result: .missing),
            CandidateOutcome(path: "/opt/homebrew/bin/metab", source: .homebrew, result: .missing),
        ]
        for tried in [[], missingCandidates] {
            let prompt = StartupSetupPrompt(tried: tried, home: home, minimum: "0.21.0")
            #expect(prompt.situation == .missing)
            #expect(prompt.windowTitle == "Metabrowser CLI Setup")
            #expect(prompt.headline == "Set up the metab CLI")
            #expect(prompt.leadText == "Metabrowser needs the metab CLI to browse folders and GitHub repositories. Open CLI Setup to install it.")
            #expect(!prompt.leadText.contains("uv tool install"), "prompt delegates instructions to Settings")
            #expect(prompt.detailText == nil)
            #expect(prompt.primaryActionLabel == "Open CLI Setup")
            #expect(prompt.secondaryActionLabel == "Not Now")
            #expect(prompt.setupGuideURL == ProjectLinks.installationGuide)
            #expect(prompt.releasesURL == nil)
            #expect(prompt.guidanceNotes.isEmpty)
        }
    }

    @Test func outdatedSituationPrefersFirstTooOldCandidateAndAbbreviatesHome() {
        let tried = [
            CandidateOutcome(path: "\(home)/.local/bin/metab", source: .localBin, result: .missing),
            CandidateOutcome(path: "\(home)/bin/metab", source: .loginShell, result: .tooOld(version: "0.12.0")),
            CandidateOutcome(path: "/opt/homebrew/bin/metab", source: .homebrew, result: .tooOld(version: "0.11.0")),
            CandidateOutcome(path: "/usr/local/bin/metab", source: .homebrew, result: .rejected("could not run")),
        ]
        let prompt = StartupSetupPrompt(tried: tried, home: home, minimum: "0.21.0")
        #expect(prompt.situation == .outdated(foundVersion: "0.12.0", path: "~/bin/metab", shortfall: nil))
        #expect(prompt.headline == "Update metab to 0.21.0 or later")
        #expect(prompt.leadText == "Metabrowser found metab 0.12.0, which is older than the 0.21.0 required by this app. Open CLI Setup for the update command.")
        #expect(prompt.detailText == "Found at ~/bin/metab.")
        #expect(prompt.releasesURL == nil)
    }

    @Test func outdatedSituationSurfacesIncompatibleDevBuildCopyWithoutFlagJargon() throws {
        let devVersion = "\(MetabRequirement.minimum).dev12"
        let expectedShortfall = try #require(MetabRequirement.flagShortfall(devVersion))
        #expect(expectedShortfall == "incompatible development build")
        let tried = [
            CandidateOutcome(path: "\(home)/.local/bin/metab", source: .localBin, result: .tooOld(version: devVersion)),
        ]
        let prompt = StartupSetupPrompt(tried: tried, home: home)
        #expect(prompt.situation
            == .outdated(foundVersion: devVersion, path: "~/.local/bin/metab", shortfall: expectedShortfall))
        #expect(prompt.headline == "Update metab to \(MetabRequirement.minimum) or later")
        #expect(prompt.leadText.contains("earlier development build of metab \(MetabRequirement.minimum)"))
        #expect(!prompt.leadText.contains("--color"))
        #expect(prompt.releasesURL == nil)
    }

    @Test func untrustedCandidateProducesUntrustedSituationWithoutAppUpdateHint() {
        let reason = "/opt/homebrew/bin is writable by its group"
        let tried = [
            CandidateOutcome(path: "\(home)/.local/bin/metab", source: .localBin, result: .missing),
            CandidateOutcome(path: "/opt/homebrew/bin/metab", source: .homebrew, result: .untrusted(reason)),
        ]
        let prompt = StartupSetupPrompt(tried: tried, home: home, minimum: "0.21.0")
        #expect(prompt.situation == .untrusted(
            summary: "Automatic discovery skipped /opt/homebrew/bin/metab: \(reason)."))
        #expect(prompt.headline == "Confirm your metab location")
        #expect(prompt.leadText.contains("Choose metab…"))
        #expect(prompt.detailText == "Automatic discovery skipped /opt/homebrew/bin/metab: \(reason).")
        #expect(prompt.releasesURL == nil)
    }

    @Test func rejectedCandidateProducesUnavailableAndLinksGitHubReleases() {
        let untrustedFirst = [
            CandidateOutcome(path: "/opt/homebrew/bin/metab", source: .homebrew, result: .untrusted("group writable")),
            CandidateOutcome(path: "\(home)/.local/bin/metab", source: .localBin, result: .rejected("unexpected output")),
        ]
        let prompt = StartupSetupPrompt(tried: untrustedFirst, home: home, minimum: "0.21.0")
        #expect(prompt.situation == .unavailable(
            summary: "~/.local/bin/metab could not be used: unexpected output."))
        #expect(prompt.headline == "Could not verify metab")
        #expect(prompt.leadText.contains("GitHub Releases"))
        #expect(prompt.detailText == "~/.local/bin/metab could not be used: unexpected output.")
        #expect(prompt.auxiliaryAction == StartupSetupPrompt.ActionButton(title: "Check Setup…", target: .openCheckSetup))
        #expect(prompt.releasesURL == ProjectLinks.releases)
    }

    @Test func welcomeGuidancePointsToThreePartCLISetupAndCheckSetup() {
        let joined = StartupSetupPrompt.welcomeGuidanceNotes.joined(separator: " ")
        #expect(joined.contains("Settings… > CLI Setup (⌘,)"))
        #expect(joined.contains("GitHub CLI (gh)"))
        #expect(joined.contains("Agent Skill"))
        #expect(joined.contains("Help > Check Setup…"))
    }

    @Test func sanitizesControlAndBidiCharactersInCandidateMetadata() {
        let dirtyPath = "\(home)/bin\u{1B}[31m\nfake/metab"
        let dirtyReason = "bad\u{0000}\u{202E}\noutput"
        let rejected = StartupSetupPrompt(
            tried: [CandidateOutcome(path: dirtyPath, source: .loginShell, result: .rejected(dirtyReason))],
            home: home, minimum: "0.19.0")
        let texts = [rejected.headline, rejected.leadText, rejected.detailText ?? ""]
        for text in texts {
            #expect(!text.contains("\u{1B}"))
            #expect(!text.contains("\u{0000}"))
            #expect(!text.contains("\u{202E}"))
            #expect(!text.contains("\n"))
        }
        #expect(rejected.detailText?.contains("\u{FFFD}") == true)

        let outdated = StartupSetupPrompt(
            tried: [CandidateOutcome(path: dirtyPath, source: .loginShell, result: .tooOld(version: "0.12\u{1B}x"))],
            home: home, minimum: "0.19.0")
        if case .outdated(let foundVersion, let path, _) = outdated.situation {
            #expect(!foundVersion.contains("\u{1B}"))
            #expect(!path.contains("\u{1B}") && !path.contains("\n"))
        } else {
            Issue.record("expected .outdated situation")
        }
    }
}

@Suite struct StartupPromptPolicyTests {
    private let prompt = StartupSetupPrompt(tried: [], home: "/Volumes/Home")
    private let outdatedPrompt = StartupSetupPrompt(
        tried: [CandidateOutcome(path: "/Volumes/Home/.local/bin/metab", source: .localBin, result: .tooOld(version: "0.12.0"))],
        home: "/Volumes/Home")

    @Test func showsPromptOnceOnFirstDiscoveryNotFound() {
        var policy = StartupPromptPolicy()
        #expect(policy.discoveryNotFound(prompt, isSettingsVisible: false) == .showPrompt(prompt))
        #expect(policy.isPromptVisible)
        #expect(policy.hasHandledStartupPrompt)

        // Dismissing closes it once and prevents re-showing on subsequent discoveries.
        #expect(policy.userDismissed() == .closePrompt)
        #expect(!policy.isPromptVisible)
        #expect(policy.userDismissed() == .none)
        #expect(policy.discoveryNotFound(prompt, isSettingsVisible: false) == .openOrKeepSettings)
    }

    @Test func backgroundRediscoveryWhilePromptIsVisibleRefreshesPromptInPlace() {
        // Previously, a second discoveryNotFound while the prompt was still open fell
        // through hasHandledStartupPrompt and returned .openOrKeepSettings, which would
        // unexpectedly open Settings while the user was still reading the startup prompt.
        var policy = StartupPromptPolicy()
        #expect(policy.discoveryNotFound(prompt, isSettingsVisible: false) == .showPrompt(prompt))
        #expect(policy.discoveryNotFound(outdatedPrompt, isSettingsVisible: false) == .showPrompt(outdatedPrompt))
        #expect(policy.isPromptVisible)
    }

    @Test func defersWhileLaunchLocationNoticeIsActiveAndShowsOnClose() {
        var policy = StartupPromptPolicy()
        policy.launchNoticeWillShow()
        #expect(policy.isLaunchNoticeActive)
        #expect(policy.discoveryNotFound(prompt, isSettingsVisible: false) == .none)
        #expect(!policy.isPromptVisible)
        #expect(policy.deferredPrompt == prompt)

        // A newer discovery result while still under the launch notice updates the deferred prompt.
        #expect(policy.discoveryNotFound(outdatedPrompt, isSettingsVisible: false) == .none)
        #expect(policy.deferredPrompt == outdatedPrompt)

        #expect(policy.launchNoticeDidClose() == .showPrompt(outdatedPrompt))
        #expect(!policy.isLaunchNoticeActive)
        #expect(policy.isPromptVisible)
        #expect(policy.deferredPrompt == nil)
        #expect(policy.launchNoticeDidClose() == .none)
    }

    @Test func suppressesStartupPromptWhileSettingsIsAlreadyVisible() {
        var policy = StartupPromptPolicy()
        #expect(policy.discoveryNotFound(prompt, isSettingsVisible: true) == .openOrKeepSettings)
        #expect(!policy.isPromptVisible)
        #expect(policy.hasHandledStartupPrompt)
        #expect(policy.discoveryNotFound(prompt, isSettingsVisible: false) == .openOrKeepSettings)
    }

    @Test func userContinuedClosesPromptAndOpensCLISetup() {
        var policy = StartupPromptPolicy()
        #expect(policy.discoveryNotFound(prompt, isSettingsVisible: false) == .showPrompt(prompt))
        #expect(policy.userContinued() == .closePromptAndOpenCLISetup)
        #expect(!policy.isPromptVisible)
        #expect(policy.hasHandledStartupPrompt)
        // Opening Settings afterward does not double-close, and in-Settings Refresh stays in Settings.
        #expect(policy.settingsWillOpen() == .none)
        #expect(policy.discoveryNotFound(prompt, isSettingsVisible: true) == .openOrKeepSettings)
    }

    @Test func settingsWillOpenClosesVisiblePromptAndPreventsFutureStacking() {
        var openPrompt = StartupPromptPolicy()
        #expect(openPrompt.discoveryNotFound(prompt, isSettingsVisible: false) == .showPrompt(prompt))
        #expect(openPrompt.settingsWillOpen() == .closePrompt)
        #expect(!openPrompt.isPromptVisible)
        #expect(openPrompt.settingsWillOpen() == .none)

        // Opening Settings before discovery finishes marks the startup prompt handled.
        var earlySettings = StartupPromptPolicy()
        #expect(earlySettings.settingsWillOpen() == .none)
        #expect(earlySettings.hasHandledStartupPrompt)
        #expect(earlySettings.discoveryNotFound(prompt, isSettingsVisible: false) == .openOrKeepSettings)

        // Opening Settings while deferred clears the deferred prompt.
        var deferred = StartupPromptPolicy()
        deferred.launchNoticeWillShow()
        #expect(deferred.discoveryNotFound(prompt, isSettingsVisible: false) == .none)
        #expect(deferred.settingsWillOpen() == .none)
        #expect(deferred.launchNoticeDidClose() == .none)
    }

    @Test func runtimeAdoptedClosesVisiblePromptAndClearsDeferredPrompt() {
        var visible = StartupPromptPolicy()
        #expect(visible.discoveryNotFound(prompt, isSettingsVisible: false) == .showPrompt(prompt))
        #expect(visible.runtimeAdopted() == .closePrompt)
        #expect(!visible.isPromptVisible)
        #expect(visible.runtimeAdopted() == .none)

        var deferred = StartupPromptPolicy()
        deferred.launchNoticeWillShow()
        #expect(deferred.discoveryNotFound(prompt, isSettingsVisible: false) == .none)
        #expect(deferred.runtimeAdopted() == .none)
        #expect(deferred.deferredPrompt == nil)
        #expect(deferred.launchNoticeDidClose() == .none)
    }
}
