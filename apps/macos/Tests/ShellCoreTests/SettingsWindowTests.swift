import AppKit
import Foundation
import SwiftUI
import Testing
@testable import Metabrowser
@testable import ShellCore

/// Metabrowser > Settings…: its tabs, the plugin list, and the setup report, in a real
/// window, with its toolbar clicked as a person clicks it.
///
/// The setup report keeps its selectable raw presentation alongside structured checks;
/// explanations wrap, paths keep one line, and content scrolls in the chosen viewport.
@Suite(.serialized) struct SettingsWindowTests {
    /// What `metab --plugins --json` prints, cut to three plugins and the keys the app reads:
    /// an object whose braces stand on lines of their own (`JSONAnswer`), as
    /// `tests/golden/app-contract.txt` pins it.
    nonisolated static let inventory = [
        "{",
        #"  "plugins": ["#,
        #"    {"name": "agents", "display_name": "Agent Session Browser", "version": "0.0.1", "source": "builtin", "static_root": "/opt/metab/lib/metabrowser/builtin_plugins/agents", "requires": ["structured"]},"#,
        #"    {"name": "binary", "display_name": "Binary", "version": "0.0.1", "source": "builtin", "static_root": "/opt/metab/lib/metabrowser/builtin_plugins/binary", "requires": []},"#,
        #"    {"name": "sqlite", "display_name": "SQLite", "version": "0.0.1", "source": "builtin", "static_root": "/opt/metab/lib/metabrowser/builtin_plugins/sqlite", "requires": ["table"]}"#,
        "  ],",
        #"  "errors": []"#,
        "}",
    ]

    nonisolated static let setup = RuntimeSetup(
        runtime: Runtime(executable: "/opt/metab/bin/metab", version: MetabRequirement.minimum, source: .chosen),
        tools: ToolPaths(git: "/opt/git/bin/git"))

    struct Fixture {
        let controller: SettingsWindowController
        let window: NSWindow
        let app: AppIdentity
        let runtime: RuntimeModel
        let plugins: PluginListModel
        let checkSetup: CheckSetupModel
        let updates: UpdatesModel
        let runs: Recorder<LaunchSpec>
        let openedPlugins: Recorder<URL>
        let openedCache: Recorder<Bool>
        let openedLogs: Recorder<Bool>
        let cacheDirectory: URL
        let logsDirectory: URL
        var shown: [SettingsTab] { shownRecorder.all }
        let shownRecorder: Recorder<SettingsTab>
    }

    private func fixture(
        setup: RuntimeSetup? = Self.setup,
        cacheDirectory: URL = URL(filePath: "/Volumes/Home/.cache/metabrowser", directoryHint: .isDirectory),
        logsDirectory: URL = URL(filePath: "/Volumes/Home/Library/Logs/Metabrowser", directoryHint: .isDirectory),
        inventory: [String] = Self.inventory,
        pluginStatus: Int32 = 0
    ) async -> Fixture {
        await runAppKitEventLoop()
        let app = AppIdentity(infoDictionary: [
            "CFBundleName": "Metabrowser",
            "CFBundleShortVersionString": "0.2.0",
            AppIdentity.variantKey: "release",
        ])
        let runs = Recorder<LaunchSpec>()
        let openedPlugins = Recorder<URL>()
        let openedCache = Recorder<Bool>()
        let openedLogs = Recorder<Bool>()
        let runtime = RuntimeModel()
        runtime.setup = setup
        let plugins = PluginListModel(run: { spec, _ in
            runs.append(spec)
            return CommandResult(status: pluginStatus, output: inventory)
        }, environment: { [:] })
        let checkSetup = CheckSetupModel()
        checkSetup.setup = setup
        checkSetup.launchSpec = setup.map {
            DoctorRun.spec(setup: $0, inherited: [:], appBundle: "/Applications/Metabrowser Dev.app")
        }
        let updates = UpdatesModel()
        let controller = SettingsWindowController(
            runtime: runtime, runtimeActions: RuntimeActions(refresh: {
                var found = runtime.setup
                found?.tools.fdu = "/Volumes/Home/.local/bin/fdu"
                runtime.setup = found
                plugins.refresh(found)
            }, choose: {}),
            plugins: plugins, checkSetup: checkSetup, checkSetupActions: CheckSetupActions(refresh: {}),
            updates: updates,
            folders: SettingsFolders(
                cacheDirectory: cacheDirectory,
                logsDirectory: logsDirectory,
                openBuiltinPlugins: { openedPlugins.append($0) },
                openCacheFolder: { openedCache.append(true) },
                openLogsFolder: { openedLogs.append(true) }),
            app: app)
        let shown = Recorder<SettingsTab>()
        controller.onShow = { shown.append($0) }
        controller.window?.animationBehavior = .none
        return Fixture(
            controller: controller, window: controller.window!, app: app, runtime: runtime, plugins: plugins,
            checkSetup: checkSetup, updates: updates, runs: runs, openedPlugins: openedPlugins, openedCache: openedCache,
            openedLogs: openedLogs, cacheDirectory: cacheDirectory, logsDirectory: logsDirectory,
            shownRecorder: shown)
    }

    /// A button or toolbar tab titled `label`, found as assistive apps find it.
    private func tab(_ label: String, in window: NSWindow) -> NSAccessibilityProtocol? {
        var found: NSAccessibilityProtocol?
        func visit(_ element: Any) {
            guard found == nil, let element = element as? NSAccessibilityProtocol else { return }
            if element.accessibilityTitle() == label || element.accessibilityLabel() == label,
                [.button, .radioButton].contains(element.accessibilityRole())
            {
                found = element
                return
            }
            for child in element.accessibilityChildren() ?? [] { visit(child) }
        }
        visit(window)
        return found
    }

    /// Presses `tab` as VoiceOver and Full Keyboard Access press it, which runs the click
    /// its button runs for a mouse (`NSButtonCell.performClick`), wherever the window is on
    /// screen and wherever the pointer is.
    private func click(_ tab: NSAccessibilityProtocol?) throws {
        // The toolbar's item viewer answers false but selects its tab; each test checks the
        // tab it expects.
        _ = try #require(tab, "no such tab").accessibilityPerformPress()
    }

    private func views<T: NSView>(_ type: T.Type, in view: NSView?) -> [T] {
        guard let view else { return [] }
        return ((view as? T).map { [$0] } ?? []) + view.subviews.flatMap { views(type, in: $0) }
    }

    @Test func aClickOnThePluginsTabListsThePlugins() async throws {
        let fixture = await fixture()
        let window = fixture.window
        fixture.controller.show(.cliSetup)
        defer { window.orderOut(nil) }
        #expect(await eventually(within: .seconds(10)) { tab("Plugins", in: window) != nil })
        let initialFrame = window.frame
        // CLI Setup alone does not run plugin discovery.
        try? await Task.sleep(for: .milliseconds(200))
        #expect(fixture.runs.all.isEmpty)
        #expect(fixture.plugins.answer == nil)

        try click(tab("Plugins", in: window))
        #expect(await eventually(within: .seconds(10)) { fixture.controller.selected == .plugins })
        #expect(await eventually(within: .seconds(10)) { fixture.plugins.answer != nil })
        #expect(fixture.shown.last == .plugins)
        guard case .inventory(let listed) = fixture.plugins.answer else {
            Issue.record("the pane did not list the plugins: \(String(describing: fixture.plugins.answer))")
            return
        }
        #expect(listed.plugins.map(\.name) == ["agents", "binary", "sqlite"])
        #expect(fixture.runs.all.map(\.arguments) == [PluginInventory.arguments])
        #expect(fixture.runs.all.first?.executable == Self.setup.runtime.executable)
        #expect(window.frame == initialFrame, "discovering a list keeps the chosen viewport")
        #expect(window.title == "Plugins")

        // Switching across CLI Setup, Folders, and Plugins reuses the cached list; Refresh discovers again.
        try click(tab("CLI Setup", in: window))
        #expect(await eventually(within: .seconds(10)) { fixture.controller.selected == .cliSetup })
        try click(tab("Folders", in: window))
        #expect(await eventually(within: .seconds(10)) { fixture.controller.selected == .folders })
        try click(tab("Plugins", in: window))
        #expect(await eventually(within: .seconds(10)) { fixture.controller.selected == .plugins })
        #expect(fixture.runs.all.count == 1)
        // SwiftUI exposes the pane's buttons only to assistive apps. Exercise
        // the Refresh action from the actual view the toolbar selected.
        let tabs = try #require(window.contentViewController as? NSTabViewController)
        let selected = tabs.tabViewItems[tabs.selectedTabViewItemIndex]
        let pane = try #require(selected.viewController as? NSHostingController<PluginsView>)
        pane.rootView.refresh()
        try #require(await eventually(within: .seconds(10)) { fixture.runs.all.count == 2 && fixture.plugins.answer != nil })
        let refreshed = try #require(fixture.runs.all.last)
        #expect(refreshed.environment["PATH"]?.split(separator: ":").contains("/Volumes/Home/.local/bin") == true)
    }

