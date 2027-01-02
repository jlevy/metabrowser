import AppKit
import ShellCore
import SwiftUI

/// Settings > Folders: local directories for built-in plugins, cached repositories, and logs.
struct FoldersSettingsView: View {
    let runtime: RuntimeModel
    let plugins: PluginListModel
    let folders: SettingsFolders
    var openSetup: () -> Void = {}

    var body: some View {
        ScrollView(.vertical) {
            VStack(alignment: .leading, spacing: 14) {
                Text("Folders").font(SettingsTypography.heading)
                Grid(alignment: .leadingFirstTextBaseline, horizontalSpacing: 12, verticalSpacing: 6) {
                    GridRow {
                        Text("Plugins").font(SettingsTypography.body).foregroundStyle(.secondary)
                        switch builtinPluginsStatus {
                        case .directory(let directory):
                            PathText(path: PathText.displayPath(directory), font: SettingsTypography.bodyNSFont)
                        case .noRuntime:
                            Text("No metab is selected yet")
                                .font(SettingsTypography.body).foregroundStyle(.secondary)
                                .fixedSize(horizontal: false, vertical: true)
                        case .locating:
                            Text("Locating built-in plugins…")
                                .font(SettingsTypography.body).foregroundStyle(.secondary)
                                .fixedSize(horizontal: false, vertical: true)
                        case .unavailable:
                            Text("Built-in plugins folder unavailable")
                                .font(SettingsTypography.body).foregroundStyle(.secondary)
                                .fixedSize(horizontal: false, vertical: true)
                        }
                        if builtinPluginsStatus == .noRuntime {
                            NativePushButton(title: "Open CLI Setup", action: openSetup)
                        } else {
                            NativePushButton(
                                title: "Open",
                                accessibilityLabel: "Open Built-in Plugins Folder",
                                action: openBuiltinPlugins)
                                .disabled(builtinPluginsDirectory == nil)
                        }
                    }
                    GridRow {
                        Text("Cache").font(SettingsTypography.body).foregroundStyle(.secondary)
                        PathText(path: PathText.displayPath(folders.cacheDirectory), font: SettingsTypography.bodyNSFont)
                        NativePushButton(
                            title: "Open",
                            accessibilityLabel: "Open Cache Folder",
                            action: folders.openCacheFolder)
                    }
                    GridRow {
                        Text("Logs").font(SettingsTypography.body).foregroundStyle(.secondary)
                        PathText(path: PathText.displayPath(folders.logsDirectory), font: SettingsTypography.bodyNSFont)
                        NativePushButton(
                            title: "Open",
                            accessibilityLabel: "Open Logs Folder",
                            action: folders.openLogsFolder)
                    }
                }
                Text(
                    "Use the Metabrowser CLI (metab) to inspect or clean cached repositories, "
                        + "or ask an agent to manage the cache for you."
                )
                .font(SettingsTypography.body).foregroundStyle(.secondary)
                .fixedSize(horizontal: false, vertical: true)
            }
            .textSelection(.enabled)
            .padding(20)
            .frame(maxWidth: .infinity, alignment: .leading)
        }
        .onAppear { plugins.show(runtime.setup) }
        .onChange(of: runtime.setup) { _, setup in plugins.show(setup) }
    }

    enum BuiltinPluginsStatus: Equatable {
        case directory(URL)
        case noRuntime
        case locating
        case unavailable
    }

    var builtinPluginsStatus: BuiltinPluginsStatus {
        guard let setup = runtime.setup else { return .noRuntime }
        if plugins.isDiscovering || plugins.setup != setup || plugins.answer == nil {
            return .locating
        }
        if case .inventory(let inventory) = plugins.answer, let directory = inventory.builtinPluginsDirectory {
            return .directory(directory)
        }
        return .unavailable
    }

    var builtinPluginsDirectory: URL? {
        guard case .directory(let directory) = builtinPluginsStatus else { return nil }
        return directory
    }

    func openBuiltinPlugins() {
        if let directory = builtinPluginsDirectory { folders.openBuiltinPlugins(directory) }
    }
}
