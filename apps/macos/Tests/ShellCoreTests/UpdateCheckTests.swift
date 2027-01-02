import Foundation
import Testing
@testable import Metabrowser
@testable import ShellCore

@Suite struct UpdateCheckTests {
    @Test func welcomeStoreTracksLastWelcomedAppVersionPerSuite() {
        let suiteName = "shellcore-welcome-\(UUID().uuidString)"
        let defaults = UserDefaults(suiteName: suiteName)!
        defer { defaults.removePersistentDomain(forName: suiteName) }

        let store = WelcomeStore(defaults: defaults)
        #expect(store.lastWelcomedAppVersion == nil)
        #expect(store.isFirstLaunchOfVersion("0.3.2"))
        #expect(!store.isFirstLaunchOfVersion(nil))
        #expect(!store.isFirstLaunchOfVersion(""))

        store.markWelcomed("0.3.2")
        #expect(store.lastWelcomedAppVersion == "0.3.2")
        #expect(!store.isFirstLaunchOfVersion("0.3.2"))
        #expect(store.isFirstLaunchOfVersion("0.3.3"))
    }

    @Test func unifiedWelcomeFlowHandlesFirstLaunchReturningAndPrioritizedUpdates() throws {
        let currentReport = UpdateReport(
            status: "up_to_date",
            remoteStatus: "ok",
            checkedAt: "2027-01-01T12:00:00Z",
            cli: .init(installed: "0.22.0", appMinimum: "0.22.0", latest: "0.22.0", behindAppMinimum: false, updateAvailable: false),
            app: .init(installed: "0.3.3", cliMinimum: "0.2.0", latest: "0.3.3", behindCLIMinimum: false, updateAvailable: false),
            recommendations: [])

        // First launch of a new version when everything is current: calm Welcome pointing
        // users to Settings… (⌘,) and the Help menu instead of external website/doc links.
        let firstLaunch = try #require(
            StartupSetupPrompt.welcome(appVersion: "0.3.3", report: currentReport, isFirstLaunchOfVersion: true))
        #expect(firstLaunch.situation == .welcome)
        #expect(firstLaunch.headline == "Welcome to Metabrowser 0.3.3")
        #expect(firstLaunch.leadText == "Metabrowser and metab are up to date.")
        #expect(firstLaunch.setupGuideURL == nil)
        #expect(firstLaunch.releasesURL == nil)
        #expect(firstLaunch.guidanceNotes == StartupSetupPrompt.welcomeGuidanceNotes)
        let combinedGuidance = firstLaunch.guidanceNotes.joined(separator: " ")
        #expect(combinedGuidance.contains("metab CLI"))
        #expect(combinedGuidance.contains("Settings…"))
        #expect(combinedGuidance.contains("⌘,"))
        #expect(combinedGuidance.contains("website"))
        #expect(combinedGuidance.contains("documentation"))
        #expect(combinedGuidance.contains("Help menu"))
        #expect(!combinedGuidance.contains("http"))
        #expect(firstLaunch.primaryActionLabel == "Continue")
        #expect(firstLaunch.secondaryActionLabel == nil)
        #expect(firstLaunch.actionSections.isEmpty)

        // Subsequent normal launches when current: no modal interruption.
        #expect(StartupSetupPrompt.welcome(appVersion: "0.3.3", report: currentReport, isFirstLaunchOfVersion: false) == nil)