    @Test func foldersTabShowsPluginsCacheAndLogsAcrossRuntimeStates() async throws {
        let fixture = await fixture()
        let window = fixture.window
        let expectedPlugins = "/opt/metab/lib/metabrowser/builtin_plugins"
        let expectedCache = "/Volumes/Home/.cache/metabrowser"
        let expectedLogs = "/Volumes/Home/Library/Logs/Metabrowser"
        let view = FoldersSettingsView(
            runtime: fixture.runtime, plugins: fixture.plugins,
            folders: SettingsFolders(
                cacheDirectory: fixture.cacheDirectory,
                logsDirectory: fixture.logsDirectory,
                openBuiltinPlugins: { fixture.openedPlugins.append($0) },
                openCacheFolder: { fixture.openedCache.append(true) },
                openLogsFolder: { fixture.openedLogs.append(true) }))

        // Showing CLI Setup alone never triggers plugin discovery.
        fixture.controller.show(.cliSetup)
        defer { window.orderOut(nil) }
        try? await Task.sleep(for: .milliseconds(200))
        #expect(fixture.runs.all.isEmpty)

        // Before discovery starts for the active runtime, status is locating (never unavailable).
        #expect(view.builtinPluginsStatus == .locating)
        #expect(view.builtinPluginsDirectory == nil)
        view.openBuiltinPlugins()
        #expect(fixture.openedPlugins.all.isEmpty)

        fixture.controller.show(.folders)
        #expect(await eventually(within: .seconds(10)) {
            let paths = Set(views(NSTextField.self, in: window.contentView).map(\.stringValue))
            return paths.contains(expectedPlugins) && paths.contains(expectedCache) && paths.contains(expectedLogs)
        })
        #expect(view.builtinPluginsStatus == .directory(URL(filePath: expectedPlugins, directoryHint: .isDirectory)))
        view.openBuiltinPlugins()
        #expect(fixture.openedPlugins.all.map { $0.path(percentEncoded: false) } == [expectedPlugins + "/"])

        // Switching runtimes enters locating and withholds the previous runtime's plugins folder.
        var replacement = Self.setup
        replacement.runtime.executable = "/opt/other/bin/metab"
        fixture.runtime.setup = replacement
        #expect(view.builtinPluginsStatus == .locating)
        #expect(view.builtinPluginsDirectory == nil)
        view.openBuiltinPlugins()
        #expect(fixture.openedPlugins.all.count == 1)

        // When plugin discovery fails, status settles to unavailable and opening stays disabled.
        let failed = await self.fixture(inventory: ["boom"], pluginStatus: 1)
        failed.controller.show(.folders)
        defer { failed.window.orderOut(nil) }
        #expect(await eventually(within: .seconds(10)) { failed.plugins.answer != nil })
        let failedView = FoldersSettingsView(
            runtime: failed.runtime, plugins: failed.plugins,
            folders: SettingsFolders(
                cacheDirectory: failed.cacheDirectory,
                logsDirectory: failed.logsDirectory,
                openBuiltinPlugins: { failed.openedPlugins.append($0) },
                openCacheFolder: {},
                openLogsFolder: {}))
        #expect(failedView.builtinPluginsStatus == .unavailable)
        failedView.openBuiltinPlugins()
        #expect(failed.openedPlugins.all.isEmpty)

        // Without any runtime, Cache and Logs folders remain rendered while Plugins stays withheld.
        let noRuntime = await self.fixture(setup: nil)
        noRuntime.controller.show(.folders)
        defer { noRuntime.window.orderOut(nil) }
        #expect(await eventually(within: .seconds(10)) {
            let paths = Set(views(NSTextField.self, in: noRuntime.window.contentView).map(\.stringValue))
            return paths.contains(expectedCache) && paths.contains(expectedLogs) && !paths.contains(expectedPlugins)
        })
        let noRuntimeView = FoldersSettingsView(
            runtime: noRuntime.runtime, plugins: noRuntime.plugins,
            folders: SettingsFolders(
                cacheDirectory: noRuntime.cacheDirectory,
                logsDirectory: noRuntime.logsDirectory,
                openBuiltinPlugins: { noRuntime.openedPlugins.append($0) },
                openCacheFolder: {},
                openLogsFolder: {}))
        #expect(noRuntimeView.builtinPluginsStatus == .noRuntime)
    }

    @Test func renderedSettingsTextUsesLegibleBodyAndSmallerMonospacedSizes() async throws {
        // Every proportional label across all five Settings tabs and the startup prompt uses
        // one legible size (`NSFont.systemFontSize`), distinguishing hierarchy with bold
        // headings and primary/secondary ink. Copyable monospaced commands, agent
        // instructions, paths, and raw diagnostic reports use the smaller monospaced size
        // (`NSFont.smallSystemFontSize`).
        #expect(NSFont.preferredFont(forTextStyle: .body).pointSize == NSFont.systemFontSize)
        #expect(NSFont.smallSystemFontSize < NSFont.systemFontSize)

        let fixture = await fixture()
        fixture.runtime.tried = [
            CandidateOutcome(path: "/opt/missing/bin/metab", source: .loginShell, result: .missing)
        ]
        fixture.checkSetup.answer = .report(DoctorReport(ok: true, rows: [
            .init(id: "config", title: "Configuration", state: .ok, summary: "Usable.",
                details: [.init(name: "directory", value: "/Volumes/Home/.config/metabrowser")])
        ], hasChecks: true))
        let window = fixture.window
        defer { window.orderOut(nil) }

        var proportionalSizes: Set<CGFloat> = []
        var monospacedSizes: Set<CGFloat> = []
        func isMonospaced(_ font: NSFont) -> Bool {
            font.isFixedPitch || font.fontDescriptor.symbolicTraits.contains(.monoSpace)
        }
        func recordSizes(in root: NSView?) {
            for field in views(NSTextField.self, in: root) {
                guard let font = field.font else { continue }
                if isMonospaced(font) {
                    monospacedSizes.insert(font.pointSize)
                } else {
                    proportionalSizes.insert(font.pointSize)
                }
            }
        }

        // Tab 1: CLI Setup (connected, including inline Install or Upgrade instructions)
        fixture.controller.show(.cliSetup)
        #expect(await eventually(within: .seconds(10)) {
            let fields = views(NSTextField.self, in: window.contentView)
            return fields.contains { $0.stringValue == "metab \(MetabRequirement.minimum)" }
                && fields.contains { $0.stringValue == SetupGuide.metabInstallCommand }
                && fields.contains { $0.stringValue == "/opt/missing/bin/metab" }
        })
        recordSizes(in: window.contentView)

        // Tab 1: CLI Setup (disconnected guide with copyable commands and agent card)
        let disconnected = await self.fixture(setup: nil)
        let home = "/Volumes/Home"
        let rejected = [
            CandidateOutcome(path: "\(home)/.local/bin/metab", source: .localBin, result: .rejected("bad output"))
        ]
        disconnected.runtime.tried = rejected
        disconnected.runtime.guide = SetupGuide(tried: rejected, binDirectory: "\(home)/.local/bin", home: home)
        disconnected.controller.show(.cliSetup)
        defer { disconnected.window.orderOut(nil) }
        #expect(await eventually(within: .seconds(10)) {
            views(NSTextField.self, in: disconnected.window.contentView).contains {
                $0.stringValue == SetupGuide.metabInstallCommand
            }
        })
        recordSizes(in: disconnected.window.contentView)

        // Tab 2: General
        fixture.controller.show(.general)
        #expect(await eventually(within: .seconds(10)) {
            views(NSTextField.self, in: window.contentView).contains { $0.stringValue == "Windows & Links" }
        })
        recordSizes(in: window.contentView)

        // Tab 3: Folders
        fixture.controller.show(.folders)
        #expect(await eventually(within: .seconds(10)) {
            views(NSTextField.self, in: window.contentView).contains {
                $0.stringValue == "/opt/metab/lib/metabrowser/builtin_plugins"
            }
        })
        recordSizes(in: window.contentView)

        // Tab 4: Plugins
        fixture.controller.show(.plugins)
        #expect(await eventually(within: .seconds(10)) {
            views(NSTextField.self, in: window.contentView).contains {
                $0.stringValue == "/opt/metab/lib/metabrowser/builtin_plugins"
            }
        })
        recordSizes(in: window.contentView)

        // Tab 5: Check Setup (structured + raw report)
        fixture.controller.show(.checkSetup)
        #expect(await eventually(within: .seconds(10)) {
            views(NSTextField.self, in: window.contentView).contains {
                $0.stringValue == "/Volumes/Home/.config/metabrowser"
            }
        })
        recordSizes(in: window.contentView)

        fixture.checkSetup.showsRawReport = true
        #expect(await eventually(within: .seconds(10)) {
            views(NSTextView.self, in: window.contentView).count == 1
        })
        if let report = views(NSTextView.self, in: window.contentView).first,
            let font = report.textStorage?.attribute(.font, at: 0, effectiveRange: nil) as? NSFont
        {
            #expect(isMonospaced(font))
            monospacedSizes.insert(font.pointSize)
        }

        // Startup CLI setup prompt window (missing, unavailable with detailText, and Welcome)
        let promptController = CLISetupPromptWindowController()
        promptController.window?.animationBehavior = .none
        defer { promptController.closePrompt() }
        let currentReport = UpdateReport(
            status: "up_to_date",
            remoteStatus: "ok",
            checkedAt: "2027-01-01T12:00:00Z",
            cli: .init(installed: MetabRequirement.minimum, appMinimum: MetabRequirement.minimum, latest: MetabRequirement.minimum, behindAppMinimum: false, updateAvailable: false),
            app: .init(installed: "0.3.3", cliMinimum: "0.2.0", latest: "0.3.3", behindCLIMinimum: false, updateAvailable: false),
            recommendations: [])
        let welcomePrompt = try #require(
            StartupSetupPrompt.welcome(appVersion: "0.3.3", report: currentReport, isFirstLaunchOfVersion: true))
        for prompt in [
            StartupSetupPrompt(tried: [], home: home),
            StartupSetupPrompt(tried: rejected, home: home),
            welcomePrompt,
        ] {
            promptController.show(prompt)
            #expect(await eventually(within: .seconds(10)) {
                views(NSTextField.self, in: promptController.window?.contentView).contains {
                    $0.stringValue == prompt.headline
                }
            })
            recordSizes(in: promptController.window?.contentView)
        }

        #expect(proportionalSizes == [NSFont.systemFontSize])
        #expect(monospacedSizes == [NSFont.smallSystemFontSize])
    }

    @Test func everyTabKeepsTheUserSizedWindowAndItsNativeToolbar() async throws {
        #expect(SettingsTab.allCases.map(\.label) == ["CLI Setup", "General", "Folders", "Plugins", "Check Setup", "Updates"])

        let fixture = await fixture()
        let window = fixture.window
        fixture.controller.show(.cliSetup)
        defer { window.orderOut(nil) }
        #expect(await eventually(within: .seconds(10)) { tab("CLI Setup", in: window) != nil })
        #expect(window.styleMask.contains(.resizable))
        #expect(window.contentMinSize == SettingsWindowController.minimumContentSize)
        var resized = window.frame
        resized.size.width += 120
        resized.size.height -= 100
        window.setFrame(resized, display: true)
        let first = window.frame
        for pane in SettingsTab.allCases {
            let button = tab(pane.label, in: window)
            try click(button)
            #expect(await eventually(within: .seconds(10)) { fixture.controller.selected == pane })
            #expect(window.title == pane.label)
            try? await Task.sleep(for: .milliseconds(200))
            #expect(window.frame == first)
        }
        // CLI Setup came on screen with the window; each other pane once, as it was pressed.
        #expect(fixture.shown.first == .cliSetup)
        #expect(Array(fixture.shown.drop(while: { $0 == .cliSetup })) == [.general, .folders, .plugins, .checkSetup, .updates])
        window.close()
        fixture.controller.show(nil)
        #expect(window.frame == first, "reopening preserves the chosen size too")
    }

    @Test func firstPresentationFitsTheUsableDisplayEvenBelowTheUsualMinimum() async {
        let fixture = await fixture()
        fixture.controller.show(.cliSetup)
        defer { fixture.window.orderOut(nil) }
        let visible = NSRect(x: 120, y: 160, width: 500, height: 340)
        SettingsWindowController.place(fixture.window, within: visible)
        #expect(visible.contains(fixture.window.frame))
        #expect(fixture.window.contentMinSize.width < SettingsWindowController.minimumContentSize.width)
        #expect(fixture.window.contentMinSize.height < SettingsWindowController.minimumContentSize.height)
    }

    /// Long path values stay in the viewport without wrapping or changing the window.
    /// Their native selection copies the complete string, including its hidden middle.
    @Test func pathsStayOnOneLineAndCopyInFullAtTheMinimumSize() async throws {
        let path = "/opt/" + String(repeating: "a long runtime directory/", count: 12) + "bin/metab"
        let setup = RuntimeSetup(
            runtime: Runtime(executable: path, version: MetabRequirement.minimum, source: .chosen),
            tools: ToolPaths(git: path + "-git", gh: path + "-gh", fdu: path + "-fdu"))
        let longInventory = [
            "{",
            #"  "plugins": ["#,
            #"    {"name": "agents", "display_name": "Agent Session Browser", "version": "0.0.1", "source": "builtin", "static_root": "\#(path)-plugins/agents", "requires": []}"#,
            "  ],",
            #"  "errors": []"#,
            "}",
        ]
        let fixture = await fixture(
            setup: setup,
            cacheDirectory: URL(filePath: path + "-cache", directoryHint: .isDirectory),
            logsDirectory: URL(filePath: path + "-logs", directoryHint: .isDirectory),
            inventory: longInventory)
        let window = fixture.window
        fixture.controller.show(.cliSetup)
        defer { window.orderOut(nil) }
        window.setContentSize(SettingsWindowController.minimumContentSize)
        let frame = window.frame
        let pasteboard = NSPasteboard(name: NSPasteboard.Name("settings-path-tests-\(UUID().uuidString)"))
        defer { pasteboard.releaseGlobally() }

        let expectedCounts: [(SettingsTab, Int)] = [(.cliSetup, 4), (.folders, 3), (.checkSetup, 2)]
        for (pane, expectedCount) in expectedCounts {
            fixture.controller.show(pane)
            if pane == .checkSetup {
                fixture.checkSetup.answer = .report(DoctorReport(ok: true, rows: [
                    .init(id: "config", title: "Configuration", state: .ok, summary: "The directory is usable.",
                        details: [.init(name: "directory", value: path + "/config")])
                ], hasChecks: true))
            }
            #expect(await eventually(within: .seconds(10)) {
                let fields = views(NSTextField.self, in: window.contentView).filter { $0.stringValue.hasPrefix(path) }
                return fields.count == expectedCount && fields.allSatisfy { $0.frame.width > 0 }
            })
            let fields = views(NSTextField.self, in: window.contentView).filter { $0.stringValue.hasPrefix(path) }
            #expect(fields.count == expectedCount)
            let narrowWidth = try #require(fields.first).frame.width
            window.setContentSize(NSSize(width: SettingsWindowController.initialContentSize.width + 150, height: 500))
            #expect(await eventually(within: .seconds(10)) { fields.first!.frame.width > narrowWidth + 200 })
            window.setFrame(frame, display: true)
            for field in fields {
                #expect(field.maximumNumberOfLines == 1)
                #expect(field.lineBreakMode == .byTruncatingMiddle)
                #expect(field.isSelectable && !field.isEditable)
                #expect(field.accessibilityValue() == field.stringValue)
                #expect(field.toolTip == field.stringValue)
                #expect(field.frame.width < field.intrinsicContentSize.width, "the long path actually truncates")
                let bounds = field.convert(field.bounds, to: window.contentView)
                #expect(bounds.minX >= 0 && bounds.maxX <= window.contentView!.bounds.width)
                field.selectText(nil)
                let editor = try #require(field.currentEditor() as? NSTextView)
                #expect(editor.string == field.stringValue)
                editor.selectAll(nil)
                #expect(editor.selectedRange() == NSRange(location: 0, length: (field.stringValue as NSString).length))
                pasteboard.clearContents()
                #expect(editor.writeSelection(to: pasteboard, types: editor.writablePasteboardTypes))
                #expect(pasteboard.string(forType: .string) == field.stringValue)
                window.makeFirstResponder(nil)
            }
            #expect(window.frame == frame, "a path's intrinsic width never grows the window")
            #expect(views(NSScrollView.self, in: window.contentView).count == 1)
        }
    }

    /// The new native path field and shared command payload keep Doctor's copy
    /// protection in both report modes, including visible Unicode executable names.
    @Test(arguments: [
        ("/opt/Café ❤️/metab", "/opt/Café ❤️/metab", "'/opt/Café ❤️/metab' doctor --json"),
        ("/opt/\u{001B}metab", "/opt/\u{FFFD}metab", nil),
    ])
    func pathLayoutPreservesSafeCommandsInBothReportModes(_ path: String, _ shown: String, _ command: String?) async throws {
        let setup = RuntimeSetup(
            runtime: Runtime(executable: path, version: MetabRequirement.minimum, source: .chosen), tools: ToolPaths())
        let fixture = await fixture(setup: setup)
        let window = fixture.window
        let view = CheckSetupView(model: fixture.checkSetup, runtime: fixture.runtime, actions: .init(refresh: {}), openSetup: {})
        defer { window.orderOut(nil) }
        fixture.checkSetup.answer = .report(DoctorReport(ok: true, rows: [], hasChecks: true))
        for pane in [SettingsTab.cliSetup, .checkSetup] {
            fixture.controller.show(pane)
            try #require(await eventually(within: .seconds(10)) {
                views(NSTextField.self, in: window.contentView).contains { $0.stringValue == shown }
            })
            let field = try #require(views(NSTextField.self, in: window.contentView).first { $0.stringValue == shown })
            #expect(field.toolTip == shown)
            #expect(field.accessibilityValue() == shown)
        }
        for raw in [false, true] {
            fixture.checkSetup.showsRawReport = raw
            if raw {
                try #require(await eventually(within: .seconds(10)) {
                    views(NSTextView.self, in: window.contentView).contains { $0.string.contains("command:") }
                })
                let report = try #require(views(NSTextView.self, in: window.contentView).first)
                #expect(report.string.contains("command: unavailable") == (command == nil))
            }
            #expect(view.commandToCopy == command)
        }
    }

    @Test func rawModeKeepsTheCurrentCommandWhileANewRuntimeWaitsForItsReport() async throws {
        let fixture = await fixture()
        let model = fixture.checkSetup
        let window = fixture.window
        let view = CheckSetupView(model: model, runtime: fixture.runtime, actions: .init(refresh: {}), openSetup: {})
        defer { window.orderOut(nil) }
        model.showsRawReport = true
        model.answer = .report(DoctorReport(ok: true, rows: [], hasChecks: true))
        fixture.controller.show(.checkSetup)
        try #require(await eventually(within: .seconds(10)) {
            views(NSTextView.self, in: window.contentView).contains { $0.string.contains("command:") }
        })
        #expect(view.commandToCopy == "/opt/metab/bin/metab doctor --json")

        var replacement = Self.setup
        replacement.runtime.executable = "/opt/replacement/metab"
        model.withholdUnless(nil, app: AppIdentity(infoDictionary: ["CFBundleName": "Metabrowser"]))
        #expect(view.commandToCopy == nil)
        model.withholdUnless(replacement, app: AppIdentity(infoDictionary: ["CFBundleName": "Metabrowser"]))
        #expect(view.commandToCopy == nil, "the replacement has not run Doctor yet")
        model.launchSpec = DoctorRun.spec(setup: replacement, inherited: [:], appBundle: "/Applications/Metabrowser.app")
        model.isRunning = true
        try #require(await eventually(within: .seconds(10)) {
            views(NSTextField.self, in: window.contentView).contains { $0.stringValue == replacement.runtime.executable }
        })
        #expect(view.commandToCopy == "/opt/replacement/metab doctor --json")

        model.answer = .report(DoctorReport(ok: true, rows: [], hasChecks: true))
        model.isRunning = false
        try #require(await eventually(within: .seconds(10)) {
            views(NSTextView.self, in: window.contentView).contains { $0.string.contains(replacement.runtime.executable) }
        })
        #expect(view.commandToCopy == "/opt/replacement/metab doctor --json")
    }

    /// Help > Check Setup… and a click on its tab each bring the pane on screen, which runs
    /// the check; the menu's Settings… shows the pane it showed last.
    @Test func checkSetupRunsWhenItsPaneComesOnScreen() async throws {
        let fixture = await fixture()
        let window = fixture.window
        defer { window.orderOut(nil) }
        fixture.controller.show(.checkSetup)
        #expect(fixture.controller.selected == .checkSetup)
        #expect(fixture.shown == [.checkSetup])
        // Asked for again while it shows, as Help > Check Setup… is: it runs again.
        fixture.controller.show(.checkSetup)
        #expect(fixture.shown == [.checkSetup, .checkSetup])
        fixture.controller.show(.cliSetup)
        #expect(fixture.shown.last == .cliSetup)
        fixture.controller.show(nil)
        #expect(fixture.shown.last == .cliSetup)
        #expect(window.isVisible)
    }

    /// The report from the doctor's own transcript, as the pane shows it: one text view
    /// holding exactly what Copy Report copies, read-only, wrapping lines without drawing
    /// one over another, and any part of it selectable and copied as plain text.
    @Test func theReportIsOneBlockOfTextAnyPartOfWhichCopies() async throws {
        let fixture = await fixture()
        let window = fixture.window
        fixture.checkSetup.header = DoctorRun.header(
            app: AppIdentity(infoDictionary: ["CFBundleShortVersionString": "0.1.0", "CFBundleVersion": "1"]),
            setup: Self.setup)
        fixture.checkSetup.answer = DoctorRun.answer(CommandResult(status: 0, output: try doctorTranscript()))
        fixture.controller.show(.checkSetup)
        defer { window.orderOut(nil) }
        let frame = window.frame
        #expect(views(NSTextView.self, in: window.contentView).isEmpty, "structured checks are the default")
        #expect(await eventually(within: .seconds(10)) {
            views(NSScrollView.self, in: window.contentView).first.map {
                ($0.documentView?.frame.height ?? 0) > $0.contentView.bounds.height
            } == true
        })
        fixture.checkSetup.showsRawReport = true
        let text = try #require(fixture.checkSetup.text)
        #expect(text.contains(Self.setup.runtime.executable + " doctor --json"))

        #expect(await eventually(within: .seconds(10)) { views(NSTextView.self, in: window.contentView).count == 1 })
        let report = try #require(views(NSTextView.self, in: window.contentView).first)
        #expect(report.string == text)
        #expect(!report.isEditable)
        #expect(report.isSelectable)
        #expect(!report.isRichText)
        #expect(report.accessibilityLabel() == "Setup report")
        #expect(window.makeFirstResponder(report))

        // From the middle of the metab check into the Git check: two checks, partly.
        let whole = text as NSString
        let start = whole.range(of: "  executable:").location
        let end = NSMaxRange(whole.range(of: "  file ages: available"))
        try #require(start != NSNotFound && end > start)
        let part = NSRange(location: start, length: end - start)
        report.setSelectedRange(part)
        let pasteboard = NSPasteboard(name: NSPasteboard.Name("settings-window-tests-\(UUID().uuidString)"))
        defer { pasteboard.releaseGlobally() }
        pasteboard.clearContents()
        // What Edit > Copy writes: the text view's own types, which are plain text alone.
        #expect(report.writeSelection(to: pasteboard, types: report.writablePasteboardTypes))
        #expect(pasteboard.string(forType: .string) == whole.substring(with: part))
        #expect(pasteboard.types?.contains(.rtf) == false)

        // Each line of text, wrapped or not, is below the one before it.
        let layout = try #require(report.layoutManager)
        let container = try #require(report.textContainer)
        layout.ensureLayout(for: container)
        var fragments: [NSRect] = []
        layout.enumerateLineFragments(forGlyphRange: layout.glyphRange(for: container)) { rect, _, _, _, _ in
            fragments.append(rect)
        }
        #expect(fragments.count > whole.components(separatedBy: "\n").count, "a long detail wraps")
        #expect(zip(fragments, fragments.dropFirst()).allSatisfy { $0.maxY <= $1.minY })
        // The report scrolls within the pane rather than growing the window past its height.
        let scroll = try #require(report.enclosingScrollView)
        #expect(report.frame.height > scroll.contentView.bounds.height)
        #expect(window.frame == frame)
        fixture.checkSetup.showsRawReport = false
        #expect(await eventually(within: .seconds(10)) { views(NSTextView.self, in: window.contentView).isEmpty })
        let checks = try #require(views(NSScrollView.self, in: window.contentView).first)
        #expect(checks.documentView!.frame.height > checks.contentView.bounds.height, "checks scroll within the pane")
    }

    /// A rerun's report replaces the text, and a reader's selection stays on the same
    /// text, wherever the change moved it, with the report scrolled where it was; a
    /// render with the same report changes nothing.
    @Test func aRerunKeepsTheSelectionAndTheScroll() async throws {
        let fixture = await fixture()
        let window = fixture.window
        let app = { (version: String) in
            AppIdentity(infoDictionary: ["CFBundleShortVersionString": version, "CFBundleVersion": "1"])
        }
        fixture.checkSetup.header = DoctorRun.header(app: app("0.1.0"), setup: Self.setup)
        fixture.checkSetup.answer = DoctorRun.answer(CommandResult(status: 0, output: try doctorTranscript()))
        fixture.controller.show(.checkSetup)
        defer { window.orderOut(nil) }
        fixture.checkSetup.showsRawReport = true
        let first = try #require(fixture.checkSetup.text)
        #expect(await eventually(within: .seconds(10)) { views(NSTextView.self, in: window.contentView).count == 1 })
        let report = try #require(views(NSTextView.self, in: window.contentView).first)
        let scroll = try #require(report.enclosingScrollView)
        #expect(report.string == first)

        let part = "  file ages: available"
        let before = (first as NSString).range(of: part)
        try #require(before.location != NSNotFound)
        report.setSelectedRange(before)
        scroll.contentView.scroll(to: NSPoint(x: 0, y: 120))
        scroll.reflectScrolledClipView(scroll.contentView)
        let origin = scroll.contentView.bounds.origin
        try #require(origin.y == 120, "the report is long enough to scroll")

        // The same report rendered again, as a run's start and end render it.
        fixture.checkSetup.isRunning = true
        try? await Task.sleep(for: .milliseconds(200))
        fixture.checkSetup.isRunning = false
        try? await Task.sleep(for: .milliseconds(200))
        #expect(report.selectedRange() == before)

        // A longer version above the selection moves its text along.
        fixture.checkSetup.header = DoctorRun.header(app: app("0.1.0-preview.2"), setup: Self.setup)
        let second = try #require(fixture.checkSetup.text)
        try #require(second != first)
        #expect(await eventually(within: .seconds(10)) { report.string == second })
        let after = (second as NSString).range(of: part)
        #expect(after.location != before.location)
        #expect(report.selectedRange() == after)
        // TextKit 2 lays text out after an edit too, which moved the scroll.
        try? await Task.sleep(for: .milliseconds(500))
        #expect(scroll.contentView.bounds.origin == origin)
    }

    /// The nearest occurrence of the selected text, which may appear more than once.
    @Test func aSelectionReturnsToTheNearestOccurrence() {
        let text = "ok: a\nwarning: b\nok: c\n" as NSString
        #expect(ReportTextView.range(of: "ok", in: text, near: 0) == NSRange(location: 0, length: 2))
        #expect(ReportTextView.range(of: "ok", in: text, near: 15) == NSRange(location: 17, length: 2))
        #expect(ReportTextView.range(of: "error", in: text, near: 0) == nil)
    }

    /// A selection outside the change keeps its characters, even where the nearest
    /// occurrence of its text is another check's: here the line above `ok: c` shrinks by
    /// more than the distance to `ok: d`. One the change runs through goes to the nearest
    /// occurrence, and one whose text is gone goes nowhere.
    @Test func aSelectionOutsideTheChangeKeepsItsCharacters() {
        let old = "ok: a\nwarning: 30 GB free of 1000 GB on the cache volume\nok: c\nok: d\n" as NSString
        let new = "ok: a\nwarning: 9 GB free\nok: c\nok: d\n" as NSString
        let c = old.range(of: "ok: c")
        let selected = NSRange(location: c.location, length: 2)
        let expected = NSRange(location: new.range(of: "ok: c").location, length: 2)
        // Nearest alone would take `ok: d`'s.
        #expect(ReportTextView.range(of: "ok", in: new, near: selected.location) != expected)
        #expect(ReportTextView.moved(selected, from: old, to: new) == expected)
        // Before the change: the same place.
        #expect(ReportTextView.moved(NSRange(location: 0, length: 2), from: old, to: new) == NSRange(location: 0, length: 2))
        // Through the change: the nearest occurrence of its text, if it is still there.
        let warning = old.range(of: "warning: 30")
        #expect(ReportTextView.moved(warning, from: old, to: new) == nil, "its text is gone")
        let label = NSRange(location: warning.location, length: "warning: 3".count)
        #expect(ReportTextView.moved(label, from: old, to: new) == nil)
        let word = NSRange(location: warning.location, length: "warning".count)
        #expect(ReportTextView.moved(word, from: old, to: new) == word, "within the shared start")
        let free = old.range(of: "GB free of")
        #expect(ReportTextView.moved(free, from: old, to: new) == nil)
        let gb = NSRange(location: free.location, length: "GB free".count)
        #expect(ReportTextView.moved(gb, from: old, to: new) == new.range(of: "GB free"))
        #expect(ReportTextView.moved(NSRange(location: 0, length: 0), from: old, to: new) == nil)
    }

    /// One pane scroller reaches the discovery results and every action on a small
    /// viewport, while collapsing long runs of missing login-shell `$PATH` entries into one
    /// trailing summary line without changing the window frame.
    @Test func aLongPlacesLookedUsesThePanesOnlyScroller() async throws {
        let fixture = await fixture(setup: nil)
        let window = fixture.window
        let home = "/Volumes/Home"
        let tried =
            (0..<38).map {
                CandidateOutcome(path: "\(home)/.local/share/tool-\($0)/bin/metab", source: .loginShell, result: .missing)
            } + [
                CandidateOutcome(path: "/opt/homebrew/bin/metab", source: .homebrew, result: .tooOld(version: "0.11.0")),
                CandidateOutcome(
                    path: "\(home)/bin/metab", source: .loginShell, result: .untrusted("it is writable by others")),
            ]
        fixture.runtime.tried = tried
        fixture.runtime.guide = SetupGuide(
            tried: tried, binDirectory: "\(home)/.local/bin", home: home, minimumIsReleased: false)
        try #require(fixture.runtime.guide?.notices.count == 3)
        fixture.controller.show(.cliSetup)
        defer { window.orderOut(nil) }
        window.setContentSize(SettingsWindowController.minimumContentSize)
        let frame = window.frame

        let list = { views(NSScrollView.self, in: window.contentView).first }
        #expect(await eventually(within: .seconds(10)) { list()?.documentView.map { $0.frame.height > 0 } == true })
        #expect(views(NSScrollView.self, in: window.contentView).count == 1)
        let scroll = try #require(list())
        let fields = views(NSTextField.self, in: scroll.documentView)
        let shownPaths = Set(fields.map(\.stringValue))
        // Shows first 3 missing $PATH locations + both non-missing candidates, and summarizes the rest.
        #expect(shownPaths.contains("\(home)/.local/share/tool-0/bin/metab"))
        #expect(shownPaths.contains("\(home)/.local/share/tool-2/bin/metab"))
        #expect(!shownPaths.contains("\(home)/.local/share/tool-3/bin/metab"))
        #expect(shownPaths.contains("/opt/homebrew/bin/metab"))
        #expect(shownPaths.contains("\(home)/bin/metab"))
        #expect(fields.contains { $0.stringValue == "… and the rest of your $PATH (35 more locations not found)" })

        fixture.runtime.tried = Array(tried.suffix(2))
        #expect(await eventually(within: .seconds(10)) {
            !views(NSTextField.self, in: scroll.documentView).contains {
                $0.stringValue.contains("the rest of your $PATH")
            }
        })
        #expect(window.frame == frame)
    }

    @Test func withoutARuntimeThePanesSaySoAndRunNothing() async throws {
        let fixture = await fixture(setup: nil)
        let window = fixture.window
        fixture.controller.show(.plugins)
        defer { window.orderOut(nil) }
        try? await Task.sleep(for: .milliseconds(300))
        #expect(fixture.runs.all.isEmpty)
        #expect(fixture.plugins.answer == nil)
        try #require(await eventually(within: .seconds(10)) {
            views(NSButton.self, in: window.contentView).contains { $0.title == "Open CLI Setup" }
        })
        let pluginsSetupButton = try #require(
            views(NSButton.self, in: window.contentView).first { $0.title == "Open CLI Setup" })
        pluginsSetupButton.performClick(nil)
        #expect(await eventually(within: .seconds(10)) { fixture.controller.selected == .cliSetup })

        fixture.controller.show(.folders)
        try #require(await eventually(within: .seconds(10)) {
            views(NSButton.self, in: window.contentView).contains { $0.title == "Open CLI Setup" }
        })
        let foldersSetupButton = try #require(
            views(NSButton.self, in: window.contentView).first { $0.title == "Open CLI Setup" })
        foldersSetupButton.performClick(nil)
        #expect(await eventually(within: .seconds(10)) { fixture.controller.selected == .cliSetup })
        fixture.runtime.tried = [
            CandidateOutcome(path: "/opt/older/bin/metab", source: .chosen, result: .tooOld(version: "0.11.0"))
        ]
        fixture.runtime.notice = "The chosen metab cannot run this app."
        fixture.checkSetup.header = DoctorRun.header(
            app: AppIdentity(infoDictionary: ["CFBundleShortVersionString": "0.1.0", "CFBundleVersion": "1"]),
            setup: nil)
        fixture.controller.show(.checkSetup)
        #expect(await eventually(within: .seconds(10)) {
            views(NSTextView.self, in: window.contentView).count == 1
        })
        let report = try #require(views(NSTextView.self, in: window.contentView).first)
        #expect(report.string.contains("runs metab \(MetabRequirement.minimum) or later"))
        #expect(report.string.contains("Selected metab: none; no executable path or version is selected."))
        #expect(report.string.contains("Doctor: not run"))
        #expect(report.string.contains("/opt/older/bin/metab: metab 0.11.0"))
        #expect(report.string.contains("The chosen metab cannot run this app."))
        #expect(report.string.contains("Open CLI Setup"))
        #expect(report.string.contains(ProjectLinks.setupHelp.absoluteString))
        #expect(report.isSelectable)
        #expect(fixture.runs.all.isEmpty, "the recovery report starts no command")
        fixture.controller.show(.plugins)
        fixture.runtime.setup = Self.setup
        #expect(await eventually(within: .seconds(10)) { fixture.plugins.answer != nil })
        #expect(fixture.runs.all.count == 1)
    }

    @Test func aFailedDoctorShowsItsOutputAndTheSelectedInvocation() async throws {
        let fixture = await fixture()
        fixture.checkSetup.answer = .unreadable(reason: "could not run: permission denied", output: ["diagnostic detail"])
        fixture.controller.show(.checkSetup)
        defer { fixture.window.orderOut(nil) }
        #expect(await eventually(within: .seconds(10)) {
            views(NSTextView.self, in: fixture.window.contentView).count == 1
        })
        let report = try #require(views(NSTextView.self, in: fixture.window.contentView).first)
        #expect(report.string.contains("command: " + Self.setup.runtime.executable + " doctor --json"))
        #expect(report.string.contains("permission denied"))
        #expect(report.string.contains("diagnostic detail"))
    }

    /// A long diagnostic must allocate more vertical space before the next check, the
    /// invariant that the former grid violated when a path or a problem wrapped.
    @Test func wrappedCheckDetailsIncreaseTheRowsHeight() async {
        await runAppKitEventLoop()
        let short = DoctorReport.Row(id: "config", title: "Configuration", state: .warning, summary: "Check this directory.")
        var long = short
        long.details = [.init(name: "diagnosis", value: String(repeating: "A long explanation. ", count: 80))]
        let shortView = NSHostingView(rootView: DoctorCheckRow(row: short).frame(width: 600))
        let longView = NSHostingView(rootView: DoctorCheckRow(row: long).frame(width: 600))
        #expect(longView.fittingSize.height > 2 * shortView.fittingSize.height)
    }

    /// mb-3v6v: Settings > CLI Setup previously rendered the selected metab CLI version (and
    /// adjacent informational labels) without `.textSelection(.enabled)`, so users could not
    /// drag-select and copy the version string with the mouse. Every informational label
    /// across Settings panes, the startup CLI setup prompt, and Open URL must be selectable
    /// and copyable.
    @Test func settingsInformationalTextIncludingCLIVersionIsMouseSelectableAndCopyable() async throws {
        let fixture = await fixture()
        let window = fixture.window
        fixture.controller.show(.cliSetup)
        defer { window.orderOut(nil) }
        let versionText = "metab \(MetabRequirement.minimum)"
        try #require(await eventually(within: .seconds(10)) {
            views(NSTextField.self, in: window.contentView).contains { $0.stringValue == versionText }
        })

        let pasteboard = NSPasteboard(name: NSPasteboard.Name("settings-copy-tests-\(UUID().uuidString)"))
        defer { pasteboard.releaseGlobally() }

        let versionField = try #require(
            views(NSTextField.self, in: window.contentView).first { $0.stringValue == versionText })
        #expect(versionField.isSelectable && !versionField.isEditable)
        versionField.selectText(nil)
        let editor = try #require(versionField.currentEditor() as? NSTextView)
        editor.selectAll(nil)
        pasteboard.clearContents()
        #expect(editor.writeSelection(to: pasteboard, types: editor.writablePasteboardTypes))
        #expect(pasteboard.string(forType: .string) == versionText)
        window.makeFirstResponder(nil)

        let sourceField = try #require(
            views(NSTextField.self, in: window.contentView).first { $0.stringValue == RuntimeSource.chosen.label })
        #expect(sourceField.isSelectable && !sourceField.isEditable)

        let ghFramingField = try #require(
            views(NSTextField.self, in: window.contentView).first {
                $0.stringValue.contains("Local folders and Git history work fine without gh")
            })
        #expect(ghFramingField.isSelectable && !ghFramingField.isEditable)

        fixture.controller.show(.general)
        try #require(await eventually(within: .seconds(10)) {
            views(NSTextField.self, in: window.contentView).contains {
                $0.stringValue.contains("Session restore reopens")
            }
        })
        let generalHelper = try #require(
            views(NSTextField.self, in: window.contentView).first {
                $0.stringValue.contains("Session restore reopens")
            })
        #expect(generalHelper.isSelectable && !generalHelper.isEditable)

        fixture.controller.show(.folders)
        try #require(await eventually(within: .seconds(10)) {
            views(NSTextField.self, in: window.contentView).contains {
                $0.stringValue.contains("inspect or clean cached repositories")
            }
        })
        let foldersHelper = try #require(
            views(NSTextField.self, in: window.contentView).first {
                $0.stringValue.contains("inspect or clean cached repositories")
            })
        #expect(foldersHelper.isSelectable && !foldersHelper.isEditable)

        fixture.controller.show(.checkSetup)
        let selectedCLILabel = "Selected CLI: \(versionText)"
        try #require(await eventually(within: .seconds(10)) {
            views(NSTextField.self, in: window.contentView).contains { $0.stringValue == selectedCLILabel }
        })
        let checkSetupCLIField = try #require(
            views(NSTextField.self, in: window.contentView).first { $0.stringValue == selectedCLILabel })
        #expect(checkSetupCLIField.isSelectable && !checkSetupCLIField.isEditable)

        fixture.controller.show(.plugins)
        let pluginsSubtitle = "Plugins for \(versionText). \(RuntimeModel.refreshAdvice)"
        try #require(await eventually(within: .seconds(10)) {
            views(NSTextField.self, in: window.contentView).contains { $0.stringValue == pluginsSubtitle }
        })
        let pluginsSubtitleField = try #require(
            views(NSTextField.self, in: window.contentView).first { $0.stringValue == pluginsSubtitle })
        #expect(pluginsSubtitleField.isSelectable && !pluginsSubtitleField.isEditable)

        // Startup CLI setup prompt informational text is selectable too.
        let promptController = CLISetupPromptWindowController()
        promptController.window?.animationBehavior = .none
        let prompt = StartupSetupPrompt(tried: [], home: "/Volumes/Home")
        promptController.show(prompt)
        defer { promptController.closePrompt() }
        try #require(await eventually(within: .seconds(10)) {
            views(NSTextField.self, in: promptController.window?.contentView).contains {
                $0.stringValue == prompt.leadText
            }
        })
        let promptLead = try #require(
            views(NSTextField.self, in: promptController.window?.contentView).first {
                $0.stringValue == prompt.leadText
            })
        #expect(promptLead.isSelectable && !promptLead.isEditable)

        // Open URL informational prompt and examples are selectable too.
        let openURL = OpenURLWindowController(onOpen: { _ in }, onDrop: { _ in })
        let openURLWindow = try #require(openURL.window)
        let informationalLabels = views(NSTextField.self, in: openURLWindow.contentView).filter { !$0.isEditable }
        #expect(informationalLabels.count >= 3)
        #expect(informationalLabels.allSatisfy { $0.isSelectable })

        // WebPane location header and error overlay labels are selectable too.
        let webPane = WebPane(isInspectable: false)
        _ = webPane.view
        let webPaneLabels = views(NSTextField.self, in: webPane.view)
        #expect(webPaneLabels.count >= 4)
        #expect(webPaneLabels.allSatisfy { $0.isSelectable })
    }

    /// mb-3v6v: Bare SwiftUI `Link(...)` views on macOS show no hover underline, pointing
    /// cursor, or outward-arrow icon. Every external link in native SwiftUI views must go
    /// through `ExternalLink`, and every external link in Settings > CLI Setup and the
    /// startup CLI setup prompt must expose hover underline, arrow icon, link accessibility,
    /// destination tooltip, and click dispatch.
    @Test func nativeExternalLinksUseSharedExternalLinkPrimitiveWithArrowAndTooltip() async throws {
        let packageRoot = URL(filePath: #filePath).deletingLastPathComponent().deletingLastPathComponent()
            .deletingLastPathComponent()
        let appSources = packageRoot.appending(path: "Sources/Metabrowser")
        let files = FileManager.default.enumerator(at: appSources, includingPropertiesForKeys: nil)?
            .compactMap { $0 as? URL }.filter { $0.pathExtension == "swift" } ?? []
        let bareLinkPattern = try Regex(#"\bLink\s*\("#)
        let offenders = files.filter { file in
            file.lastPathComponent != "ExternalLink.swift"
                && ((try? String(contentsOf: file, encoding: .utf8))?.contains(bareLinkPattern) == true)
        }
        #expect(offenders.isEmpty, "use ExternalLink instead of bare Link in \(offenders.map(\.lastPathComponent))")

        func underlineStyle(of button: ExternalLinkButton) -> Int {
            button.attributedTitle.attribute(.underlineStyle, at: 0, effectiveRange: nil) as? Int ?? 0
        }

        func verifyLink(title: String, expectedURL: URL, in root: NSView?) async throws {
            try #require(await eventually(within: .seconds(10)) {
                views(ExternalLinkButton.self, in: root).contains { $0.linkTitle == title }
            })
            let link = try #require(views(ExternalLinkButton.self, in: root).first { $0.linkTitle == title })
            #expect(link.image != nil)
            #expect(link.imagePosition == .imageTrailing)
            #expect(link.toolTip == expectedURL.absoluteString)
            #expect(link.accessibilityRole() == .link)
            #expect(underlineStyle(of: link) == 0, "resting external link is not underlined")
            link.setHovered(true)
            #expect(underlineStyle(of: link) == NSUnderlineStyle.single.rawValue, "hover underlines the link")
            link.setHovered(false)
            #expect(underlineStyle(of: link) == 0)

            let opened = Recorder<URL>()
            link.openURL = { opened.append($0) }
            link.performClick(nil)
            #expect(opened.all == [expectedURL])
        }

        // CLI Setup tab (disconnected guide with app-update Releases link + uv + GitHub guide)
        let home = "/Volumes/Home"
        let rejected = [
            CandidateOutcome(path: "\(home)/.local/bin/metab", source: .localBin, result: .rejected("probe failed"))
        ]
        let fixture = await fixture(setup: nil)
        fixture.runtime.tried = rejected
        fixture.runtime.guide = SetupGuide(tried: rejected, binDirectory: "\(home)/.local/bin", home: home)
        let window = fixture.window
        fixture.controller.show(.cliSetup)
        defer { window.orderOut(nil) }

        try await verifyLink(
            title: "docs.astral.sh/uv",
            expectedURL: ProjectLinks.uvInstallation,
            in: window.contentView)
        try await verifyLink(
            title: "Check Metabrowser Releases on GitHub",
            expectedURL: ProjectLinks.releases,
            in: window.contentView)
        try await verifyLink(
            title: "Installation guide",
            expectedURL: ProjectLinks.installationGuide,
            in: window.contentView)
        try await verifyLink(
            title: "cli.github.com",
            expectedURL: ProjectLinks.ghInstallation,
            in: window.contentView)

        // Startup CLI setup prompt window (unavailable state exposing setup guide + Releases links)
        let promptController = CLISetupPromptWindowController()
        promptController.window?.animationBehavior = .none
        let prompt = StartupSetupPrompt(tried: rejected, home: home)
        promptController.show(prompt)
        defer { promptController.closePrompt() }

        try await verifyLink(
            title: "Installation guide on metabrowser.dev",
            expectedURL: ProjectLinks.installationGuide,
            in: promptController.window?.contentView)
        try await verifyLink(
            title: "Metabrowser Releases on GitHub",
            expectedURL: ProjectLinks.releases,
            in: promptController.window?.contentView)
    }

    @Test func cliSetupCopyButtonsWriteCommandsAndAgentInstructionsToPasteboard() async throws {
        let home = "/Volumes/Home"
        let tried = [
            CandidateOutcome(path: "\(home)/.local/bin/metab", source: .localBin, result: .tooOld(version: "0.12.0"))
        ]
        let guide = SetupGuide(tried: tried, binDirectory: "\(home)/.local/bin", home: home)
        let fixture = await fixture(setup: nil)
        fixture.runtime.tried = tried
        fixture.runtime.guide = guide
        let window = fixture.window
        fixture.controller.show(.cliSetup)
        defer { window.orderOut(nil) }

        let uvCopyLabel = "Copy \(SetupGuide.uvInstallCommand)"
        let metabCopyLabel = "Copy \(SetupGuide.metabInstallCommand)"
        let agentCopyLabel = "Copy Instructions for Agent"
        try #require(await eventually(within: .seconds(10)) {
            let buttons = views(NSButton.self, in: window.contentView)
            return buttons.contains { $0.accessibilityLabel() == uvCopyLabel }
                && buttons.contains { $0.accessibilityLabel() == metabCopyLabel }
                && buttons.contains { $0.accessibilityLabel() == agentCopyLabel }
        })

        let expectedInstructions = guide.agentInstructions(app: fixture.app)
        // Full agent instructions are visibly rendered in a selectable box (never hidden).
        try #require(await eventually(within: .seconds(10)) {
            views(NSTextField.self, in: window.contentView).contains {
                $0.stringValue == expectedInstructions && $0.isSelectable && !$0.isEditable
            }
        })

        let uvButton = try #require(
            views(NSButton.self, in: window.contentView).first { $0.accessibilityLabel() == uvCopyLabel })
        let uvSizeBefore = uvButton.frame.size
        uvButton.performClick(nil)
        #expect(NSPasteboard.general.string(forType: .string) == SetupGuide.uvInstallCommand)
        #expect(await eventually(within: .seconds(10)) { uvButton.title == "Copied" })
        #expect(uvButton.frame.size == uvSizeBefore, "Copy button must never resize when clicked")

        let metabButton = try #require(
            views(NSButton.self, in: window.contentView).first { $0.accessibilityLabel() == metabCopyLabel })
        let metabSizeBefore = metabButton.frame.size
        metabButton.performClick(nil)
        #expect(NSPasteboard.general.string(forType: .string) == SetupGuide.metabInstallCommand)
        #expect(await eventually(within: .seconds(10)) { metabButton.title == "Copied" })
        #expect(metabButton.frame.size == metabSizeBefore, "Copy button must never resize when clicked")

        let agentButton = try #require(
            views(NSButton.self, in: window.contentView).first { $0.accessibilityLabel() == agentCopyLabel })
        let agentSizeBefore = agentButton.frame.size
        agentButton.performClick(nil)
        #expect(NSPasteboard.general.string(forType: .string) == expectedInstructions)
        #expect(await eventually(within: .seconds(10)) { agentButton.title == "Copied" })
        #expect(agentButton.frame.size == agentSizeBefore, "Agent copy button must never resize when clicked")
    }

    @Test func cliSetupPromptWindowRendersSituationsAndManagesCallbacks() async throws {
        await runAppKitEventLoop()
        let home = "/Volumes/Home"
        let controller = CLISetupPromptWindowController()
        let window = try #require(controller.window)
        window.animationBehavior = .none
        defer { controller.closePrompt() }

        let continued = Recorder<Bool>()
        let dismissed = Recorder<Bool>()
        controller.onContinue = { continued.append(true) }
        controller.onDismiss = { dismissed.append(true) }

        // 1. Missing CLI
        let missing = StartupSetupPrompt(tried: [], home: home)
        controller.show(missing)
        #expect(window.isVisible)
        #expect(window.title == missing.windowTitle)
        try #require(await eventually(within: .seconds(10)) {
            views(NSTextField.self, in: window.contentView).contains { $0.stringValue == missing.headline }
        })
        #expect(!views(ExternalLinkButton.self, in: window.contentView).contains {
            $0.destination == ProjectLinks.releases
        })

        // 2. Outdated CLI
        let outdated = StartupSetupPrompt(
            tried: [CandidateOutcome(path: "\(home)/.local/bin/metab", source: .localBin, result: .tooOld(version: "0.12.0"))],
            home: home)
        controller.show(outdated)
        try #require(await eventually(within: .seconds(10)) {
            let fields = views(NSTextField.self, in: window.contentView)
            return fields.contains { $0.stringValue == outdated.headline }
                && fields.contains { $0.stringValue == outdated.detailText }
        })

        // 3. Unavailable (rejected) CLI with Releases link and unclipped layout
        let unavailable = StartupSetupPrompt(
            tried: [CandidateOutcome(path: "\(home)/.local/bin/metab", source: .localBin, result: .rejected("probe failed"))],
            home: home)
        controller.show(unavailable)
        try #require(await eventually(within: .seconds(10)) {
            views(ExternalLinkButton.self, in: window.contentView).contains {
                $0.destination == ProjectLinks.releases
            }
        })
        let contentBounds = try #require(window.contentView).bounds
        for button in views(NSButton.self, in: window.contentView) {
            let rect = button.convert(button.bounds, to: window.contentView)
            #expect(rect.minY >= 0 && rect.maxY <= contentBounds.height + 0.5)
        }

        // Clicking Continue Setup closes the prompt and fires onContinue without firing onDismiss.
        try #require(await eventually(within: .seconds(10)) {
            views(NSButton.self, in: window.contentView).contains { $0.title == unavailable.primaryActionLabel }
        })
        let continueButton = try #require(
            views(NSButton.self, in: window.contentView).first { $0.title == unavailable.primaryActionLabel })
        continueButton.performClick(nil)
        #expect(!window.isVisible)
        #expect(continued.all.count == 1)
        #expect(dismissed.all.isEmpty)

        // Programmatic closePrompt() closes without firing onDismiss.
        controller.show(missing)
        #expect(window.isVisible)
        controller.closePrompt()
        #expect(!window.isVisible)
        #expect(continued.all.count == 1)
        #expect(dismissed.all.isEmpty)

        // Clicking Cancel closes and fires onDismiss once.
        controller.show(missing)
        try #require(await eventually(within: .seconds(10)) {
            views(NSButton.self, in: window.contentView).contains { $0.title == missing.secondaryActionLabel }
        })
        let cancelButton = try #require(
            views(NSButton.self, in: window.contentView).first { $0.title == missing.secondaryActionLabel })
        cancelButton.performClick(nil)
        #expect(!window.isVisible)
        #expect(dismissed.all.count == 1)

        // Closing via window close button fires onDismiss once.
        controller.show(missing)
        #expect(window.isVisible)
        window.close()
        #expect(!window.isVisible)
        #expect(dismissed.all.count == 2)
    }

    @Test func welcomePromptRendersMenuGuidanceWithoutExternalLinkButtons() async throws {
        await runAppKitEventLoop()
        let controller = CLISetupPromptWindowController()
        let window = try #require(controller.window)
        window.animationBehavior = .none
        defer { controller.closePrompt() }

        let actions = Recorder<StartupSetupPrompt.ActionTarget>()
        let dismissed = Recorder<Bool>()
        controller.onAction = { actions.append($0) }
        controller.onDismiss = { dismissed.append(true) }

        let currentReport = UpdateReport(
            status: "up_to_date",
            remoteStatus: "ok",
            checkedAt: "2027-01-01T12:00:00Z",
            cli: .init(installed: "0.22.0", appMinimum: "0.22.0", latest: "0.22.0", behindAppMinimum: false, updateAvailable: false),
            app: .init(installed: "0.3.3", cliMinimum: "0.2.0", latest: "0.3.3", behindCLIMinimum: false, updateAvailable: false),
            recommendations: [])
        let welcome = try #require(
            StartupSetupPrompt.welcome(appVersion: "0.3.3", report: currentReport, isFirstLaunchOfVersion: true))
        controller.show(welcome)
        #expect(window.isVisible)
        #expect(window.title == welcome.windowTitle)

        try #require(await eventually(within: .seconds(10)) {
            let fields = views(NSTextField.self, in: window.contentView)
            return fields.contains { $0.stringValue == welcome.headline }
                && welcome.guidanceNotes.allSatisfy { note in
                    fields.contains { $0.stringValue == note && $0.isSelectable && !$0.isEditable }
                }
        })
        #expect(
            views(ExternalLinkButton.self, in: window.contentView).isEmpty,
            "Welcome prompt should point users to Settings… and Help instead of rendering external website/doc links")

        let contentView = try #require(window.contentView)
        let contentBounds = contentView.bounds
        let continueButton = try #require(
            views(NSButton.self, in: contentView).first { $0.title == "Continue" })
        let continueRect = continueButton.convert(continueButton.bounds, to: contentView)
        #expect(
            continueRect.minY >= 0 && continueRect.maxY <= contentBounds.height + 0.5,
            "Continue button must fit within content bounds (\(continueRect) in \(contentBounds))")

        continueButton.performClick(nil)
        #expect(!window.isVisible)
        #expect(actions.all == [.dismiss])
        #expect(dismissed.all.isEmpty)

        // First-launch Welcome with an update recommendation keeps its primary action CTA
        // and menu guidance without rendering external website/documentation link buttons.
        let optionalCLI = UpdateReport(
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
        let welcomeWithUpdate = try #require(
            StartupSetupPrompt.welcome(appVersion: "0.3.3", report: optionalCLI, isFirstLaunchOfVersion: true))
        controller.show(welcomeWithUpdate)
        try #require(await eventually(within: .seconds(10)) {
            let fields = views(NSTextField.self, in: window.contentView)
            return fields.contains { $0.stringValue == welcomeWithUpdate.leadText }
                && welcomeWithUpdate.guidanceNotes.allSatisfy { note in
                    fields.contains { $0.stringValue == note }
                }
        })
        #expect(views(ExternalLinkButton.self, in: window.contentView).isEmpty)
        let setupButton = try #require(
            views(NSButton.self, in: window.contentView).first { $0.title == "Open CLI Setup" })
        setupButton.performClick(nil)
        #expect(!window.isVisible)
        #expect(actions.all == [.dismiss, .openCLISetup])
    }

    /// mb-3v6v: About previously reported only the native macOS app version without naming
    /// the connected `metab` CLI backend version.
    @Test func aboutPanelIncludesConnectedMetabCLIVersionAndOmitsItWhenDisconnected() async throws {
        await runAppKitEventLoop()
        let identity = AppIdentity(infoDictionary: [
            "CFBundleName": "Metabrowser",
            "CFBundleIdentifier": "io.github.jlevy.metabrowser.dev",
            "CFBundleShortVersionString": "0.1.0",
            "CFBundleVersion": "2466",
            AppIdentity.variantKey: "dev",
            AppIdentity.commitKey: "abc1234def567890",
        ])

        let connected = AppDelegate.aboutPanelOptions(identity: identity, metabVersion: "0.19.0")
        #expect(connected[.applicationVersion] as? String == "0.1.0-dev")
        #expect(connected[.version] as? String == "2466 · abc1234")
        let connectedCredits = try #require(connected[.credits] as? NSAttributedString).string
        #expect(connectedCredits.contains("metab CLI v0.19.0"))
        #expect(connectedCredits.contains(ProjectLinks.authorName))
        #expect(connectedCredits.contains(ProjectLinks.repository.absoluteString))
        #expect(connectedCredits.contains(AppDelegate.aboutLicenseNotice))

        let disconnected = AppDelegate.aboutPanelOptions(identity: identity, metabVersion: nil)
        #expect(disconnected[.applicationVersion] as? String == "0.1.0-dev")
        #expect(disconnected[.version] as? String == "2466 · abc1234")
        let disconnectedCredits = try #require(disconnected[.credits] as? NSAttributedString).string
        #expect(!disconnectedCredits.contains("metab CLI"))
        #expect(disconnectedCredits.contains(ProjectLinks.authorName))
        #expect(disconnectedCredits.contains(ProjectLinks.repository.absoluteString))
        #expect(disconnectedCredits.contains(AppDelegate.aboutLicenseNotice))

        // Verify AppKit's live standard About panel reflects the connected CLI version and
        // keeps both its version line and credits text view selectable.
        let beforeFirst = Set(NSApp.windows.map(ObjectIdentifier.init))
        NSApp.orderFrontStandardAboutPanel(options: disconnected)
        let firstPanel = try #require(NSApp.windows.first { !beforeFirst.contains(ObjectIdentifier($0)) })
        let beforeText = views(NSTextView.self, in: firstPanel.contentView).map(\.string).joined()
        #expect(!beforeText.contains("metab CLI"))
        #expect(beforeText.contains(AppDelegate.aboutLicenseNotice))
        firstPanel.orderOut(nil)

        let beforeSecond = Set(NSApp.windows.map(ObjectIdentifier.init))
        NSApp.orderFrontStandardAboutPanel(options: connected)
        let secondPanel = try #require(NSApp.windows.first { !beforeSecond.contains(ObjectIdentifier($0)) })
        defer { secondPanel.orderOut(nil) }
        let versionLine = try #require(
            views(NSTextField.self, in: secondPanel.contentView).first {
                $0.stringValue.contains("0.1.0-dev")
            })
        #expect(versionLine.isSelectable)
        let creditsView = try #require(
            views(NSTextView.self, in: secondPanel.contentView).first { $0.string.contains("metab CLI v0.19.0") })
        #expect(creditsView.isSelectable)
        #expect(creditsView.string.contains(AppDelegate.aboutLicenseNotice))
        // Both version lines in the standard About panel share the same font size and ink.
        let cliFont = try #require(
            creditsView.textStorage?.attribute(.font, at: 0, effectiveRange: nil) as? NSFont)
        let cliColor = try #require(
            creditsView.textStorage?.attribute(.foregroundColor, at: 0, effectiveRange: nil) as? NSColor)
        #expect(cliFont.pointSize == versionLine.font?.pointSize)
        #expect(cliColor == versionLine.textColor)
    }

    /// mb-3v6v: `StartingView` previously centered the entire VStack, so appearing or
    /// re-wrapping waiting and clone-progress details shifted the spinner and primary
    /// status row up and down.
    @Test func startingStatusViewAnchorsSpinnerAndHeadlineWhenDetailsAppearAndWrap() async throws {
        await runAppKitEventLoop()
        let status = WindowStatus()
        let folderName = "metabrowser"
        let folderPath = "https://github.com/jlevy/metabrowser"
        let hosting = NSHostingController(rootView: StatusView(
            folderName: folderName,
            folderPath: folderPath,
            status: status,
            retry: {},
            openServerLog: {},
            showSettings: {}))
        hosting.sizingOptions = []
        let window = NSWindow(
            contentRect: NSRect(x: 100, y: 100, width: 760, height: 520),
            styleMask: [.titled, .closable, .resizable],
            backing: .buffered,
            defer: false)
        window.animationBehavior = .none
        window.isReleasedWhenClosed = false
        window.contentViewController = hosting
        window.setContentSize(NSSize(width: 760, height: 520))
        window.orderFront(nil)
        defer { window.orderOut(nil) }

        let headline = "Starting Metabrowser for \(folderName)…"
        func anchorFrames() -> (spinner: NSRect, headline: NSRect, path: NSRect)? {
            window.contentView?.layoutSubtreeIfNeeded()
            guard let spinner = views(NSProgressIndicator.self, in: window.contentView).first,
                  let titleField = views(NSTextField.self, in: window.contentView).first(where: { $0.stringValue == headline }),
                  let pathField = views(NSTextField.self, in: window.contentView).first(where: { $0.stringValue == folderPath })
            else { return nil }
            return (
                spinner: spinner.convert(spinner.bounds, to: nil),
                headline: titleField.convert(titleField.bounds, to: nil),
                path: pathField.convert(pathField.bounds, to: nil),
            )
        }

        try #require(await eventually(within: .seconds(10)) { anchorFrames() != nil })
        let baseline = try #require(anchorFrames())
        let baselineHeadlineField = try #require(
            views(NSTextField.self, in: window.contentView).first { $0.stringValue == headline })
        #expect(baselineHeadlineField.isSelectable)

        status.waitsForAnotherStart = true
        try #require(await eventually(within: .seconds(10)) {
            views(NSTextField.self, in: window.contentView).contains {
                $0.stringValue.contains("another repository has finished starting")
            }
        })
        let withWait = try #require(anchorFrames())
        #expect(abs(withWait.spinner.midY - baseline.spinner.midY) <= 0.5)
        #expect(abs(withWait.headline.midY - baseline.headline.midY) <= 0.5)
        #expect(abs(withWait.path.midY - baseline.path.midY) <= 0.5)

        let progress = StartProgress.status(
            "receiving objects: 42% (1,240/2,950), "
                + "334.0 MiB at 9.5 MiB/s (40 s), fetching additional packfiles and refs")
        let longProgress = progress.text
        status.progress = progress
        try #require(await eventually(within: .seconds(10)) {
            views(NSTextField.self, in: window.contentView).contains { $0.stringValue == longProgress }
        })
        let withWaitAndProgress = try #require(anchorFrames())
        #expect(abs(withWaitAndProgress.spinner.midY - baseline.spinner.midY) <= 0.5)
        #expect(abs(withWaitAndProgress.headline.midY - baseline.headline.midY) <= 0.5)
        #expect(abs(withWaitAndProgress.path.midY - baseline.path.midY) <= 0.5)

        let pathField = try #require(
            views(NSTextField.self, in: window.contentView).first { $0.stringValue == folderPath })
        let waitField = try #require(
            views(NSTextField.self, in: window.contentView).first {
                $0.stringValue.contains("another repository has finished starting")
            })
        let progressField = try #require(
            views(NSTextField.self, in: window.contentView).first { $0.stringValue == longProgress })
        #expect(progressField.isSelectable)
        #expect(progressField.convert(progressField.bounds, to: nil).maxY <= baseline.path.minY)
        // Every secondary message below the loading headline shares one font size and
        // rendered color (no off-scale `.callout` size or intermixed primary/secondary ink).
        func resolvedSRGB(_ color: NSColor?) -> NSColor? {
            var resolved: NSColor?
            window.effectiveAppearance.performAsCurrentDrawingAppearance {
                resolved = color?.usingColorSpace(.sRGB)
            }
            return resolved
        }
        func effectiveInk(of field: NSTextField) -> NSColor? {
            let attr = field.attributedStringValue.length > 0
                ? field.attributedStringValue.attribute(.foregroundColor, at: 0, effectiveRange: nil) as? NSColor
                : nil
            return resolvedSRGB(attr ?? field.textColor)
        }
        let expectedSecondary = try #require(resolvedSRGB(.secondaryLabelColor))
        let pathInk = try #require(effectiveInk(of: pathField))
        #expect(pathInk == expectedSecondary)
        for field in [pathField, waitField, progressField] {
            #expect(field.font?.pointSize == NSFont.systemFontSize)
            #expect(effectiveInk(of: field) == pathInk)
        }

        // Verify the anchor also holds steady at the minimum folder window size (480 × 320).
        status.waitsForAnotherStart = false
        status.progress = nil
        window.setContentSize(NSSize(width: 480, height: 320))
        try #require(await eventually(within: .seconds(10)) {
            !views(NSTextField.self, in: window.contentView).contains { $0.stringValue == longProgress }
        })
        let compactBaseline = try #require(anchorFrames())
        status.progress = progress
        try #require(await eventually(within: .seconds(10)) {
            views(NSTextField.self, in: window.contentView).contains { $0.stringValue == longProgress }
        })
        let compactWithProgress = try #require(anchorFrames())
        #expect(abs(compactWithProgress.spinner.midY - compactBaseline.spinner.midY) <= 0.5)
        #expect(abs(compactWithProgress.headline.midY - compactBaseline.headline.midY) <= 0.5)
        #expect(abs(compactWithProgress.path.midY - compactBaseline.path.midY) <= 0.5)
    }

    @Test func openURLPanelUsesIconNotRedProseAndOffersSetupButtonOnlyWhenNeeded() async throws {
        await runAppKitEventLoop()
        let opened = Recorder<OpenURLPanel.Request>()
        let recoveries = Recorder<SetupRecoveryAction>()
        let controller = OpenURLWindowController(
            onOpen: { opened.append($0) },
            onDrop: { _ in },
            onRecovery: { recoveries.append($0) })
        let window = try #require(controller.window)
        window.animationBehavior = .none
        controller.show()
        defer { window.close() }

        let field = try #require(views(NSTextField.self, in: window.contentView).first { $0.isEditable })
        let openButton = try #require(views(NSButton.self, in: window.contentView).first { $0.title == "Open" })
        let recoveryButton = try #require(
            views(NSButton.self, in: window.contentView).first { $0.title == SetupRecoveryAction.openCLISetup.buttonTitle })

        // Ordinary URL validation error: shows red icon + primary label ink, no CLI Setup button.
        field.stringValue = "gitlab.com/jlevy/metabrowser"
        controller.controlTextDidChange(Notification(name: NSControl.textDidChangeNotification, object: field))
        openButton.performClick(nil)
        let validationMessage = try #require(
            views(NSTextField.self, in: window.contentView).first {
                $0.stringValue == OpenURLEntry.Problem.notAFullURL.message
            })
        #expect(validationMessage.textColor == .labelColor)
        #expect(validationMessage.font?.pointSize == NSFont.systemFontSize)
        let errorIcon = try #require(views(NSImageView.self, in: window.contentView).first)
        #expect(errorIcon.contentTintColor == .systemRed)
        #expect(!errorIcon.isHidden)
        #expect(recoveryButton.isHidden)

        // Runtime unavailable error: offers direct Open CLI Setup… button wired to onRecovery.
        field.stringValue = "jlevy/metabrowser"
        controller.controlTextDidChange(Notification(name: NSControl.textDidChangeNotification, object: field))
        openButton.performClick(nil)
        let request = try #require(opened.all.last)
        controller.failed("Metabrowser needs the metab CLI.", recovery: .openCLISetup, for: request)
        #expect(!recoveryButton.isHidden)
        recoveryButton.performClick(nil)
        #expect(recoveries.all == [.openCLISetup])
    }

    /// Design-system invariant: native errors and warnings put semantic color on their
    /// SF Symbol icon and keep body prose in primary or secondary label ink, never bright
    /// `.systemRed` / `.systemOrange` text.
    @Test func nativeErrorProseNeverUsesSystemRedOrOrangeTextColor() throws {
        let packageRoot = URL(filePath: #filePath).deletingLastPathComponent().deletingLastPathComponent()
            .deletingLastPathComponent()
        let appSources = packageRoot.appending(path: "Sources/Metabrowser")
        let files = FileManager.default.enumerator(at: appSources, includingPropertiesForKeys: nil)?
            .compactMap { $0 as? URL }.filter { $0.pathExtension == "swift" } ?? []
        let forbidden = try Regex(#"\.textColor\s*=\s*\.(?:systemRed|systemOrange)\b"#)
        let offenders = files.filter { file in
            (try? String(contentsOf: file, encoding: .utf8))?.contains(forbidden) == true
        }
        #expect(offenders.isEmpty, "use a tinted error/warning SF Symbol with .labelColor text in \(offenders.map(\.lastPathComponent))")
    }

    @Test func cliSetupShowsRecommendedVersionNeutralChooseNoticeAndRestartButton() async throws {
        let fixture = await fixture()
        let window = fixture.window
        fixture.runtime.notice = "Selected metab \(MetabRequirement.minimum). Already-open folders keep their previous version until restarted."
        fixture.runtime.noticeIsWarning = false
        fixture.runtime.differingOpenFoldersCount = 2
        fixture.controller.show(.cliSetup)
        defer { window.orderOut(nil) }
        try #require(await eventually(within: .seconds(10)) {
            views(NSTextField.self, in: window.contentView).contains {
                $0.stringValue.contains("app recommends \(MetabRequirement.minimum)+")
            }
        })
        let fields = views(NSTextField.self, in: window.contentView).map(\.stringValue)
        let buttons = views(NSButton.self, in: window.contentView).map(\.title)
        #expect(fields.contains { $0.contains("Already-open folders keep their previous version") })
        #expect(buttons.contains("Restart Open Folders"))

        // Even with no choose-notice (for example after clicking Later on the restart sheet),
        // differing open folders still expose the inline Restart Open Folder(s) control.
        fixture.runtime.notice = nil
        fixture.runtime.differingOpenFoldersCount = 1
        #expect(await eventually(within: .seconds(10)) {
            views(NSButton.self, in: window.contentView).contains { $0.title == "Restart Open Folder" }
        })
    }

    @Test func updatesTabRendersPrioritizedAppAndCLIUpdateCardsAndUpToDateState() async throws {
        let fixture = await fixture()
        let window = fixture.window
        fixture.updates.report = UpdateReport(
            status: "action_required",
            remoteStatus: "ok",
            checkedAt: "2027-01-01T12:00:00Z",
            cli: .init(installed: "0.20.0", appMinimum: "0.21.0", latest: "0.22.0", behindAppMinimum: true, updateAvailable: true),
            app: .init(installed: "0.3.2", cliMinimum: "0.2.0", latest: "0.3.3", behindCLIMinimum: false, updateAvailable: true),
            recommendations: [
                .init(
                    id: "app_update", priority: 1, severity: "recommended",
                    title: "Update Metabrowser to 0.3.3",
                    summary: "Metabrowser 0.3.2 is installed; 0.3.3 is available.",
                    action: "Visit https://metabrowser.dev, download the latest disk image, quit Metabrowser, drag it to Applications to replace your current copy, and reopen.",
                    command: nil,
                    url: ProjectLinks.website.absoluteString),
                .init(
                    id: "cli_minimum", priority: 2, severity: "required",
                    title: "Update metab to 0.21.0 or later",
                    summary: "metab 0.20.0 is older than 0.21.0, recommended by this Metabrowser app.",
                    action: "Update metab in your terminal or open Settings > CLI Setup.",
                    command: SetupGuide.metabInstallCommand,
                    url: ProjectLinks.installationGuide.absoluteString),
            ])
        fixture.controller.show(.updates)
        defer { window.orderOut(nil) }
        try #require(await eventually(within: .seconds(10)) {
            views(NSTextField.self, in: window.contentView).contains {
                $0.stringValue.contains("Metabrowser 0.3.2 is installed")
            }
        })
        let fields = views(NSTextField.self, in: window.contentView).map(\.stringValue)
        let buttons = views(NSButton.self, in: window.contentView).map(\.title)
        #expect(fields.contains { $0 == "Update Metabrowser to 0.3.3" })
        #expect(fields.contains { $0 == "Update metab to 0.21.0 or later" })
        #expect(buttons.contains("Open metabrowser.dev"))
        #expect(buttons.contains("Open CLI Setup"))

        // Partial remote check where app.latest succeeded and matches installed shows "Up to date".
        fixture.updates.report = UpdateReport(
            status: "partial",
            remoteStatus: "partial",
            checkedAt: "2027-01-01T12:00:00Z",
            cli: .init(installed: "0.22.0", appMinimum: "0.21.0", latest: nil, behindAppMinimum: false, updateAvailable: false),
            app: .init(installed: "0.3.3", cliMinimum: "0.2.0", latest: "0.3.3", behindCLIMinimum: false, updateAvailable: false),
            recommendations: [])
        #expect(await eventually(within: .seconds(10)) {
            views(NSTextField.self, in: window.contentView).contains { $0.stringValue == "Up to date" }
        })

        // App behind CLI minimum shows "Update required" badge.
        fixture.updates.report = UpdateReport(
            status: "action_required",
            remoteStatus: "offline",
            checkedAt: nil,
            cli: .init(installed: "0.22.0", appMinimum: "0.21.0", latest: nil, behindAppMinimum: false, updateAvailable: false),
            app: .init(installed: "0.1.0", cliMinimum: "0.2.0", latest: nil, behindCLIMinimum: true, updateAvailable: true),
            recommendations: [])
        #expect(await eventually(within: .seconds(10)) {
            views(NSTextField.self, in: window.contentView).contains { $0.stringValue == "Update required" }
        })

        // Invalidate clears stale report and error immediately (for runtime upgrades/switches).
        fixture.updates.errorMessage = "stale"
        fixture.updates.invalidate()
        #expect(fixture.updates.report == nil)
        #expect(fixture.updates.errorMessage == nil)
        #expect(!fixture.updates.isChecking)

        // When no runnable CLI is selected because 0.21.0 was rejected as too old, Updates
        // shows the discovered version rather than "not installed".
        fixture.runtime.setup = nil
        fixture.runtime.tried = [
            CandidateOutcome(path: "/Volumes/Home/.local/bin/metab", source: .localBin, result: .tooOld(version: "0.21.0"))
        ]
        fixture.updates.report = UpdateReport.localFallback(
            appVersion: "0.3.3",
            discoveredCLI: DiscoveredCLI.classify(setup: nil, tried: fixture.runtime.tried),
            appMinimumCLI: MetabRequirement.minimum,
            manifest: nil,
            isOffline: true)
        #expect(await eventually(within: .seconds(10)) {
            let texts = views(NSTextField.self, in: window.contentView).map(\.stringValue)
            return texts.contains { $0.contains("metab 0.21.0 (below required \(MetabRequirement.minimum))") }
                && texts.contains("Update required")
                && !texts.contains("Not installed")
        })
        fixture.runtime.setup = Self.setup
        fixture.runtime.tried = []

        fixture.updates.report = UpdateReport(
            status: "up_to_date",
            remoteStatus: "ok",
            checkedAt: "2027-01-01T12:00:00Z",
            cli: .init(installed: "0.22.0", appMinimum: "0.21.0", latest: "0.22.0", behindAppMinimum: false, updateAvailable: false),
            app: .init(installed: "0.3.3", cliMinimum: "0.2.0", latest: "0.3.3", behindCLIMinimum: false, updateAvailable: false),
            recommendations: [])
        #expect(await eventually(within: .seconds(10)) {
            views(NSTextField.self, in: window.contentView).contains {
                $0.stringValue == "Metabrowser and metab are up to date."
            }
        })
    }

    @Test func cliSetupThreePartHubRendersMetabGhAndSkillStatesAndNavigatesToCheckSetup() async throws {
        // 1. Disconnected with uv already installed: marks uv ready instead of telling user to install uv.
        let home = "/Volumes/Home"
        let disconnected = await fixture(setup: nil)
        disconnected.runtime.guide = SetupGuide(
            tried: [],
            binDirectory: "\(home)/.local/bin",
            home: home,
            uvInstalled: true,
            uvPath: "/opt/homebrew/bin/uv")
        disconnected.controller.show(.cliSetup)
        defer { disconnected.window.orderOut(nil) }

        try #require(await eventually(within: .seconds(10)) {
            let texts = views(NSTextField.self, in: disconnected.window.contentView).map(\.stringValue)
            return texts.contains("1. metab CLI")
                && texts.contains("2. GitHub CLI (gh)")
                && texts.contains("3. Agent & Skill Setup")
                && texts.contains("uv is installed")
                && texts.contains("Install metab first")
        })
        let disconnectedButtons = views(NSButton.self, in: disconnected.window.contentView)
        #expect(!disconnectedButtons.contains { $0.accessibilityLabel() == "Copy \(SetupGuide.uvInstallCommand)" })
        #expect(disconnectedButtons.contains { $0.accessibilityLabel() == "Copy \(SetupGuide.metabInstallCommand)" })
        #expect(disconnectedButtons.contains { $0.accessibilityLabel() == "Copy \(SetupGuide.ghInstallCommand)" })
        #expect(disconnectedButtons.contains { $0.accessibilityLabel() == "Copy \(SetupGuide.ghLoginCommand)" })

        // Clicking Open Check Setup… navigates directly to the Check Setup tab, and Open CLI Setup returns.
        let openDoctor = try #require(disconnectedButtons.first { $0.title == "Open Check Setup…" })
        openDoctor.performClick(nil)
        #expect(await eventually(within: .seconds(10)) { disconnected.controller.selected == .checkSetup })

        // 2. Connected hub across gh states (missing, too old, logged out, missing scope, ready, offline/network)
        //    and skill states (unchecked, unreadable, absent/pre-Phase-1, info, unmanaged-info, ok, outdated, modified).
        let connected = await fixture()
        connected.controller.show(.cliSetup)
        defer { connected.window.orderOut(nil) }

        // Before Doctor has answered, skill badge honestly reports "Not Checked" (not "Not Installed").
        try #require(await eventually(within: .seconds(10)) {
            views(NSTextField.self, in: connected.window.contentView).contains {
                $0.stringValue == "Not Checked"
            }
        })

        // When Doctor returns `.unreadable`, skill badge reports "Unavailable".
        connected.checkSetup.answer = .unreadable(reason: "timed out", output: [])
        try #require(await eventually(within: .seconds(10)) {
            views(NSTextField.self, in: connected.window.contentView).contains {
                $0.stringValue == "Unavailable"
            }
        })

        // Pre-Phase-1 Doctor payload (no skill row) + gh_missing
        connected.checkSetup.answer = .report(DoctorReport(
            ok: true,
            rows: [
                .init(id: "github", title: "GitHub CLI", state: .warning, summary: "gh not found"),
            ],
            hasChecks: true,
            github: .init(
                state: .ghMissing,
                message: "Metabrowser could not find GitHub CLI (gh).",
                ghMinimum: "2.81.0",
                remedy: .init(text: "Install GitHub CLI.", command: "brew install gh", url: ProjectLinks.ghInstallation))))
        try #require(await eventually(within: .seconds(10)) {
            let texts = views(NSTextField.self, in: connected.window.contentView).map(\.stringValue)
            return texts.contains("Ready")
                && texts.contains("Not Installed")
                && texts.contains { $0.contains("Local folders and Git history work fine without gh") }
                && views(NSButton.self, in: connected.window.contentView).contains {
                    $0.accessibilityLabel() == "Copy \(SetupGuide.skillInstallCommand)"
                }
        })

        // gh_too_old (Homebrew remedy) + skill info (post-Phase-1 uninstalled)
        connected.checkSetup.answer = .report(DoctorReport(
            ok: true,
            rows: [
                .init(
                    id: "skill", title: "Agent skill", state: .info,
                    summary: "No managed agent skill is installed.",
                    remedy: .init(text: "Install skill:", command: "metab skill install --global")),
            ],
            hasChecks: true,
            github: .init(
                state: .ghTooOld,
                message: "gh 2.80.0 is too old.",
                ghPath: "/opt/homebrew/bin/gh",
                ghVersion: "2.80.0",
                ghMinimum: "2.81.0",
                remedy: .init(text: "Update GitHub CLI.", command: "brew upgrade gh"))))
        try #require(await eventually(within: .seconds(10)) {
            let texts = views(NSTextField.self, in: connected.window.contentView).map(\.stringValue)
            return texts.contains("Update Needed")
                && texts.contains { $0.contains("Found gh 2.80.0") }
                && views(NSButton.self, in: connected.window.contentView).contains {
                    $0.accessibilityLabel() == "Copy brew upgrade gh"
                }
        })

        // gh_too_old (URL-only non-Homebrew remedy: never fabricates `brew upgrade gh`)
        // + unmanaged skill info row (`metab skill status`: renders summary and omits install-flag helper text).
        connected.checkSetup.answer = .report(DoctorReport(
            ok: true,
            rows: [
                .init(
                    id: "skill", title: "Agent skill", state: .info,
                    summary: "Found unmanaged skill directory at ~/.agents/skills/metabrowser.",
                    remedy: .init(text: "Inspect skill status:", command: "metab skill status")),
            ],
            hasChecks: true,
            github: .init(
                state: .ghTooOld,
                message: "gh 2.80.0 is too old.",
                ghPath: "/usr/local/custom/gh",
                ghVersion: "2.80.0",
                ghMinimum: "2.81.0",
                remedy: .init(text: "Download a newer gh from cli.github.com.", command: nil, url: ProjectLinks.ghInstallation))))
        try #require(await eventually(within: .seconds(10)) {
            let texts = views(NSTextField.self, in: connected.window.contentView).map(\.stringValue)
            let buttons = views(NSButton.self, in: connected.window.contentView)
            return texts.contains("Download a newer gh from cli.github.com.")
                && !buttons.contains { $0.accessibilityLabel() == "Copy brew upgrade gh" }
                && texts.contains("Found unmanaged skill directory at ~/.agents/skills/metabrowser.")
                && buttons.contains { $0.accessibilityLabel() == "Copy metab skill status" }
                && !texts.contains { $0.contains("Use --project for a repository-local install") }
        })

        // not_logged_in + skill outdated
        connected.checkSetup.answer = .report(DoctorReport(
            ok: true,
            rows: [
                .init(
                    id: "skill", title: "Agent skill", state: .warning,
                    summary: "installed agent skill (global) differs from metab 0.22.0",
                    remedy: .init(text: "Update skill:", command: "metab skill install --global")),
            ],
            hasChecks: true,
            github: .init(
                state: .notLoggedIn,
                message: "GitHub CLI is not signed in to github.com.",
                ghPath: "/opt/homebrew/bin/gh",
                ghVersion: "2.98.0",
                ghMinimum: "2.81.0",
                remedy: .init(text: "Sign in:", command: "gh auth login --hostname github.com"))))
        try #require(await eventually(within: .seconds(10)) {
            let texts = views(NSTextField.self, in: connected.window.contentView).map(\.stringValue)
            return texts.contains("Not Signed In") && texts.contains("Update available")
        })

        // ready (@octo-reader) + skill ok (Up to date)
        connected.checkSetup.answer = .report(DoctorReport(
            ok: true,
            rows: [
                .init(
                    id: "skill", title: "Agent skill", state: .ok,
                    summary: "installed agent skill (global) matches metab 0.22.0"),
            ],
            hasChecks: true,
            github: .init(
                state: .ok,
                message: "Signed in as octo-reader.",
                ghPath: "/opt/homebrew/bin/gh",
                ghVersion: "2.98.0",
                ghMinimum: "2.81.0",
                account: "octo-reader")))
        try #require(await eventually(within: .seconds(10)) {
            let texts = views(NSTextField.self, in: connected.window.contentView).map(\.stringValue)
            return texts.contains("@octo-reader")
                && texts.contains("gh 2.98.0")
                && texts.contains("Up to date")
        })

        // offline + skill local modifications
        connected.checkSetup.answer = .report(DoctorReport(
            ok: true,
            rows: [
                .init(
                    id: "skill", title: "Agent skill", state: .warning,
                    summary: "installed agent skill (global) has local modifications",
                    remedy: .init(text: "Inspect changes:", command: "metab skill status")),
            ],
            hasChecks: true,
            github: .init(
                state: .networkError,
                message: "Offline mode skipped checking GitHub CLI authentication.",
                ghPath: "/opt/homebrew/bin/gh",
                ghVersion: "2.98.0",
                ghMinimum: "2.81.0",
                account: "octo-reader")))
        try #require(await eventually(within: .seconds(10)) {
            let texts = views(NSTextField.self, in: connected.window.contentView).map(\.stringValue)
            return texts.contains("Offline")
                && texts.contains("Offline mode skipped checking GitHub CLI authentication.")
                && texts.contains("Local modifications")
        })

        // Real network/DNS error keeps its message and reports "Network Error" instead of "Offline".
        connected.checkSetup.answer = .report(DoctorReport(
            ok: true,
            rows: [],
            hasChecks: true,
            github: .init(
                state: .networkError,
                message: "Could not reach api.github.com (DNS lookup failed).",
                ghPath: "/opt/homebrew/bin/gh",
                ghVersion: "2.98.0",
                ghMinimum: "2.81.0")))
        try #require(await eventually(within: .seconds(10)) {
            let texts = views(NSTextField.self, in: connected.window.contentView).map(\.stringValue)
            return texts.contains("Network Error")
                && texts.contains("Could not reach api.github.com (DNS lookup failed).")
        })

        // Check Setup tab renders local-only note on GitHub CLI warning and Open CLI Setup button.
        connected.checkSetup.answer = .report(DoctorReport(
            ok: true,
            rows: [
                .init(id: "github", title: "GitHub CLI", state: .warning, summary: "GitHub CLI not found."),
            ],
            hasChecks: true))
        connected.controller.show(.checkSetup)
        try #require(await eventually(within: .seconds(10)) {
            views(NSTextField.self, in: connected.window.contentView).contains {
                $0.stringValue.contains("Local folders and Git history work fine without gh")
            } && views(NSButton.self, in: connected.window.contentView).contains {
                $0.title == "Open CLI Setup"
            }
        })
        let backToSetup = try #require(
            views(NSButton.self, in: connected.window.contentView).first { $0.title == "Open CLI Setup" })
        backToSetup.performClick(nil)
        #expect(await eventually(within: .seconds(10)) { connected.controller.selected == .cliSetup })
    }

    @Test func statusViewGitHubFailureExposesBothCLISetupAndCheckSetupButtons() async throws {
        await runAppKitEventLoop()
        let status = WindowStatus()
        let repo = URL(string: "https://github.com/octo/absent")!
        let failure = ServerFailure(
            summary: "exit status 1",
            recentOutput: [GitHubFailureSamples.ghTooOld]
        ).diagnosingGitHub(repository: repo)
        #expect(failure.gitHub?.kind == .gitHubCLITooOld)
        status.phase = .failed(failure)

        let openedSetup = Recorder<Bool>()
        let openedDoctor = Recorder<Bool>()
        let hosting = NSHostingController(rootView: StatusView(
            folderName: "absent",
            folderPath: repo.absoluteString,
            status: status,
            retry: {},
            openServerLog: {},
            showSettings: { openedSetup.append(true) },
            openCheckSetup: { openedDoctor.append(true) }))
        hosting.sizingOptions = []
        let window = NSWindow(
            contentRect: NSRect(x: 100, y: 100, width: 760, height: 520),
            styleMask: [.titled, .closable, .resizable],
            backing: .buffered,
            defer: false)
        window.animationBehavior = .none
        window.isReleasedWhenClosed = false
        window.contentViewController = hosting
        window.setContentSize(NSSize(width: 760, height: 520))
        window.orderFront(nil)
        defer { window.orderOut(nil) }

        try #require(await eventually(within: .seconds(10)) {
            let buttons = views(NSButton.self, in: window.contentView)
            return buttons.contains { $0.title == "CLI Setup…" }
                && buttons.contains { $0.title == "Check Setup…" }
                && views(NSTextField.self, in: window.contentView).contains {
                    $0.stringValue == "GitHub CLI needs an update"
                }
        })
        let cliButton = try #require(
            views(NSButton.self, in: window.contentView).first { $0.title == "CLI Setup…" })
        let doctorButton = try #require(
            views(NSButton.self, in: window.contentView).first { $0.title == "Check Setup…" })
        cliButton.performClick(nil)
        doctorButton.performClick(nil)
        #expect(openedSetup.all == [true])
        #expect(openedDoctor.all == [true])

        // At minimum browser window width (480pt), the two-row button layout stays completely
        // inside contentView bounds with zero horizontal overflow.
        window.setContentSize(NSSize(width: 480, height: 520))
        try #require(await eventually(within: .seconds(10)) {
            guard let contentView = window.contentView else { return false }
            contentView.layoutSubtreeIfNeeded()
            let buttons = views(NSButton.self, in: contentView)
            return buttons.count >= 5 && buttons.allSatisfy { button in
                let rect = button.convert(button.bounds, to: contentView)
                return rect.minX >= 0 && rect.maxX <= contentView.bounds.width + 0.5
            }
        })
    }

    /// `tests/golden/cli-doctor.tryscript.md`'s `metab --doctor --json`, as `DoctorReportTests` reads it.
    private func doctorTranscript() throws -> [String] {
        let root = URL(filePath: #filePath).deletingLastPathComponent().deletingLastPathComponent()
            .deletingLastPathComponent().deletingLastPathComponent().deletingLastPathComponent()
        let golden = try String(
            contentsOf: root.appending(path: "tests/golden/cli-doctor.tryscript.md"), encoding: .utf8)
        let all = golden.split(separator: "\n", omittingEmptySubsequences: false).map(String.init)
        let start = try #require(all.firstIndex(of: "$ metab doctor --json")) + 1
        let end = try #require(all[start...].firstIndex { $0.hasPrefix("? ") })
        return Array(all[start..<end])
    }
}
