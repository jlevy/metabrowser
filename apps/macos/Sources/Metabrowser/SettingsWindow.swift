import AppKit
import ShellCore
import SwiftUI

/// Shared typography for Metabrowser > Settings… and its startup setup prompt: one
/// legible proportional size (`NSFont.systemFontSize`) for headings, labels, and
/// primary/secondary prose, and a smaller monospaced size (`NSFont.smallSystemFontSize`)
/// for copyable commands, agent instructions, paths, and raw diagnostic reports.
enum SettingsTypography {
    static let heading: Font = .headline
    static let body: Font = .body
    static let monospaced: Font = .system(size: NSFont.smallSystemFontSize, design: .monospaced)

    static let bodyNSFont: NSFont = .systemFont(ofSize: NSFont.systemFontSize)
    static let monospacedNSFont: NSFont = .monospacedSystemFont(
        ofSize: NSFont.smallSystemFontSize, weight: .regular)
}

/// The panes of Metabrowser > Settings…, in the order of their toolbar tabs.
enum SettingsTab: Int, CaseIterable {
    /// Finding, installing, updating, and choosing `metab`.
    case cliSetup
    /// Session restore and external-link preferences.
    case general
    /// Local Built-in Plugins, Cache, and Logs directories.
    case folders
    /// The plugins a new server discovers with the selected `metab`.
    case plugins
    /// The report of `metab --doctor --json`, which Help > Check Setup… also shows.
    case checkSetup
    /// Version checks for Metabrowser.app and `metab`, which Metabrowser > Check for Updates… opens.
    case updates

    var label: String {
        switch self {
        case .cliSetup: "CLI Setup"
        case .general: "General"
        case .folders: "Folders"
        case .plugins: "Plugins"
        case .checkSetup: "Check Setup"
        case .updates: "Updates"
        }
    }

    /// The tab's symbol, beside its label: the label names the pane, so the image is
    /// decorative and says nothing to assistive apps.
    var image: NSImage? {
        switch self {
        case .cliSetup: NSImage(systemSymbolName: "terminal", accessibilityDescription: nil)
        case .general: NSImage(systemSymbolName: "gearshape", accessibilityDescription: nil)
        case .folders: NSImage(systemSymbolName: "folder", accessibilityDescription: nil)
        case .plugins: NSImage(systemSymbolName: "puzzlepiece.extension", accessibilityDescription: nil)
        case .checkSetup: NSImage(systemSymbolName: "stethoscope", accessibilityDescription: nil)
        case .updates: NSImage(systemSymbolName: "arrow.triangle.2.circlepath", accessibilityDescription: nil)
        }
    }
}

/// The Settings window: a toolbar of tabs, one per `SettingsTab`, as macOS's own settings
/// windows have. AppKit owns the viewport; changing a pane or its contents keeps the
/// size the reader chose, and each pane owns its scrolling.
final class SettingsWindowController: NSWindowController {
    /// A little more room for paths than the original preference window. The minimum
    /// fits the native toolbar and the run/copy/report/help actions without crowding;
    /// the body scrolls at that height (`SettingsWindowTests`).
    static let initialContentSize = NSSize(width: 760, height: 600)
    static let minimumContentSize = NSSize(width: 600, height: 380)

    private let tabs = SettingsTabsController()

    /// A pane came on screen: its tab was chosen. `show(_:)` calls it too, for the pane it
    /// brings forward.
    var onShow: (SettingsTab) -> Void = { _ in }

