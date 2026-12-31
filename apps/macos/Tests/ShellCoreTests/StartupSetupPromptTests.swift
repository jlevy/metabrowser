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
            let prompt = StartupSetupPrompt(tried: tried, home: home, minimum: "0.19.0", minimumIsReleased: true)
            #expect(prompt.situation == .missing)
            #expect(prompt.windowTitle == "Metabrowser CLI Setup")
            #expect(prompt.headline == "Metabrowser requires the metab CLI")
            #expect(prompt.leadText
                == "Metabrowser requires the metab CLI installed, which is a Python package you can install via uv. Continue to open Settings, which will guide you through this one-time process.")
            #expect(prompt.detailText == nil)
            #expect(prompt.moreHelpText == "You can find more setup instructions on GitHub.")
            #expect(prompt.primaryActionLabel == "Continue")
            #expect(prompt.secondaryActionLabel == "Not Now")
            #expect(prompt.uvLinkURL == ProjectLinks.uvHome)
            #expect(prompt.setupGuideURL == ProjectLinks.macosSetupGuide)
            #expect(prompt.releasesURL == nil)
        }

        let prerelease = StartupSetupPrompt(tried: [], home: home, minimum: "0.20.0", minimumIsReleased: false)
        #expect(prerelease.situation == .missing)
        #expect(prerelease.detailText?.contains("pending on PyPI") == true)
    }

    @Test func outdatedSituationPrefersFirstTooOldCandidateAndAbbreviatesHome() {
        let tried = [
            CandidateOutcome(path: "\(home)/.local/bin/metab", source: .localBin, result: .missing),
            CandidateOutcome(path: "\(home)/bin/metab", source: .loginShell, result: .tooOld(version: "0.12.0")),
            CandidateOutcome(path: "/opt/homebrew/bin/metab", source: .homebrew, result: .tooOld(version: "0.11.0")),
            CandidateOutcome(path: "/usr/local/bin/metab", source: .homebrew, result: .rejected("could not run")),
        ]
        let prompt = StartupSetupPrompt(tried: tried, home: home, minimum: "0.19.0", minimumIsReleased: true)
        #expect(prompt.situation == .outdated(foundVersion: "0.12.0", path: "~/bin/metab", shortfall: nil))
        #expect(prompt.headline == "Metabrowser requires metab 0.19.0 or later")
        #expect(prompt.leadText.contains("0.12.0"))
        #expect(prompt.leadText.contains("0.19.0"))
        #expect(prompt.leadText.contains("Settings"))
        #expect(prompt.leadText.contains("uv"))
        #expect(prompt.detailText == "Found at ~/bin/metab.")
        #expect(prompt.releasesURL == nil)
    }

    @Test func outdatedSituationSurfacesFlagShortfallForPreRedesignDevBuild() throws {
        let devVersion = "\(MetabRequirement.minimum).dev12"
        let expectedShortfall = try #require(MetabRequirement.flagShortfall(devVersion))
        let tried = [
            CandidateOutcome(path: "\(home)/.local/bin/metab", source: .localBin, result: .tooOld(version: devVersion)),
        ]
        let prompt = StartupSetupPrompt(tried: tried, home: home)
        #expect(prompt.situation
            == .outdated(foundVersion: devVersion, path: "~/.local/bin/metab", shortfall: expectedShortfall))
        #expect(prompt.leadText.contains(devVersion))
        #expect(prompt.leadText.contains(expectedShortfall))
        #expect(prompt.leadText.contains(MetabRequirement.minimum))
        #expect(prompt.leadText.contains("Settings"))
        #expect(prompt.leadText.contains("uv"))
        #expect(prompt.releasesURL == nil)
    }

    @Test func untrustedCandidateProducesUnavailableWithoutAppUpdateHint() {
        let reason = "/opt/homebrew/bin is writable by its group"
        let tried = [
            CandidateOutcome(path: "\(home)/.local/bin/metab", source: .localBin, result: .missing),
            CandidateOutcome(path: "/opt/homebrew/bin/metab", source: .homebrew, result: .untrusted(reason)),
        ]
        let prompt = StartupSetupPrompt(tried: tried, home: home, minimum: "0.19.0", minimumIsReleased: true)
        #expect(prompt.situation == .unavailable(
            summary: "Automatic discovery skipped /opt/homebrew/bin/metab: \(reason).",
            suggestAppUpdate: false))
        #expect(prompt.headline == "Metabrowser could not use the installed metab CLI")
        #expect(prompt.leadText.contains("Settings"))
        #expect(prompt.leadText.contains("uv"))
        #expect(prompt.detailText == "Automatic discovery skipped /opt/homebrew/bin/metab: \(reason).")
        #expect(prompt.releasesURL == nil)
    }

    @Test func rejectedCandidateSuggestsAppUpdateAndLinksGitHubReleases() {
        let untrustedFirst = [
            CandidateOutcome(path: "/opt/homebrew/bin/metab", source: .homebrew, result: .untrusted("group writable")),
            CandidateOutcome(path: "\(home)/.local/bin/metab", source: .localBin, result: .rejected("unexpected output")),
        ]
        let prompt = StartupSetupPrompt(tried: untrustedFirst, home: home, minimum: "0.19.0", minimumIsReleased: true)
        #expect(prompt.situation == .unavailable(
            summary: "~/.local/bin/metab could not be used: unexpected output.",
            suggestAppUpdate: true))
        #expect(prompt.headline == "Metabrowser could not use the installed metab CLI")
        #expect(prompt.leadText.contains("GitHub Releases"))
        #expect(prompt.detailText == "~/.local/bin/metab could not be used: unexpected output.")
        #expect(prompt.releasesURL == ProjectLinks.releases)
    }

    @Test func sanitizesControlAndBidiCharactersInCandidateMetadata() {
        let dirtyPath = "\(home)/bin\u{1B}[31m\nfake/metab"
        let dirtyReason = "bad\u{0000}\u{202E}\noutput"
        let rejected = StartupSetupPrompt(
            tried: [CandidateOutcome(path: dirtyPath, source: .loginShell, result: .rejected(dirtyReason))],
            home: home, minimum: "0.19.0", minimumIsReleased: true)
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
            home: home, minimum: "0.19.0", minimumIsReleased: true)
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
