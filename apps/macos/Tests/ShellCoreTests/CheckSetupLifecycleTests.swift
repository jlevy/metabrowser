import Foundation
import Testing
@testable import Metabrowser
@testable import ShellCore

@Suite struct CheckSetupLifecycleTests {
    private final class Fixture {
        let model = CheckSetupModel()
        let app = AppIdentity(infoDictionary: ["CFBundleName": "Metabrowser"])
        var eligible: RuntimeSetup? = RuntimeSetup(
            runtime: Runtime(executable: "/opt/metab", version: MetabRequirement.minimum, source: .chosen),
            tools: ToolPaths())
        var commands: [LaunchSpec] = []
        var pending: [CheckedContinuation<CommandResult, Never>] = []

        func refresh() {
            model.refresh(
                app: app, inherited: [:], appBundle: "/Applications/Metabrowser.app",
                eligible: { [self] in eligible },
                execute: { [self] spec, _ in
                    commands.append(spec)
                    return await withCheckedContinuation { pending.append($0) }
                })
        }

        func finish(_ index: Int) {
            pending[index].resume(returning: CommandResult(status: 0, output: [#"{"ok":true,"checks":[]}"#]))
        }
    }

    @Test func anIneligibleRuntimeDoesNotStartDoctor() {
        let fixture = Fixture()
        fixture.eligible = nil
        fixture.refresh()
        #expect(fixture.commands.isEmpty)
        #expect(!fixture.model.isRunning)
        #expect(!fixture.model.hasRuntime)
        #expect(fixture.model.launchSpec == nil)
    }

    @Test func withholdingBeforeTheScheduledTaskStartsNeverSpawnsTheRuntime() async {
        let fixture = Fixture()
        fixture.refresh()
        fixture.model.withholdUnless(nil, app: fixture.app)  // the same actor turn, before Task can start
        await Task.yield()
        await Task.yield()
        #expect(fixture.commands.isEmpty)
        // Let a broken implementation finish too, rather than leak its continuation.
        if !fixture.pending.isEmpty { fixture.finish(0) }
    }

    @Test func eligibilityLostBeforeTheScheduledTaskStartsNeverSpawnsTheRuntime() async {
        let fixture = Fixture()
        fixture.refresh()
        fixture.eligible = nil  // no observer ran; the task must check again itself
        #expect(await eventually { !fixture.model.isRunning })
        #expect(fixture.commands.isEmpty)
        if !fixture.pending.isEmpty { fixture.finish(0) }
    }

    @Test func aNewlyValidatedRuntimeReplacesTheWithheldRuntimeWithoutAnOldReport() {
        let fixture = Fixture()
        let old = fixture.eligible
        fixture.model.withholdUnless(old, app: fixture.app)
        fixture.model.answer = .report(DoctorReport(ok: true, rows: [], hasChecks: true))
        fixture.model.withholdUnless(nil, app: fixture.app)
        #expect(!fixture.model.hasRuntime)
        #expect(fixture.model.header.first?.contains(fixture.app.name) == true)
        var replacement = old!
        replacement.runtime.executable = "/opt/replacement/metab"
        fixture.model.withholdUnless(replacement, app: fixture.app)
        #expect(fixture.model.hasRuntime)
        #expect(fixture.model.setup == replacement)
        #expect(fixture.model.header.last?.contains(replacement.runtime.executable) == true)
        #expect(fixture.model.answer == nil)
        #expect(fixture.model.launchSpec == nil)
        #expect(!fixture.model.isRunning)
    }

    @Test func aNoRuntimeReportPreservesRowBoundariesAndMakesInvisiblePathsVisible() throws {
        let fixture = Fixture()
        fixture.model.withholdUnless(fixture.eligible, app: fixture.app)
        fixture.model.withholdUnless(nil, app: fixture.app)
        let runtime = RuntimeModel()
        runtime.tried = [
            CandidateOutcome(path: "/opt/tab\tmetab", source: .chosen, result: .rejected("invalid\u{202E}version")),
            CandidateOutcome(path: "/opt/metab", source: .localBin, result: .missing),
        ]
        runtime.notice = "Rejected /opt/tab\tmetab"
        let view = CheckSetupView(model: fixture.model, runtime: runtime, actions: .init(refresh: {}), openSetup: {})
        let text = try #require(view.reportText)
        #expect(text.contains(fixture.app.name))
        #expect(text.contains("/opt/tab\u{FFFD}metab: invalid\u{FFFD}version\n/opt/metab: not found"))
        #expect(text.contains("Runtime notice: Rejected /opt/tab\u{FFFD}metab"))
        #expect(!text.contains("\t"))
        #expect(!text.contains("\u{202E}"))
    }

    @Test func withholdingCancelsImmediatelyAndALateResultCannotReplaceANewRun() async throws {
        let fixture = Fixture()
        fixture.refresh()
        try #require(await eventually { fixture.pending.count == 1 })
        fixture.model.withholdUnless(nil, app: fixture.app)
        #expect(!fixture.model.isRunning)
        #expect(fixture.model.answer == nil)
        #expect(fixture.model.text == nil)
        #expect(fixture.model.launchSpec == nil)
        fixture.refresh()  // the same executable has been validated again
        try #require(await eventually { fixture.pending.count == 2 })
        fixture.finish(0)
        await Task.yield()
        #expect(fixture.model.isRunning, "the cancelled run cannot finish its replacement")
        #expect(fixture.model.answer == nil)
        fixture.finish(1)
        try #require(await eventually { fixture.model.answer != nil })
        #expect(!fixture.model.isRunning)
        #expect(fixture.commands.count == 2)
    }

    @Test func aResultRechecksEligibilityEvenWithoutAChangeNotification() async throws {
        let fixture = Fixture()
        fixture.refresh()
        try #require(await eventually { fixture.pending.count == 1 })
        fixture.eligible = nil
        fixture.finish(0)
        try #require(await eventually { !fixture.model.isRunning })
        #expect(fixture.model.answer == nil)
        #expect(!fixture.model.hasRuntime)
    }

    @Test func withholdingDuringAChoiceInvalidatesTheDisplayedReportSynchronously() async throws {
        let fixture = Fixture()
        let selection = RuntimeSelection(
            settings: RuntimeSettings(defaults: UserDefaults(suiteName: "doctor-choice-\(UUID().uuidString)")!),
            setup: fixture.eligible)
        let choice = selection.startChoice()
        fixture.model.setup = fixture.eligible
        fixture.model.answer = .report(DoctorReport(ok: true, rows: [], hasChecks: true))
        let operations = RuntimeOperations(
            selection: selection,
            work: .init(discover: { DiscoveryReport(setup: nil, tried: []) },
                        validate: { _, _ in (nil, .missing) }, tools: { _ in ToolPaths() }))
        operations.onChange = { fixture.model.withholdUnless(selection.launchableSetup, app: fixture.app) }
        operations.beginRecheck()
        #expect(selection.isChoosing, "the existing choice keeps its ticket")
        #expect(selection.launchableSetup == nil)
        #expect(fixture.model.answer == nil, "withholding is observable before the choice returns")
        #expect(fixture.model.setup == nil)
        _ = selection.finishChoice(choice, path: "/opt/other", result: .valid(version: MetabRequirement.minimum)) { _ in
            ToolPaths()
        }
    }

    @Test func attentionExcludesNeutralInfoRows() {
        let offlineOnly = DoctorReport(
            ok: true,
            rows: [
                .init(id: "git", title: "Git", state: .ok, summary: "fine"),
                .init(id: "github", title: "GitHub CLI", state: .info, summary: "Offline."),
            ],
            hasChecks: true)
        #expect(CheckSetupView.attention(offlineOnly) == nil)

        let mixed = DoctorReport(
            ok: true,
            rows: [
                .init(id: "git", title: "Git", state: .warning, summary: "old"),
                .init(id: "github", title: "GitHub CLI", state: .info, summary: "Offline."),
            ],
            hasChecks: true)
        #expect(CheckSetupView.attention(mixed) == "Needs a look: Git (warning).")
    }

    /// Re-resolving tools before running Doctor picks up a `gh` installed in Terminal since
    /// initial discovery so `metab doctor --json` sees the new directory on `PATH` immediately.
    @Test func runDoctorAgainReResolvesNewlyInstalledGhIntoDoctorPath() async throws {
        let tempRoot = FileManager.default.temporaryDirectory
            .appending(path: "doctor-re-resolve-\(UUID().uuidString)", directoryHint: .isDirectory)
        let brewBin = tempRoot.appending(path: "homebrew/bin", directoryHint: .isDirectory)
        try FileManager.default.createDirectory(at: brewBin, withIntermediateDirectories: true)
        defer { try? FileManager.default.removeItem(at: tempRoot) }

        let tempRootPath = tempRoot.path(percentEncoded: false)
        let rawBrewBinPath = brewBin.path(percentEncoded: false)
        let brewBinPath = rawBrewBinPath.hasSuffix("/") ? String(rawBrewBinPath.dropLast()) : rawBrewBinPath
        let ghURL = brewBin.appending(path: "gh")
        let initialSetup = RuntimeSetup(
            runtime: Runtime(executable: "/opt/metab", version: MetabRequirement.minimum, source: .chosen),
            tools: ToolPaths(git: "/usr/bin/git", gh: nil))
        let selection = RuntimeSelection(
            settings: RuntimeSettings(defaults: UserDefaults(suiteName: "doctor-tools-\(UUID().uuidString)")!),
            setup: initialSetup)
        let app = AppIdentity(infoDictionary: ["CFBundleName": "Metabrowser"])
        let model = CheckSetupModel()
        let operations = RuntimeOperations(
            selection: selection,
            work: .init(
                discover: { DiscoveryReport(setup: nil, tried: []) },
                validate: { _, _ in (nil, .missing) },
                tools: { saved in
                    let env = DiscoveryEnvironment(
                        home: tempRootPath,
                        environment: [:],
                        saved: nil,
                        shell: nil,
                        isExecutable: { path in
                            guard path == "/usr/bin/git" || path.hasPrefix(tempRootPath) else { return false }
                            return FileManager.default.isExecutableFile(atPath: path)
                        },
                        canonicalPath: { $0 },
                        run: { _, _ in CommandResult(status: 0, output: []) })
                    return RuntimeDiscovery.resolveTools(
                        in: env,
                        loginPath: [brewBinPath],
                        keeping: saved)
                }))
        operations.onChange = { model.withholdUnless(selection.launchableSetup, app: app) }

        // Before `gh` is installed, refreshTools reports no change and PATH omits brewBin.
        #expect(!operations.refreshTools())
        #expect(selection.setup?.tools.gh == nil)

        // Simulate installing `gh` in Terminal, then clicking Run Doctor Again.
        try "#!/bin/sh\nexit 0\n".write(to: ghURL, atomically: true, encoding: .utf8)
        try FileManager.default.setAttributes([.posixPermissions: 0o755], ofItemAtPath: ghURL.path(percentEncoded: false))

        #expect(operations.refreshTools())
        #expect(selection.setup?.tools.gh == ghURL.path(percentEncoded: false))

        let specs = Recorder<LaunchSpec>()
        model.refresh(
            app: app,
            inherited: [:],
            appBundle: "/Applications/Metabrowser.app",
            eligible: { operations.launchableSetup() },
            execute: { spec, _ in
                specs.append(spec)
                return CommandResult(status: 0, output: [#"{"ok":true,"checks":[]}"#])
            })
        try #require(await eventually { specs.all.count == 1 && !model.isRunning })
        let pathEntries = specs.all[0].environment["PATH"]?.split(separator: ":").map(String.init) ?? []
        #expect(pathEntries.contains(brewBinPath))
    }

    /// `refreshTools` must never mutate or persist a runtime that is unverified or while a
    /// search/choice/recheck operation is already in flight.
    @Test func refreshToolsSkipsWhenRuntimeIsUnverifiedOrBusy() {
        let initial = RuntimeSetup(
            runtime: Runtime(executable: "/opt/metab", version: MetabRequirement.minimum, source: .chosen),
            tools: ToolPaths(git: "/usr/bin/git", gh: nil))
        let selection = RuntimeSelection(
            settings: RuntimeSettings(defaults: UserDefaults(suiteName: "doctor-guard-\(UUID().uuidString)")!),
            setup: initial)
        let upgradedTools = ToolPaths(git: "/usr/bin/git", gh: "/opt/homebrew/bin/gh")

        // Unverified runtime: refused.
        selection.markUnverified()
        #expect(selection.isUnverified)
        #expect(!selection.refreshTools { _ in upgradedTools })
        #expect(selection.setup?.tools.gh == nil)

        // Busy (search in flight): refused.
        let clean = RuntimeSelection(
            settings: RuntimeSettings(defaults: UserDefaults(suiteName: "doctor-busy-\(UUID().uuidString)")!),
            setup: initial)
        _ = clean.startSearch()
        #expect(clean.isBusy)
        #expect(!clean.refreshTools { _ in upgradedTools })
        #expect(clean.setup?.tools.gh == nil)
    }

    /// Adopting a runtime via Choose metab… (`.choice`) or in-place upgrade (`.recheck`)
    /// re-runs Doctor when CLI Setup or Check Setup is visible, not only after `.search`.
    @Test func choiceAndRecheckAdoptionReRunDoctorWhenSetupTabIsVisible() async throws {
        #expect(AppDelegate.shouldRefreshDoctorOnAdoption(isSettingsVisible: true, selectedTab: .cliSetup))
        #expect(AppDelegate.shouldRefreshDoctorOnAdoption(isSettingsVisible: true, selectedTab: .checkSetup))
        #expect(!AppDelegate.shouldRefreshDoctorOnAdoption(isSettingsVisible: true, selectedTab: .general))
        #expect(!AppDelegate.shouldRefreshDoctorOnAdoption(isSettingsVisible: false, selectedTab: .cliSetup))
        #expect(!AppDelegate.shouldRefreshDoctorOnAdoption(isSettingsVisible: true, selectedTab: nil))

        let initial = RuntimeSetup(
            runtime: Runtime(executable: "/opt/v1/metab", version: MetabRequirement.minimum, source: .chosen),
            tools: ToolPaths(git: "/usr/bin/git", gh: nil))
        let selection = RuntimeSelection(
            settings: RuntimeSettings(defaults: UserDefaults(suiteName: "doctor-adopt-\(UUID().uuidString)")!),
            setup: initial)
        let app = AppIdentity(infoDictionary: ["CFBundleName": "Metabrowser"])
        let model = CheckSetupModel()
        let ranFor = Recorder<String>()
        let operations = RuntimeOperations(
            selection: selection,
            work: .init(
                discover: { DiscoveryReport(setup: nil, tried: []) },
                validate: { path, _ in
                    let version = path == "/opt/v2/metab" ? "0.99.0" : MetabRequirement.minimum
                    return (nil, .valid(version: version))
                },
                tools: { _ in ToolPaths(git: "/usr/bin/git", gh: "/opt/homebrew/bin/gh") }))
        operations.onChange = { model.withholdUnless(selection.launchableSetup, app: app) }
        operations.onFinish = { finish in
            guard case .adopted = finish.outcome,
                AppDelegate.shouldRefreshDoctorOnAdoption(isSettingsVisible: true, selectedTab: .cliSetup)
            else { return }
            model.refresh(
                app: app, inherited: [:], appBundle: "/Applications/Metabrowser.app",
                eligible: { operations.launchableSetup() },
                execute: { spec, _ in
                    ranFor.append(spec.executable)
                    return CommandResult(status: 0, output: [#"{"ok":true,"checks":[]}"#])
                })
        }

        // 1. Choose metab… (.choice) triggers Doctor for the newly chosen executable.
        await operations.choose("/opt/v2/metab")
        try #require(await eventually { ranFor.all == ["/opt/v2/metab"] && !model.isRunning })

        // 2. In-place upgrade (.recheck) triggers Doctor again for the updated runtime.
        operations.beginRecheck()
        try #require(await eventually { ranFor.all == ["/opt/v2/metab", "/opt/v2/metab"] && !model.isRunning })
    }
}
