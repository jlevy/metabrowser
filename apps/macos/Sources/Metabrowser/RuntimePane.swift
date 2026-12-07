import AppKit
import ShellCore
import SwiftUI

/// What Settings > Setup shows: the `metab` in use, the tools handed to it, and what
/// discovery looked at. The Plugins pane reads `setup` too.
@Observable final class RuntimeModel {
    var setup: RuntimeSetup?
    var tried: [CandidateOutcome] = []
    var isSearching = false
    /// A file chosen with Choose metab… is being checked.
    var isChoosing = false
    /// A search found nothing, and the app is locating the directory to watch.
    var isPreparingGuide = false
    var notice: String?
    /// Discovery status, once a search found no usable metab.
    var guide: SetupGuide?
}

struct RuntimeActions {
    /// Refresh: runtime discovery again.
    var refresh: () -> Void
    var choose: () -> Void
}

/// The local directories surfaced in Settings > Setup (and Plugins) with direct open actions.
struct SettingsFolders {
    var cacheDirectory: URL
    var logsDirectory: URL
    var openBuiltinPlugins: (URL) -> Void
    var openCacheFolder: () -> Void
    var openLogsFolder: () -> Void
}

/// Settings > Setup.
struct RuntimeView: View {
    let model: RuntimeModel
    let plugins: PluginListModel
    let actions: RuntimeActions
    let folders: SettingsFolders

    var body: some View {
        ScrollView(.vertical) {
            VStack(alignment: .leading, spacing: 14) {
                if let setup = model.setup {
                    Text("Runtime").font(SettingsTypography.heading)
                    found(setup)
                } else if let guide = model.guide {
                    SetupGuideView(guide: guide)
                } else {
                    Text("Runtime").font(SettingsTypography.heading)
                    activity(RuntimeActivity(
                        isSearching: model.isSearching, isChoosing: model.isChoosing,
                        isPreparingGuide: model.isPreparingGuide))
                }
                if let notice = model.notice {
                    Text(notice).font(SettingsTypography.body).foregroundStyle(.orange).textSelection(.enabled)
                        .fixedSize(horizontal: false, vertical: true)
                }
                HStack {
                    // Disabled while a search runs, which a press would only wait for.
                    Button("Refresh", action: actions.refresh).disabled(model.isSearching)
                    Button("Choose metab…", action: actions.choose)
                }
                Divider()
                foldersSection
                Divider()
                VStack(alignment: .leading, spacing: 8) {
                    Text("Preferences").font(SettingsTypography.heading)
                    WindowPreferencesView()
                }
                // The pane is the one scroll owner, including long discovery results.
                if !model.tried.isEmpty {
                    Divider()
                    VStack(alignment: .leading, spacing: 4) {
                        Text("Places looked").font(SettingsTypography.small).foregroundStyle(.secondary)
                        ForEach(Array(model.tried.enumerated()), id: \.offset) { _, candidate in
                            VStack(alignment: .leading, spacing: 2) {
                                PathText(path: candidate.path, font: SettingsTypography.smallMonospacedNSFont)
                                Text(Self.describe(candidate.result))
                                    .font(SettingsTypography.small).foregroundStyle(.secondary).textSelection(.enabled)
                                    .fixedSize(horizontal: false, vertical: true)
                            }
                        }
                        .accessibilityLabel("Places looked")
                    }
                }
            }
            .padding(20)
            .frame(maxWidth: .infinity, alignment: .leading)
        }
        .onAppear { plugins.show(model.setup) }
        .onChange(of: model.setup) { _, setup in plugins.show(setup) }
    }

    var builtinPluginsDirectory: URL? {
        guard plugins.setup == model.setup, case .inventory(let inventory) = plugins.answer else { return nil }
        return inventory.builtinPluginsDirectory
    }

    func openBuiltinPlugins() {
        if let directory = builtinPluginsDirectory { folders.openBuiltinPlugins(directory) }
    }

