import AppKit
import ShellCore
import SwiftUI

/// What Settings > CLI Setup shows: the `metab` in use, the tools handed to it, and what
/// discovery looked at. The Folders and Plugins panes read `setup` too.
@Observable final class RuntimeModel {
    static let refreshAdvice =
        "Click Refresh after updating metab, Git, gh, or fdu. Use File > Restart Server for folders that are already open."
    var setup: RuntimeSetup?
    var tried: [CandidateOutcome] = []
    var isSearching = false
    /// A file chosen with Choose metab… is being checked.
    var isChoosing = false
    /// A search found nothing, and the app is locating the directory to watch.
    var isPreparingGuide = false
    var notice: String?
    /// Neutral info icon on normal selections; orange warning triangle only on errors or untrusted paths.
    var noticeIsWarning = false
    /// Number of open folders running a different `metab` executable or version than `setup`.
    var differingOpenFoldersCount = 0
    /// Discovery status, once a search found no usable metab.
    var guide: SetupGuide?
}

struct RuntimeActions {
    /// Refresh: runtime discovery again.
    var refresh: () -> Void
    var choose: () -> Void
    var restartOpenFolders: () -> Void = {}
}

/// The local directories surfaced in Settings > Folders (and Plugins) with direct open actions.
struct SettingsFolders {
    var cacheDirectory: URL
    var logsDirectory: URL
    var openBuiltinPlugins: (URL) -> Void
    var openCacheFolder: () -> Void
    var openLogsFolder: () -> Void
}

/// Settings > CLI Setup: finding, installing, updating, and choosing `metab`.
struct CLISetupView: View {
    let model: RuntimeModel
    let actions: RuntimeActions
    var updates: UpdatesModel = UpdatesModel()
    var openUpdates: () -> Void = {}
    let app: AppIdentity

    var body: some View {
        ScrollView(.vertical) {
            VStack(alignment: .leading, spacing: 14) {
                if let banner = updateBanner {
                    banner
                }
                if let setup = model.setup {
                    Text("Runtime").font(SettingsTypography.heading)
                    found(setup)
                    Text(RuntimeModel.refreshAdvice)
                        .font(SettingsTypography.body).foregroundStyle(.secondary)
                        .fixedSize(horizontal: false, vertical: true)
                } else if let guide = model.guide {
                    SetupGuideView(guide: guide, app: app)
                } else {
                    Text("Runtime").font(SettingsTypography.heading)
                    activity(RuntimeActivity(
                        isSearching: model.isSearching, isChoosing: model.isChoosing,
                        isPreparingGuide: model.isPreparingGuide))
                }
                if model.notice != nil || model.differingOpenFoldersCount > 0 {
                    VStack(alignment: .leading, spacing: 8) {
                        if let notice = model.notice {
                            Label {
                                Text(notice).font(SettingsTypography.body)
                            } icon: {
                                if model.noticeIsWarning {
                                    Image(systemName: "exclamationmark.triangle.fill").foregroundStyle(.orange)
                                } else {
                                    Image(systemName: "info.circle").foregroundStyle(.secondary)
                                }
                            }
                            .fixedSize(horizontal: false, vertical: true)
                        } else if model.differingOpenFoldersCount > 0 {
                            let count = model.differingOpenFoldersCount
                            let summary = count == 1
                                ? "1 open folder is still running a previous version of metab."
                                : "\(count) open folders are still running a previous version of metab."
                            Label {
                                Text(summary).font(SettingsTypography.body)
                            } icon: {
                                Image(systemName: "info.circle").foregroundStyle(.secondary)
                            }
                            .fixedSize(horizontal: false, vertical: true)
                        }
                        if model.differingOpenFoldersCount > 0 {
                            NativePushButton(
                                title: model.differingOpenFoldersCount == 1
                                    ? "Restart Open Folder"
                                    : "Restart Open Folders",
                                action: actions.restartOpenFolders)
                        }
                    }
                }
                actionRow
                if let setup = model.setup {
                    Divider()
                    upgradeInstructions(for: setup)
                }
                ExternalLink(
                    "Installation and troubleshooting guide",
                    destination: ProjectLinks.installationGuide)
                // The pane is the one scroll owner, summarizing long missing `$PATH` runs.
                if !model.tried.isEmpty {
                    let summary = PlacesLookedSummary.summarize(model.tried)
                    Divider()
                    VStack(alignment: .leading, spacing: 4) {
                        Text("Places looked").font(SettingsTypography.body).foregroundStyle(.secondary)
                        ForEach(Array(summary.shown.enumerated()), id: \.offset) { _, candidate in
                            VStack(alignment: .leading, spacing: 2) {
                                PathText(path: candidate.path, font: SettingsTypography.monospacedNSFont)
                                Text(Self.describe(candidate.result))
                                    .font(SettingsTypography.body).foregroundStyle(.secondary)
                                    .fixedSize(horizontal: false, vertical: true)
                            }
                        }
                        if let note = summary.omittedNote {
                            Text(note)
                                .font(SettingsTypography.body).foregroundStyle(.secondary)
                                .fixedSize(horizontal: false, vertical: true)
                        }
                    }
                    .accessibilityLabel("Places looked")
                }
            }
            .textSelection(.enabled)
            .padding(20)
            .frame(maxWidth: .infinity, alignment: .leading)
        }
    }