        // Optional CLI patch update only: shown on first launch (without duplicate card CTA),
        // suppressed on returning launches so users are not nagged routinely.
        let optionalCLIOnly = UpdateReport(
            status: "update_available",
            remoteStatus: "ok",
            checkedAt: "2027-01-01T12:00:00Z",
            cli: .init(installed: "0.21.0", appMinimum: "0.21.0", latest: "0.21.1", behindAppMinimum: false, updateAvailable: true),
            app: .init(installed: "0.3.3", cliMinimum: "0.2.0", latest: "0.3.3", behindCLIMinimum: false, updateAvailable: false),
            recommendations: [
                .init(
                    id: "cli_update", priority: 3, severity: "optional",
                    title: "Update metab to 0.21.1",
                    summary: "metab 0.21.0 is installed; 0.21.1 is available on PyPI.",
                    action: "Update metab in your terminal or open Settings > CLI Setup.",
                    command: SetupGuide.metabInstallCommand,
                    url: ProjectLinks.installationGuide.absoluteString),
            ])
        let firstOptional = try #require(
            StartupSetupPrompt.welcome(appVersion: "0.3.3", report: optionalCLIOnly, isFirstLaunchOfVersion: true))
        #expect(firstOptional.situation == .welcome)
        #expect(firstOptional.actionSections.isEmpty, "1-recommendation Welcome avoids duplicate CTA buttons")
        #expect(firstOptional.primaryActionLabel == "Open CLI Setup")
        #expect(firstOptional.leadText == "Update metab to 0.21.1")
        #expect(firstOptional.detailText?.contains("0.21.1") == true)
        #expect(firstOptional.guidanceNotes == StartupSetupPrompt.welcomeGuidanceNotes)
        #expect(firstOptional.setupGuideURL == nil && firstOptional.releasesURL == nil)
        #expect(
            StartupSetupPrompt.welcome(appVersion: "0.3.3", report: optionalCLIOnly, isFirstLaunchOfVersion: false) == nil,
            "returning launches do not nag for optional CLI patch updates")

        // Required CLI minimum update pops up even on returning launches.
        let requiredCLIOnly = UpdateReport(
            status: "action_required",
            remoteStatus: "offline",
            checkedAt: nil,
            cli: .init(installed: "0.21.0", appMinimum: "0.22.0", latest: nil, behindAppMinimum: true, updateAvailable: false),
            app: .init(installed: "0.3.4", cliMinimum: "0.2.0", latest: nil, behindCLIMinimum: false, updateAvailable: false),
            recommendations: [
                .init(
                    id: "cli_minimum", priority: 2, severity: "required",
                    title: "Update metab to 0.22.0 or later",
                    summary: "metab 0.21.0 is older than 0.22.0, recommended by this Metabrowser app.",
                    action: "Update metab in your terminal or open Settings > CLI Setup.",
                    command: SetupGuide.metabInstallCommand,
                    url: ProjectLinks.installationGuide.absoluteString),
            ])
        let returningRequired = try #require(
            StartupSetupPrompt.welcome(appVersion: "0.3.4", report: requiredCLIOnly, isFirstLaunchOfVersion: false))
        #expect(returningRequired.situation == .welcome)
        #expect(returningRequired.primaryActionLabel == "Open CLI Setup")
        #expect(returningRequired.actionSections.isEmpty)
        #expect(returningRequired.guidanceNotes.isEmpty)

        // Both native app and CLI outdated: native app update is Priority 1, CLI update is Priority 2.
        let bothOutdated = UpdateReport(
            status: "action_required",
            remoteStatus: "ok",
            checkedAt: "2027-01-01T12:00:00Z",
            cli: .init(installed: "0.20.0", appMinimum: "0.21.0", latest: "0.22.0", behindAppMinimum: true, updateAvailable: true),
            app: .init(installed: "0.3.2", cliMinimum: "0.2.0", latest: "0.3.3", behindCLIMinimum: false, updateAvailable: true),
            recommendations: [
                .init(
                    id: "cli_minimum", priority: 2, severity: "required",
                    title: "Update metab to 0.21.0 or later",
                    summary: "metab 0.20.0 is older than 0.21.0, recommended by this Metabrowser app.",
                    action: "Update metab in your terminal or open Settings > CLI Setup.",
                    command: SetupGuide.metabInstallCommand,
                    url: ProjectLinks.installationGuide.absoluteString),
                .init(
                    id: "app_update", priority: 1, severity: "recommended",
                    title: "Update Metabrowser to 0.3.3",
                    summary: "Metabrowser 0.3.2 is installed; 0.3.3 is available.",
                    action: "Visit https://metabrowser.dev, download the latest disk image, quit Metabrowser, drag it to Applications to replace your current copy, and reopen.",
                    command: nil,
                    url: ProjectLinks.website.absoluteString),
            ])

        let returningPrompt = try #require(
            StartupSetupPrompt.welcome(appVersion: "0.3.2", report: bothOutdated, isFirstLaunchOfVersion: false))
        #expect(returningPrompt.situation == .welcome)
        #expect(returningPrompt.actionSections.map(\.id) == ["app_update", "cli_minimum"])
        #expect(returningPrompt.actionSections[0].buttonTitle == "Open metabrowser.dev")
        #expect(returningPrompt.actionSections[1].buttonTitle == "Open CLI Setup")
        #expect(returningPrompt.primaryTarget == .openWebsite(ProjectLinks.website))
        #expect(returningPrompt.secondaryActionLabel == "Not Now")
        #expect(returningPrompt.guidanceNotes.isEmpty)
    }

    @Test func deferredWelcomePresentsAfterLaunchNoticeCloses() throws {
        var policy = StartupPromptPolicy()
        policy.launchNoticeWillShow()
        let report = UpdateReport(
            status: "up_to_date",
            remoteStatus: "ok",
            checkedAt: "2027-01-01T12:00:00Z",
            cli: .init(installed: "0.22.0", appMinimum: "0.21.0", latest: "0.22.0", behindAppMinimum: false, updateAvailable: false),
            app: .init(installed: "0.3.3", cliMinimum: "0.2.0", latest: "0.3.3", behindCLIMinimum: false, updateAvailable: false),
            recommendations: [])
        let prompt = try #require(
            StartupSetupPrompt.welcome(appVersion: "0.3.3", report: report, isFirstLaunchOfVersion: true))

        #expect(policy.welcomeReady(prompt, isSettingsVisible: false) == .none)
        #expect(policy.deferredPrompt == prompt)
        #expect(policy.launchNoticeDidClose() == .showPrompt(prompt))
    }

    @Test func updateCheckAnswerHidesRawOSAndJSONErrorsFromReaderCopy() {
        let launchFailure = UpdateCheck.answer(
            CommandResult(status: nil, output: [], launchError: "POSIXErrorCode(rawValue: 13): Permission denied"))
        guard case .unreadable(let launchReason, let launchDiag) = launchFailure else {
            Issue.record("expected unreadable for launch error")
            return
        }
        #expect(!launchReason.contains("POSIXErrorCode"))
        #expect(!launchReason.contains(":"))
        #expect(launchDiag?.contains("Permission denied") == true)

        let badJSON = UpdateCheck.answer(CommandResult(status: 0, output: ["not json at all"]))
        guard case .unreadable(let jsonReason, let jsonDiag) = badJSON else {
            Issue.record("expected unreadable for non-JSON output")
            return
        }
        #expect(!jsonReason.contains(":"))
        #expect(jsonDiag != nil)
    }

    @Test func releasesManifestRejectsNonHTTPSBadSchemaAndOversizedPayloads() async {
        let httpResult = await ReleasesManifest.fetch(
            from: URL(string: "http://metabrowser.dev/releases.json")!,
            inherited: [:])
        #expect(httpResult == nil)

        let badSchema = Data(#"{"schema_version":2,"macos":{"latest":"0.3.3","minimum_cli":"0.21.0","download_url":"https://example.com/a.dmg","release_url":"https://example.com/r"},"website_url":"https://metabrowser.dev","docs_url":"https://metabrowser.dev/docs/"}"#.utf8)
        #expect(ReleasesManifest.decodeValidated(badSchema) == nil)

        let oversized = Data(repeating: 0x20, count: ReleasesManifest.maxBytes + 1)
        #expect(ReleasesManifest.decodeValidated(oversized) == nil)

        let whitespaceLatest = Data(#"{"schema_version":1,"macos":{"latest":"   ","minimum_cli":"0.21.0","download_url":"https://example.com/a.dmg","release_url":"https://example.com/r"},"website_url":"https://metabrowser.dev","docs_url":"https://metabrowser.dev/docs/"}"#.utf8)
        #expect(ReleasesManifest.decodeValidated(whitespaceLatest) == nil)

        let trailingGarbage = Data(#"{"schema_version":1,"macos":{"latest":"0.3.3 garbage","minimum_cli":"0.21.0","download_url":"https://example.com/a.dmg","release_url":"https://example.com/r"},"website_url":"https://metabrowser.dev","docs_url":"https://metabrowser.dev/docs/"}"#.utf8)
        #expect(ReleasesManifest.decodeValidated(trailingGarbage) == nil)

        let valid = Data(#"{"schema_version":1,"macos":{"latest":"0.3.3","minimum_cli":"0.21.0","download_url":"https://example.com/a.dmg","release_url":"https://example.com/r"},"website_url":"https://metabrowser.dev","docs_url":"https://metabrowser.dev/docs/"}"#.utf8)
        #expect(ReleasesManifest.decodeValidated(valid)?.macos.latest == "0.3.3")
    }

    @Test func localFallbackWorksWithoutCLIAndWithReleasesManifest() {
        let manifest = ReleasesManifest(
            macos: .init(
                latest: "0.3.3",
                minimumCLI: "0.22.0",
                downloadURL: "https://github.com/jlevy/metabrowser/releases/download/macos-v0.3.3/Metabrowser-0.3.3-arm64.dmg",
                releaseURL: "https://github.com/jlevy/metabrowser/releases/tag/macos-v0.3.3"),
            websiteURL: ProjectLinks.website.absoluteString,
            docsURL: ProjectLinks.docs.absoluteString)

        let noCLI = UpdateReport.localFallback(
            appVersion: "0.3.2",
            installedCLI: nil,
            appMinimumCLI: "0.21.0",
            manifest: manifest)
        #expect(noCLI.hasAppUpdate)
        #expect(noCLI.recommendations.map(\.id) == ["app_update", "cli_minimum"])
        #expect(noCLI.recommendations[0].priority == 1)
        #expect(noCLI.recommendations[1].priority == 2)

        let oldCLI = UpdateReport.localFallback(
            appVersion: "0.3.3",
            installedCLI: "0.21.0",
            appMinimumCLI: "0.22.0",
            manifest: manifest,
            isOffline: true)
        #expect(!oldCLI.hasAppUpdate)
        #expect(oldCLI.cli.behindAppMinimum)
        #expect(oldCLI.recommendations.map(\.id) == ["cli_minimum"])
    }

    @Test func localFallbackAndStartupPromptPreserveDiscoveryStateForOldAppWithoutRunnableCLI() throws {
        let home = "/Volumes/Home"
        let manifest = ReleasesManifest(
            macos: .init(
                latest: "0.3.3",
                minimumCLI: "0.22.0",
                downloadURL: "https://github.com/jlevy/metabrowser/releases/download/macos-v0.3.3/Metabrowser-0.3.3-arm64.dmg",
                releaseURL: "https://github.com/jlevy/metabrowser/releases/tag/macos-v0.3.3"),
            websiteURL: ProjectLinks.website.absoluteString,
            docsURL: ProjectLinks.docs.absoluteString)

        // Old app + too-old CLI (0.21.0 rejected by 0.22.0 app): keeps version 0.21.0 (not "not installed").
        let tooOldTried = [
            CandidateOutcome(path: "\(home)/.local/bin/metab", source: .localBin, result: .tooOld(version: "0.21.0"))
        ]
        let tooOldDiscovered = DiscoveredCLI.classify(setup: nil, tried: tooOldTried)
        #expect(tooOldDiscovered.discoveredVersion == "0.21.0")
        let tooOldOnline = UpdateReport.localFallback(
            appVersion: "0.3.2", discoveredCLI: tooOldDiscovered, appMinimumCLI: "0.22.0", manifest: manifest)
        #expect(tooOldOnline.cli.installed == "0.21.0")
        #expect(tooOldOnline.cli.behindAppMinimum)
        #expect(tooOldOnline.recommendations.map(\.id) == ["app_update", "cli_minimum"])
        #expect(tooOldOnline.recommendations[1].summary.contains("0.21.0"))
        let tooOldPrompt = StartupSetupPrompt(tried: tooOldTried, home: home, minimum: "0.22.0")
        let tooOldEnriched = try #require(tooOldPrompt.withAppUpdate(tooOldOnline))
        #expect(tooOldEnriched.actionSections.map(\.id) == ["app_update", "cli_setup"])
        #expect(tooOldEnriched.primaryTarget == .openWebsite(ProjectLinks.website))

        // Old app + untrusted CLI (both online and offline).
        let untrustedTried = [
            CandidateOutcome(path: "/opt/homebrew/bin/metab", source: .homebrew, result: .untrusted("group-writable folder"))
        ]
        let untrustedDiscovered = DiscoveredCLI.classify(setup: nil, tried: untrustedTried)
        let untrustedOnline = UpdateReport.localFallback(
            appVersion: "0.3.2", discoveredCLI: untrustedDiscovered, appMinimumCLI: "0.22.0", manifest: manifest)
        #expect(untrustedOnline.recommendations.map(\.id) == ["app_update", "cli_minimum"])
        #expect(untrustedOnline.recommendations[1].title.contains("Confirm"))
        let untrustedOffline = UpdateReport.localFallback(
            appVersion: "0.3.2", discoveredCLI: untrustedDiscovered, appMinimumCLI: "0.22.0",
            manifest: nil, isOffline: true)
        #expect(untrustedOffline.remoteStatus == "offline")
        #expect(untrustedOffline.recommendations.map(\.id) == ["cli_minimum"])

        // Old app + missing CLI (online and bad/nil manifest offline).
        let missingOnline = UpdateReport.localFallback(
            appVersion: "0.3.2", discoveredCLI: .missing, appMinimumCLI: "0.22.0", manifest: manifest)
        #expect(missingOnline.recommendations.map(\.id) == ["app_update", "cli_minimum"])
        let missingPrompt = StartupSetupPrompt(tried: [], home: home, minimum: "0.22.0")
        let missingEnriched = try #require(missingPrompt.withAppUpdate(missingOnline))
        #expect(missingEnriched.actionSections.map(\.id) == ["app_update", "cli_setup"])
    }
}

@Suite struct UpdatesLifecycleTests {
    private static let sampleSetup = RuntimeSetup(
        runtime: Runtime(executable: "/opt/metab/bin/metab", version: MetabRequirement.minimum, source: .chosen),
        tools: ToolPaths())
    private static let app = AppIdentity(infoDictionary: [
        "CFBundleName": "Metabrowser",
        "CFBundleShortVersionString": "0.3.2",
    ])

    @Test func invalidatingBeforeScheduledTaskStartsNeverSpawnsMetab() async {
        let model = UpdatesModel()
        var launched = 0
        var eligible: RuntimeSetup? = Self.sampleSetup

        model.check(
            app: Self.app,
            eligible: { eligible },
            refresh: false,
            inherited: [:],
            execute: { _, _ in
                launched += 1
                return CommandResult(status: 0, output: ["{}"])
            },
            fetchManifest: { _ in nil })
        model.invalidate()  // same main-actor turn before Task begins
        await Task.yield()
        await Task.yield()
        #expect(launched == 0)
        #expect(!model.isChecking)
        #expect(model.report == nil)

        // Losing eligibility before Task starts also prevents spawning even without explicit invalidate.
        model.check(
            app: Self.app,
            eligible: { eligible },
            refresh: true,
            inherited: [:],
            execute: { _, _ in
                launched += 1
                return CommandResult(status: 0, output: ["{}"])
            },
            fetchManifest: { _ in nil })
        eligible = nil
        #expect(await eventually { !model.isChecking })
        #expect(launched == 0)
        #expect(model.report == nil)
    }

    @Test func replacingRuntimeWhileCheckIsPendingDiscardsStaleResult() async throws {
        let model = UpdatesModel()
        var eligible: RuntimeSetup? = Self.sampleSetup
        var pending: [CheckedContinuation<CommandResult, Never>] = []
        var completed = 0

        model.check(
            app: Self.app,
            eligible: { eligible },
            refresh: false,
            inherited: [:],
            execute: { _, _ in
                await withCheckedContinuation { pending.append($0) }
            },
            fetchManifest: { _ in nil },
            onComplete: { _ in completed += 1 })

        try #require(await eventually { pending.count == 1 })
        var replacement = Self.sampleSetup
        replacement.runtime.executable = "/opt/new/bin/metab"
        eligible = replacement

        let staleJSON = #"{"schema_version":1,"status":"up_to_date","remote_status":"ok","checked_at":"2027-01-01T12:00:00Z","cli":{"installed":"0.22.0","app_minimum":"0.22.0","latest":"0.22.0","behind_app_minimum":false,"update_available":false,"update_command":"uv tool install metabrowser@latest"},"app":{"installed":"0.3.2","cli_minimum":"0.2.0","latest":"0.3.2","latest_minimum_cli":"0.21.0","behind_cli_minimum":false,"update_available":false,"download_url":null,"release_url":null,"website_url":"https://metabrowser.dev"},"recommendations":[],"remote_errors":[]}"#
        pending[0].resume(returning: CommandResult(status: 0, output: [staleJSON]))

        #expect(await eventually { !model.isChecking })
        #expect(model.report == nil, "stale result from replaced runtime must never be published")
        #expect(model.setup == replacement)
        #expect(completed == 0)
    }

    @Test func cancelAndDrainTaskWaitsForPendingUpdateCleanupBeforeQuit() async throws {
        let model = UpdatesModel()
        var started = false
        var cleanedUp = false

        model.check(
            app: Self.app,
            eligible: { Self.sampleSetup },
            refresh: true,
            inherited: [:],
            execute: { _, _ in
                started = true
                defer { cleanedUp = true }
                try? await Task.sleep(for: .seconds(30))
                return CommandResult(status: nil, output: [], timedOut: true)
            },
            fetchManifest: { _ in nil })

        try #require(await eventually { started })
        // With zero open folders and no font warmup, applicationShouldTerminate drains this task.
        let drainTask = try #require(model.cancelAndDrainTask())
        #expect(!model.isChecking)
        await drainTask.value
        #expect(cleanedUp, "quit must wait for the cancelled update task to finish cleanup")
        #expect(model.report == nil)
    }
}