    private var foldersSection: some View {
        VStack(alignment: .leading, spacing: 8) {
            Text("Folders").font(SettingsTypography.heading)
            Grid(alignment: .leadingFirstTextBaseline, horizontalSpacing: 12, verticalSpacing: 6) {
                GridRow {
                    Text("Plugins").font(SettingsTypography.body).foregroundStyle(.secondary)
                    if let directory = builtinPluginsDirectory {
                        PathText(path: Self.displayPath(directory), font: SettingsTypography.bodyNSFont)
                    } else if model.setup == nil {
                        Text("Select metab to locate built-in plugins")
                            .font(SettingsTypography.small).foregroundStyle(.secondary)
                            .fixedSize(horizontal: false, vertical: true)
                    } else if plugins.isDiscovering {
                        Text("Locating built-in plugins…")
                            .font(SettingsTypography.small).foregroundStyle(.secondary)
                    } else {
                        Text("Built-in plugins folder unavailable")
                            .font(SettingsTypography.small).foregroundStyle(.secondary)
                    }
                    Button("Open", action: openBuiltinPlugins)
                        .disabled(builtinPluginsDirectory == nil)
                        .accessibilityLabel("Open Built-in Plugins Folder")
                }
                GridRow {
                    Text("Cache").font(SettingsTypography.body).foregroundStyle(.secondary)
                    PathText(path: Self.displayPath(folders.cacheDirectory), font: SettingsTypography.bodyNSFont)
                    Button("Open", action: folders.openCacheFolder)
                        .accessibilityLabel("Open Cache Folder")
                }
                GridRow {
                    Text("Logs").font(SettingsTypography.body).foregroundStyle(.secondary)
                    PathText(path: Self.displayPath(folders.logsDirectory), font: SettingsTypography.bodyNSFont)
                    Button("Open", action: folders.openLogsFolder)
                        .accessibilityLabel("Open Logs Folder")
                }
            }
            Text(
                "Use the Metabrowser CLI (metab) to inspect or clean cached repositories, "
                    + "or ask an agent to manage the cache for you."
            )
            .font(SettingsTypography.small).foregroundStyle(.secondary)
            .fixedSize(horizontal: false, vertical: true)
            Link("Installation and troubleshooting on GitHub", destination: ProjectLinks.installationGuide)
                .font(SettingsTypography.small)
        }
    }

    private func found(_ setup: RuntimeSetup) -> some View {
        Grid(alignment: .leadingFirstTextBaseline, horizontalSpacing: 12, verticalSpacing: 6) {
            GridRow {
                Text("Runtime").foregroundStyle(.secondary)
                Text("metab \(setup.runtime.version)").bold()
            }
            GridRow {
                Text("Path").foregroundStyle(.secondary)
                PathText(path: setup.runtime.executable)
            }
            GridRow {
                Text("Found").foregroundStyle(.secondary)
                Text(setup.runtime.source.label)
            }
            GridRow {
                Text("git").foregroundStyle(.secondary)
                if let path = setup.tools.git { PathText(path: path) }
                else { Text("not found") }
            }
            GridRow {
                Text("gh").foregroundStyle(.secondary)
                if let path = setup.tools.gh { PathText(path: path) }
                else {
                    Text("not found (private GitHub URLs and fresh pull request data need it)")
                        .fixedSize(horizontal: false, vertical: true)
                }
            }
        }
    }

    /// What is running before runtime discovery has produced a result.
    @ViewBuilder private func activity(_ activity: RuntimeActivity) -> some View {
        switch activity {
        case .searching: working("Looking for the metab command-line tool…")
        case .checkingChoice: working("Checking the chosen metab…")
        case .preparingGuide: working("Checking where metab is installed…")
        case .idle: Text("No metab is selected. Refresh looks for one, and Choose metab… picks one.")
        }
    }

    private func working(_ text: String) -> some View {
        HStack(spacing: 8) {
            ProgressView().controlSize(.small)
            Text(text)
        }
    }

    private static func displayPath(_ url: URL) -> String {
        let path = url.path(percentEncoded: false)
        return path.count > 1 && path.hasSuffix("/") ? String(path.dropLast()) : path
    }

    /// Setup and the no-runtime diagnostic report describe the same discovery outcomes.
    static func placesLooked(_ tried: [CandidateOutcome]) -> String {
        tried.map { "\(DoctorRun.display($0.path)) — \(DoctorRun.display(describe($0.result)))" }.joined(separator: "\n")
    }

    static func describe(_ result: CandidateResult) -> String {
        switch result {
        case .valid(let version): "metab \(version)"
        case .missing: "not found"
        case .tooOld(let version):
            "metab \(version), \(MetabRequirement.flagShortfall(version) ?? "older than \(MetabRequirement.minimum)")"
        case .rejected(let reason): reason
        case .untrusted(let reason): "not run: \(reason)"
        }
    }
}
