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
        #expect(firstLaunch.headline == "Welcome to Metabrowser 0.3.3")
        #expect(firstLaunch.leadText == "Metabrowser and metab are up to date.")
        #expect(firstLaunch.docsURL == ProjectLinks.docs)
        #expect(firstLaunch.websiteURL == ProjectLinks.website)
        #expect(firstLaunch.primaryActionLabel == "Continue")
        #expect(firstLaunch.secondaryActionLabel == nil)
        #expect(firstLaunch.actionSections.isEmpty)

        // Subsequent normal launches when current: no modal interruption.
        #expect(StartupSetupPrompt.welcome(appVersion: "0.3.3", report: upToDate, isFirstLaunchOfVersion: false) == nil)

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
        #expect(returningPrompt.actionSections.map(\.id) == ["app_update", "cli_minimum"])
        #expect(returningPrompt.actionSections[0].buttonTitle == "Open metabrowser.dev")
        #expect(returningPrompt.actionSections[1].buttonTitle == "Open CLI Setup")
        #expect(returningPrompt.primaryTarget == .openWebsite(ProjectLinks.website))
        #expect(returningPrompt.secondaryActionLabel == "Not Now")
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