    /// Surfaces offline CLI-behind-app-minimum immediately and cached remote update alerts
    /// whenever either Metabrowser.app or `metab` is out of date.
    private var updateBanner: AnyView? {
        if let setup = model.setup,
            let parsed = MetabVersion(setup.runtime.version),
            !MetabRequirement.accepts(parsed)
        {
            return AnyView(bannerCard(
                icon: "exclamationmark.triangle.fill",
                color: .orange,
                text: "metab \(parsed.releaseText) is behind the \(MetabRequirement.minimum)+ recommended by this app. Run the update command below and click Refresh.",
                buttonTitle: nil,
                action: {}))
        }
        guard let report = updates.report, !report.recommendations.isEmpty else { return nil }
        let ordered = report.recommendations.sorted { $0.priority < $1.priority }
        guard let top = ordered.first else { return nil }
        if top.isAppUpdate {
            return AnyView(bannerCard(
                icon: "arrow.down.circle.fill",
                color: .orange,
                text: "\(top.title). \(top.summary)",
                buttonTitle: "Open Updates",
                action: openUpdates))
        }
        return AnyView(bannerCard(
            icon: top.severity == "required" ? "exclamationmark.triangle.fill" : "arrow.down.circle.fill",
            color: .orange,
            text: "\(top.title). \(top.summary)",
            buttonTitle: "Open Updates",
            action: openUpdates))
    }

    private func bannerCard(
        icon: String, color: Color, text: String, buttonTitle: String?, action: @escaping () -> Void
    ) -> some View {
        HStack(alignment: .firstTextBaseline, spacing: 10) {
            Image(systemName: icon).foregroundStyle(color)
            Text(text)
                .font(SettingsTypography.body)
                .fixedSize(horizontal: false, vertical: true)
            Spacer(minLength: 8)
            if let buttonTitle {
                NativePushButton(title: buttonTitle, action: action)
            }
        }
        .padding(10)
        .frame(maxWidth: .infinity, alignment: .leading)
        .background(Color(nsColor: .controlBackgroundColor))
        .clipShape(RoundedRectangle(cornerRadius: 6))
        .overlay(RoundedRectangle(cornerRadius: 6).strokeBorder(Color(nsColor: .separatorColor)))
    }

    @ViewBuilder private var actionRow: some View {
        HStack {
            // Disabled while a search runs, which a press would only wait for.
            if model.setup == nil {
                Button("Refresh", action: actions.refresh)
                    .buttonStyle(.borderedProminent)
                    .disabled(model.isSearching)
            } else {
                Button("Refresh", action: actions.refresh)
                    .disabled(model.isSearching)
            }
            Button("Choose metab…", action: actions.choose)
        }
    }

    private func upgradeInstructions(for setup: RuntimeSetup) -> some View {
        let env = DiscoveryEnvironment.live(saved: nil)
        let instructions = SetupGuide.agentInstructions(
            app: app,
            currentSetup: setup,
            tried: model.tried,
            home: env.home)
        return VStack(alignment: .leading, spacing: 10) {
            Text("Install or Update").font(SettingsTypography.heading)
            Text("Install or update metab in your terminal with uv:")
                .font(SettingsTypography.body).foregroundStyle(.secondary)
                .fixedSize(horizontal: false, vertical: true)
            CopyableCommand(text: SetupGuide.metabInstallCommand)
            HStack(alignment: .firstTextBaseline, spacing: 4) {
                Text("For more about uv and install options, visit:")
                    .font(SettingsTypography.body).foregroundStyle(.secondary)
                    .fixedSize(horizontal: false, vertical: true)
                ExternalLink(
                    "docs.astral.sh/uv",
                    destination: ProjectLinks.uvInstallation)
            }
            Divider()
            AgentInstructionsSection(instructions: instructions)
        }
        .frame(maxWidth: .infinity, alignment: .leading)
    }

    private func found(_ setup: RuntimeSetup) -> some View {
        Grid(alignment: .leadingFirstTextBaseline, horizontalSpacing: 12, verticalSpacing: 6) {
            GridRow {
                Text("Version").foregroundStyle(.secondary)
                HStack(spacing: 6) {
                    Text("metab \(setup.runtime.version)").bold()
                    Text("· app recommends \(MetabRequirement.minimum)+")
                        .foregroundStyle(.secondary)
                }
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
            GridRow {
                Text("fdu").foregroundStyle(.secondary)
                if let path = setup.tools.fdu { PathText(path: path) }
                else {
                    Text("No usable fdu found for Code Analysis. See Help > Check Setup…")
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
        case .idle: Text("No metab CLI selected. Click Refresh to search automatically, or Choose metab… to pick a file.")
        }
    }

    private func working(_ text: String) -> some View {
        HStack(spacing: 8) {
            ProgressView().controlSize(.small)
            Text(text)
        }
    }

    /// CLI Setup and the no-runtime diagnostic report describe the same discovery outcomes.
    static func placesLooked(_ tried: [CandidateOutcome]) -> String {
        tried.map { "\(DoctorRun.display($0.path)): \(DoctorRun.display(describe($0.result)))" }.joined(separator: "\n")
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
