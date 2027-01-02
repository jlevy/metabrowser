import AppKit
import ShellCore
import SwiftUI

/// The plugins Settings > Plugins lists: `metab --plugins --json` from the selected
/// runtime, in a new server's environment (`PluginInventory`). It is read when the pane
/// first shows a runtime, and again on Refresh or when the runtime changes, and kept
/// while other panes show, so going back to the tab does not discover them again.
@Observable final class PluginListModel {
    /// The runtime the answer is for, or is being discovered for.
    private(set) var setup: RuntimeSetup?
    /// Nil while discovery runs, and while there is no runtime.
    private(set) var answer: PluginInventory.Answer?
    private(set) var isDiscovering = false
    @ObservationIgnored private var discovery: Task<Void, Never>?
    @ObservationIgnored private let run: CommandRunner.Run
    @ObservationIgnored private let environment: () -> [String: String]

    init(
        run: @escaping CommandRunner.Run = CommandRunner.live,
        environment: @escaping () -> [String: String] = { ProcessInfo.processInfo.environment }
    ) {
        self.run = run
        self.environment = environment
    }

    /// The pane shows `setup`: discovers its plugins unless they are listed or being
    /// discovered already.
    func show(_ setup: RuntimeSetup?) {
        guard setup != self.setup || (answer == nil && !isDiscovering) else { return }
        discover(setup)
    }

    /// Refresh always uses the setup the latest runtime search accepted.
    func refresh(_ setup: RuntimeSetup?) {
        discover(setup)
    }

    private func discover(_ setup: RuntimeSetup?) {
        discovery?.cancel()
        self.setup = setup
        answer = nil
        guard let setup else {
            isDiscovering = false
            discovery = nil
            return
        }
        isDiscovering = true
        let command = PluginInventory.spec(setup: setup, inherited: environment())
        let run = self.run
        discovery = Task { [weak self] in
            let result = await run(command, PluginInventory.timeout)
            guard !Task.isCancelled, let self else { return }
            answer = PluginInventory.answer(result)
            isDiscovering = false
            discovery = nil
        }
    }
}

/// Settings > Plugins.
struct PluginsView: View {
    let runtime: RuntimeModel
    let model: PluginListModel
    let refresh: () -> Void
    let openBuiltinPlugins: (URL) -> Void
    var openSetup: () -> Void = {}

