import Foundation
import Testing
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
        let upToDate = UpdateReport(
            status: "up_to_date",
            remoteStatus: "ok",
            checkedAt: "2027-01-01T12:00:00Z",
            cli: .init(installed: "0.22.0", appMinimum: "0.22.0", latest: "0.22.0", behindAppMinimum: false, updateAvailable: false),
            app: .init(installed: "0.3.3", cliMinimum: "0.2.0", latest: "0.3.3", behindCLIMinimum: false, updateAvailable: false),
            recommendations: [])

        // First launch of a new version when everything is current: calm Welcome with docs + website links.
        let firstLaunch = try #require(
            StartupSetupPrompt.welcome(appVersion: "0.3.3", report: upToDate, isFirstLaunchOfVersion: true))
        #expect(firstLaunch.situation == .welcome)
        #expect(firstLaunch.headline == "Welcome to Metabrowser 0.3.3")
        #expect(firstLaunch.leadText == "Metabrowser and metab are up to date.")
        #expect(firstLaunch.docsURL == ProjectLinks.docs)
        #expect(firstLaunch.websiteURL == ProjectLinks.website)
        #expect(firstLaunch.primaryActionLabel == "Continue")
        #expect(firstLaunch.secondaryActionLabel == nil)
        #expect(firstLaunch.actionSections.isEmpty)

        // Subsequent normal launches when current: no modal interruption.
        #expect(StartupSetupPrompt.welcome(appVersion: "0.3.3", report: upToDate, isFirstLaunchOfVersion: false) == nil)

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
}