    init(
        runtime: RuntimeModel, runtimeActions: RuntimeActions, plugins: PluginListModel,
        checkSetup: CheckSetupModel, checkSetupActions: CheckSetupActions,
        updates: UpdatesModel = UpdatesModel(),
        updatesActions: UpdatesActions = UpdatesActions(
            checkAgain: {},
            openWebsite: { NSWorkspace.shared.open($0) },
            openCLISetup: {}),
        folders: SettingsFolders, app: AppIdentity = appIdentity
    ) {
        tabs.tabStyle = .toolbar
        let openSetup: () -> Void = { [weak tabs] in
            tabs?.selectedTabViewItemIndex = SettingsTab.cliSetup.rawValue
        }
        let openCheckSetup: () -> Void = { [weak tabs] in
            tabs?.selectedTabViewItemIndex = SettingsTab.checkSetup.rawValue
        }
        let openUpdates: () -> Void = { [weak tabs] in
            tabs?.selectedTabViewItemIndex = SettingsTab.updates.rawValue
        }
        var resolvedUpdatesActions = updatesActions
        resolvedUpdatesActions.openCLISetup = openSetup
        resolvedUpdatesActions.openCheckSetup = openCheckSetup
        for tab in SettingsTab.allCases {
            let pane: NSViewController =
                switch tab {
                case .cliSetup:
                    Self.pane(CLISetupView(
                        model: runtime, actions: runtimeActions, checkSetup: checkSetup, updates: updates,
                        openUpdates: openUpdates, openCheckSetup: openCheckSetup, app: app))
                case .general:
                    Self.pane(GeneralSettingsView())
                case .folders:
                    Self.pane(FoldersSettingsView(
                        runtime: runtime, plugins: plugins, folders: folders, openSetup: openSetup))
                case .plugins:
                    Self.pane(PluginsView(
                        runtime: runtime, model: plugins, refresh: runtimeActions.refresh,
                        openBuiltinPlugins: folders.openBuiltinPlugins, openSetup: openSetup))
                case .checkSetup:
                    Self.pane(CheckSetupView(
                        model: checkSetup, runtime: runtime, actions: checkSetupActions,
                        openSetup: openSetup))
                case .updates:
                    Self.pane(UpdatesView(
                        model: updates, runtime: runtime, app: app, actions: resolvedUpdatesActions))
                }
            // The window's title names the pane shown, as in the system's settings windows.
            pane.title = tab.label
            let item = NSTabViewItem(viewController: pane)
            item.label = tab.label
            item.image = tab.image
            tabs.addTabViewItem(item)
        }
        let window = NSWindow(contentViewController: tabs)
        window.styleMask = [.titled, .closable, .miniaturizable, .resizable]
        window.toolbarStyle = .preference
        window.contentMinSize = Self.minimumContentSize
        window.setContentSize(Self.initialContentSize)
        window.isReleasedWhenClosed = false
        super.init(window: window)
        tabs.didSelect = { [weak self] index in
            guard let self, let tab = SettingsTab(rawValue: index) else { return }
            onShow(tab)
        }
    }

    @available(*, unavailable)
    required init?(coder: NSCoder) { fatalError("unused") }

    /// The pane on screen, or the one the window shows when it next opens.
    var selected: SettingsTab { SettingsTab(rawValue: tabs.selectedTabViewItemIndex) ?? .cliSetup }

    /// Whether the Settings window is currently visible on screen.
    var isWindowVisible: Bool { window?.isVisible == true }

    private var placed = false

    /// Brings the window forward on `tab`, or on the pane it showed last.
    func show(_ tab: SettingsTab?) {
        if let tab, tab != selected {
            tabs.selectedTabViewItemIndex = tab.rawValue  // which calls `onShow`
        } else {
            onShow(selected)
        }
        showWindow(nil)
        if !placed, let window {
            placed = true
            Self.place(window)
        }
        window?.makeKeyAndOrderFront(nil)
    }

    private static func pane(_ view: some View) -> NSViewController {
        let hosting = NSHostingController(rootView: view)
        // A report or a newly chosen tab changes its contents, never the window size.
        hosting.sizingOptions = []
        return hosting
    }

    /// Sizes and centers the first presentation after AppKit has installed the toolbar.
    /// A small display takes precedence over the usual minimum; later shows keep the
    /// reader's frame, without adding a persisted preference.
    static func place(_ window: NSWindow, within visible: NSRect? = nil) {
        guard let visible = visible ?? (window.screen ?? NSScreen.main)?.visibleFrame else {
            window.center()
            return
        }
        let chrome = NSSize(
            width: window.frame.width - window.contentLayoutRect.width,
            height: window.frame.height - window.contentLayoutRect.height)
        window.contentMinSize = NSSize(
            width: min(minimumContentSize.width, max(0, visible.width - chrome.width)),
            height: min(minimumContentSize.height, max(0, visible.height - chrome.height)))
        let size = NSSize(
            width: min(initialContentSize.width + chrome.width, visible.width),
            height: min(initialContentSize.height + chrome.height, visible.height))
        window.setFrame(NSRect(
            x: visible.midX - size.width / 2, y: visible.midY - size.height / 2,
            width: size.width, height: size.height), display: false)
    }
}

/// Reports a chosen tab: `NSTabViewController` is its tab view's delegate.
private final class SettingsTabsController: NSTabViewController {
    var didSelect: (Int) -> Void = { _ in }

    override func tabView(_ tabView: NSTabView, didSelect tabViewItem: NSTabViewItem?) {
        super.tabView(tabView, didSelect: tabViewItem)
        guard let tabViewItem else { return }
        didSelect(tabView.indexOfTabViewItem(tabViewItem))
    }
}