    var body: some View {
        VStack(alignment: .leading, spacing: 12) {
            if let setup = runtime.setup {
                Text("Plugins for metab \(setup.runtime.version). \(RuntimeModel.refreshAdvice)")
                    .font(SettingsTypography.body).foregroundStyle(.secondary)
                    .fixedSize(horizontal: false, vertical: true)
                if let directory = builtinPluginsDirectory {
                    HStack(alignment: .firstTextBaseline, spacing: 8) {
                        Text("Plugins folder").font(SettingsTypography.body).foregroundStyle(.secondary)
                        PathText(path: PathText.displayPath(directory), font: SettingsTypography.bodyNSFont)
                    }
                }
                ScrollView(.vertical) { list }
                    .frame(maxWidth: .infinity, alignment: .topLeading)
                    .background(Color(nsColor: .textBackgroundColor))
                    .clipShape(RoundedRectangle(cornerRadius: 6))
                    .overlay(RoundedRectangle(cornerRadius: 6).strokeBorder(Color(nsColor: .separatorColor)))
                HStack {
                    NativePushButton(title: "Refresh", action: refresh)
                        .disabled(runtime.isSearching || model.isDiscovering)
                    NativePushButton(title: "Open Built-in Plugins Folder") {
                        if let directory = builtinPluginsDirectory { openBuiltinPlugins(directory) }
                    }
                    .disabled(builtinPluginsDirectory == nil)
                    if case .inventory(let inventory) = model.answer {
                        Text(Self.count(inventory)).font(SettingsTypography.body).foregroundStyle(.secondary)
                    }
                }
            } else {
                Text("No metab is selected, so no plugins are listed.")
                    .font(SettingsTypography.body).foregroundStyle(.secondary)
                    .fixedSize(horizontal: false, vertical: true)
                NativePushButton(title: "Open CLI Setup", action: openSetup)
            }
        }
        .textSelection(.enabled)
        .padding(20)
        .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .topLeading)
        .onAppear { model.show(runtime.setup) }
        .onChange(of: runtime.setup) { _, setup in model.show(setup) }
    }

    private var builtinPluginsDirectory: URL? {
        guard model.setup == runtime.setup, case .inventory(let inventory) = model.answer else { return nil }
        return inventory.builtinPluginsDirectory
    }

    @ViewBuilder private var list: some View {
        switch model.answer {
        case nil:
            HStack(spacing: 8) {
                ProgressView().controlSize(.small)
                Text("Discovering plugins…")
            }
            .padding(12)
        case .unavailable(let message):
            Text(message).foregroundStyle(.secondary).padding(12)
        case .inventory(let inventory):
            if inventory.plugins.isEmpty && inventory.errors.isEmpty {
                Text("No plugins were discovered.").foregroundStyle(.secondary).padding(12)
            } else {
                VStack(alignment: .leading, spacing: 0) {
                    ForEach(inventory.plugins) { plugin in
                        PluginRow(plugin: plugin)
                        Divider()
                    }
                    if !inventory.errors.isEmpty {
                        VStack(alignment: .leading, spacing: 4) {
                            Label {
                                Text("Discovery problems").bold()
                            } icon: {
                                Image(systemName: "exclamationmark.triangle.fill").foregroundStyle(.orange)
                            }
                            ForEach(Array(inventory.errors.enumerated()), id: \.offset) { _, error in
                                Text(error)
                                    .font(SettingsTypography.body)
                                    .fixedSize(horizontal: false, vertical: true)
                            }
                        }
                        .padding(.horizontal, 12)
                        .padding(.vertical, 8)
                    }
                }
                .frame(maxWidth: .infinity, alignment: .leading)
            }
        }
    }

    static func count(_ inventory: PluginInventory) -> String {
        let base = inventory.plugins.count == 1 ? "1 plugin" : "\(inventory.plugins.count) plugins"
        let plugins = inventory.disabledCount > 0 ? "\(base) (\(inventory.disabledCount) disabled)" : base
        switch inventory.errors.count {
        case 0: return plugins
        case 1: return "\(plugins), 1 discovery problem"
        default: return "\(plugins), \(inventory.errors.count) discovery problems"
        }
    }
}

/// One plugin: its name (and Disabled badge when inactive), ID, version, source,
/// requirements, and any structured availability summary and remedy reported by `metab`.
private struct PluginRow: View {
    let plugin: PluginInventory.Plugin

    var body: some View {
        VStack(alignment: .leading, spacing: 3) {
            HStack(alignment: .firstTextBaseline, spacing: 6) {
                Text(plugin.displayName)
                    .font(SettingsTypography.body).bold()
                    .foregroundStyle(plugin.isEnabled ? .primary : .secondary)
                if !plugin.isEnabled {
                    Text("Disabled")
                        .font(SettingsTypography.body)
                        .foregroundStyle(.secondary)
                        .padding(.horizontal, 6)
                        .padding(.vertical, 1)
                        .overlay(
                            Capsule().strokeBorder(Color(nsColor: .separatorColor))
                        )
                }
            }
            Text("\(plugin.name) · \(plugin.version) · \(plugin.source)")
                .font(SettingsTypography.body).foregroundStyle(.secondary)
            if let requires = plugin.requires, !requires.isEmpty {
                Text("Requires \(requires.joined(separator: ", "))")
                    .font(SettingsTypography.body).foregroundStyle(.secondary)
            }
            if !plugin.isEnabled, let summary = plugin.availabilitySummary, !summary.isEmpty {
                Text(summary)
                    .font(SettingsTypography.body).foregroundStyle(.secondary)
                    .fixedSize(horizontal: false, vertical: true)
            }
            if !plugin.isEnabled, let remedy = plugin.remedy {
                Text(remedy.text)
                    .font(SettingsTypography.body)
                    .fixedSize(horizontal: false, vertical: true)
                if let command = remedy.command {
                    HStack(alignment: .top) {
                        Text(command).font(SettingsTypography.monospaced)
                            .fixedSize(horizontal: false, vertical: true)
                        Spacer()
                        NativePushButton(title: "Copy Fix") { CheckSetupView.copy(command) }
                    }
                }
                if let url = remedy.httpsURL {
                    ExternalLink("Open Help", destination: url)
                }
            }
        }
        .textSelection(.enabled)
        .padding(.horizontal, 12)
        .padding(.vertical, 8)
        .frame(maxWidth: .infinity, alignment: .leading)
    }
}
