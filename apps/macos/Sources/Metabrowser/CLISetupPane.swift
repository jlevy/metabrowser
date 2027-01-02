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

/// Settings > CLI Setup: unified 3-part setup hub covering (1) `metab` CLI, (2) optional
/// GitHub CLI (`gh`), and (3) optional Agent & Skill setup, backed by shared Doctor state.
struct CLISetupView: View {
    let model: RuntimeModel
    let actions: RuntimeActions
    var checkSetup: CheckSetupModel = CheckSetupModel()
    var updates: UpdatesModel = UpdatesModel()
    var openUpdates: () -> Void = {}
    var openCheckSetup: () -> Void = {}
    let app: AppIdentity

    private static let defaultGhMinimum = "2.81.0"

    var body: some View {
        ScrollView(.vertical) {
            VStack(alignment: .leading, spacing: 14) {
                if let banner = updateBanner {
                    banner
                }

                metabSection
                actionRow
                Divider()
                gitHubSection
                Divider()
                agentSkillSection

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

    // MARK: - Section 1: metab CLI (Required)

    private var metabSection: some View {
        VStack(alignment: .leading, spacing: 10) {
            sectionHeader(
                title: "1. metab CLI",
                requirement: "Required",
                badge: metabBadge)

            if let setup = model.setup {
                found(setup)
                noticeAndRestartBlock
                Text(RuntimeModel.refreshAdvice)
                    .font(SettingsTypography.body).foregroundStyle(.secondary)
                    .fixedSize(horizontal: false, vertical: true)
                VStack(alignment: .leading, spacing: 6) {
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
                }
            } else if let guide = model.guide {
                SetupGuideView(guide: guide)
                noticeAndRestartBlock
            } else {
                activity(RuntimeActivity(
                    isSearching: model.isSearching, isChoosing: model.isChoosing,
                    isPreparingGuide: model.isPreparingGuide))
                noticeAndRestartBlock
            }
        }
        .frame(maxWidth: .infinity, alignment: .leading)
    }

    @ViewBuilder private var noticeAndRestartBlock: some View {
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
    }

    private var metabBadge: StatusBadge {
        if let setup = model.setup {
            if let parsed = MetabVersion(setup.runtime.version), !MetabRequirement.accepts(parsed) {
                return StatusBadge("Update Required", symbol: "exclamationmark.triangle.fill", color: .orange)
            }
            if let report = updates.report {
                if report.cli.behindAppMinimum {
                    return StatusBadge("Update Required", symbol: "exclamationmark.triangle.fill", color: .orange)
                }
                if report.cli.updateAvailable {
                    return StatusBadge("Update Recommended", symbol: "arrow.down.circle.fill", color: .orange)
                }
            }
            return StatusBadge("Ready", symbol: "checkmark.circle.fill", color: .green)
        }
        if model.isSearching || model.isChoosing || model.isPreparingGuide {
            return StatusBadge("Checking…", symbol: "info.circle", color: .secondary)
        }
        if let guide = model.guide {
            switch guide.situation {
            case .outdated:
                return StatusBadge("Update Required", symbol: "exclamationmark.triangle.fill", color: .orange)
            case .untrusted:
                return StatusBadge("Needs Confirmation", symbol: "exclamationmark.triangle.fill", color: .orange)
            case .unavailable:
                return StatusBadge("Unavailable", symbol: "exclamationmark.triangle.fill", color: .orange)
            case .missing, .welcome:
                return StatusBadge("Not Installed", symbol: "exclamationmark.triangle.fill", color: .orange)
            }
        }
        return StatusBadge("Not Installed", symbol: "exclamationmark.triangle.fill", color: .orange)
    }

    // MARK: - Section 2: GitHub CLI (gh) (Optional)

    private var gitHubSection: some View {
        let doctorGitHub = checkSetup.doctorReport?.github
        let fallbackPath = model.setup?.tools.gh ?? model.guide?.ghPath
        let minimum = doctorGitHub?.ghMinimum ?? Self.defaultGhMinimum

        return VStack(alignment: .leading, spacing: 10) {
            sectionHeader(
                title: "2. GitHub CLI (gh)",
                requirement: "Optional",
                badge: gitHubBadge(doctor: doctorGitHub, fallbackPath: fallbackPath))

            Text(
                "Local folders and Git history work fine without gh. Install and sign in to gh (\(minimum)+) for GitHub pull requests, issues, private repositories, and cloud mirrors."
            )
            .font(SettingsTypography.body).foregroundStyle(.secondary)
            .fixedSize(horizontal: false, vertical: true)

            if let github = doctorGitHub {
                gitHubDoctorBody(github, fallbackPath: fallbackPath, minimum: minimum)
            } else {
                gitHubFallbackBody(path: fallbackPath)
            }
        }
        .frame(maxWidth: .infinity, alignment: .leading)
    }

    private func gitHubBadge(doctor: DoctorReport.GitHubSummary?, fallbackPath: String?) -> StatusBadge {
        if let github = doctor {
            switch github.state {
            case .ok:
                return StatusBadge("Ready", symbol: "checkmark.circle.fill", color: .green)
            case .ghMissing:
                return StatusBadge("Not Installed", symbol: "info.circle", color: .secondary)
            case .ghTooOld:
                return StatusBadge("Update Needed", symbol: "exclamationmark.triangle.fill", color: .orange)
            case .notLoggedIn:
                return StatusBadge("Not Signed In", symbol: "exclamationmark.triangle.fill", color: .orange)
            case .missingScope:
                return StatusBadge("Missing Scope", symbol: "exclamationmark.triangle.fill", color: .orange)
            case .networkError:
                let isOffline = github.message.isEmpty
                    || github.message.localizedCaseInsensitiveContains("offline")
                return StatusBadge(
                    isOffline ? "Offline" : "Network Error",
                    symbol: "info.circle",
                    color: .secondary)
            case .other:
                return StatusBadge("Needs Attention", symbol: "exclamationmark.triangle.fill", color: .orange)
            }
        }
        if fallbackPath != nil {
            if checkSetup.isRunning {
                return StatusBadge("Checking…", symbol: "info.circle", color: .secondary)
            }
            return StatusBadge("Installed", symbol: "info.circle", color: .secondary)
        }
        if checkSetup.isRunning && model.setup != nil {
            return StatusBadge("Checking…", symbol: "info.circle", color: .secondary)
        }
        return StatusBadge("Not Installed", symbol: "info.circle", color: .secondary)
    }

    @ViewBuilder
    private func gitHubDoctorBody(
        _ github: DoctorReport.GitHubSummary, fallbackPath: String?, minimum: String
    ) -> some View {
        let resolvedPath = github.ghPath ?? fallbackPath
        switch github.state {
        case .ok:
            Grid(alignment: .leadingFirstTextBaseline, horizontalSpacing: 12, verticalSpacing: 6) {
                if let account = github.account {
                    GridRow {
                        Text("Account").foregroundStyle(.secondary)
                        Text("@\(account)").bold()
                    }
                }
                if let version = github.ghVersion {
                    GridRow {
                        Text("Version").foregroundStyle(.secondary)
                        Text("gh \(version)")
                    }
                }
                if let path = resolvedPath {
                    GridRow {
                        Text("Path").foregroundStyle(.secondary)
                        PathText(path: path)
                    }
                }
            }

        case .ghMissing:
            gitHubInstallInstructions(
                installCommand: github.remedy?.command ?? SetupGuide.ghInstallCommand,
                installURL: github.remedy?.url ?? ProjectLinks.ghInstallation)

        case .ghTooOld:
            VStack(alignment: .leading, spacing: 8) {
                if let version = github.ghVersion {
                    Text("Found gh \(version); Metabrowser needs gh \(minimum)+ for GitHub features.")
                        .font(SettingsTypography.body)
                        .fixedSize(horizontal: false, vertical: true)
                } else {
                    Text(github.message)
                        .font(SettingsTypography.body)
                        .fixedSize(horizontal: false, vertical: true)
                }
                if let path = resolvedPath {
                    HStack(alignment: .firstTextBaseline, spacing: 6) {
                        Text("Path:").font(SettingsTypography.body).foregroundStyle(.secondary)
                        PathText(path: path)
                    }
                }
                if let remedy = github.remedy {
                    if let command = remedy.command {
                        CopyableCommand(text: command)
                    } else if !remedy.text.isEmpty {
                        Text(remedy.text)
                            .font(SettingsTypography.body).foregroundStyle(.secondary)
                            .fixedSize(horizontal: false, vertical: true)
                    }
                } else {
                    CopyableCommand(text: SetupGuide.ghUpgradeCommand)
                }
                ExternalLink("cli.github.com", destination: github.remedy?.url ?? ProjectLinks.ghInstallation)
            }

        case .notLoggedIn, .missingScope:
            VStack(alignment: .leading, spacing: 8) {
                if let account = github.account {
                    HStack(alignment: .firstTextBaseline, spacing: 6) {
                        Text("Account:").font(SettingsTypography.body).foregroundStyle(.secondary)
                        Text("@\(account)").font(SettingsTypography.body)
                    }
                }
                if let path = resolvedPath {
                    HStack(alignment: .firstTextBaseline, spacing: 6) {
                        Text("Path:").font(SettingsTypography.body).foregroundStyle(.secondary)
                        PathText(path: path)
                    }
                }
                Text(github.message)
                    .font(SettingsTypography.body)
                    .fixedSize(horizontal: false, vertical: true)
                if let command = github.remedy?.command {
                    CopyableCommand(text: command)
                } else if let remedyText = github.remedy?.text {
                    Text(remedyText)
                        .font(SettingsTypography.body).foregroundStyle(.secondary)
                        .fixedSize(horizontal: false, vertical: true)
                } else {
                    CopyableCommand(
                        text: github.state == .missingScope
                            ? SetupGuide.ghRefreshScopeCommand
                            : SetupGuide.ghLoginCommand)
                }
            }

        case .networkError:
            let message = github.message.trimmingCharacters(in: .whitespacesAndNewlines)
            VStack(alignment: .leading, spacing: 6) {
                Text(message.isEmpty ? "Offline — skipped GitHub sign-in check." : message)
                    .font(SettingsTypography.body).foregroundStyle(.secondary)
                    .fixedSize(horizontal: false, vertical: true)
                if github.account != nil || github.ghVersion != nil || resolvedPath != nil {
                    Grid(alignment: .leadingFirstTextBaseline, horizontalSpacing: 12, verticalSpacing: 6) {
                        if let account = github.account {
                            GridRow {
                                Text("Account").foregroundStyle(.secondary)
                                Text("@\(account)")
                            }
                        }
                        if let version = github.ghVersion {
                            GridRow {
                                Text("Version").foregroundStyle(.secondary)
                                Text("gh \(version)")
                            }
                        }
                        if let path = resolvedPath {
                            GridRow {
                                Text("Path").foregroundStyle(.secondary)
                                PathText(path: path)
                            }
                        }
                    }
                }
            }

        case .other:
            VStack(alignment: .leading, spacing: 8) {
                if let path = resolvedPath {
                    HStack(alignment: .firstTextBaseline, spacing: 6) {
                        Text("Path:").font(SettingsTypography.body).foregroundStyle(.secondary)
                        PathText(path: path)
                    }
                }
                Text(github.message)
                    .font(SettingsTypography.body)
                    .fixedSize(horizontal: false, vertical: true)
                if let command = github.remedy?.command {
                    CopyableCommand(text: command)
                } else if let remedyText = github.remedy?.text {
                    Text(remedyText)
                        .font(SettingsTypography.body).foregroundStyle(.secondary)
                        .fixedSize(horizontal: false, vertical: true)
                }
            }
        }
    }

    @ViewBuilder
    private func gitHubFallbackBody(path: String?) -> some View {
        if let path {
            VStack(alignment: .leading, spacing: 6) {
                Grid(alignment: .leadingFirstTextBaseline, horizontalSpacing: 12, verticalSpacing: 6) {
                    GridRow {
                        Text("Path").foregroundStyle(.secondary)
                        PathText(path: path)
                    }
                }
                if checkSetup.isRunning {
                    HStack(spacing: 8) {
                        ProgressView().controlSize(.small)
                        Text("Checking gh version and GitHub sign-in…")
                            .font(SettingsTypography.body).foregroundStyle(.secondary)
                    }
                } else if model.setup == nil {
                    Text("Install metab first, then open Check Setup to verify gh version and GitHub sign-in.")
                        .font(SettingsTypography.body).foregroundStyle(.secondary)
                        .fixedSize(horizontal: false, vertical: true)
                } else {
                    Text("Click Open Check Setup… to verify gh version and GitHub sign-in.")
                        .font(SettingsTypography.body).foregroundStyle(.secondary)
                        .fixedSize(horizontal: false, vertical: true)
                }
            }
        } else {
            gitHubInstallInstructions(
                installCommand: SetupGuide.ghInstallCommand,
                installURL: ProjectLinks.ghInstallation)
        }
    }

    private func gitHubInstallInstructions(installCommand: String, installURL: URL) -> some View {
        VStack(alignment: .leading, spacing: 8) {
            Text("Install GitHub CLI with Homebrew (or download from cli.github.com):")
                .font(SettingsTypography.body).foregroundStyle(.secondary)
                .fixedSize(horizontal: false, vertical: true)
            CopyableCommand(text: installCommand)
            ExternalLink("cli.github.com", destination: installURL)
            Text("Then sign in to github.com:")
                .font(SettingsTypography.body).foregroundStyle(.secondary)
                .fixedSize(horizontal: false, vertical: true)
            CopyableCommand(text: SetupGuide.ghLoginCommand)
        }
    }

    // MARK: - Section 3: Agent & Skill Setup (Optional)

    private var agentSkillSection: some View {
        let skillRow = checkSetup.doctorReport?.skillRow
        let instructions = currentAgentInstructions

        return VStack(alignment: .leading, spacing: 10) {
            sectionHeader(
                title: "3. Agent & Skill Setup",
                requirement: "Optional",
                badge: skillBadge(row: skillRow))

            Text(
                "Optional — for coding agents. Install the bundled Agent Skill so coding agents can inspect workspaces, diffs, and pull requests with Metabrowser."
            )
            .font(SettingsTypography.body).foregroundStyle(.secondary)
            .fixedSize(horizontal: false, vertical: true)

            if model.setup == nil {
                Text("Install metab first, then run `metab skill install --global` to install the Agent Skill.")
                    .font(SettingsTypography.body).foregroundStyle(.secondary)
                    .fixedSize(horizontal: false, vertical: true)
            } else {
                if let skillRow,
                    skillRow.state != .info || skillRow.remedy?.command != SetupGuide.skillInstallCommand
                {
                    Text(skillRow.summary)
                        .font(SettingsTypography.body)
                        .fixedSize(horizontal: false, vertical: true)
                }
                let command: String = {
                    if let skillRow, skillRow.state != .ok, let cmd = skillRow.remedy?.command {
                        return cmd
                    }
                    return SetupGuide.skillInstallCommand
                }()
                CopyableCommand(text: command)
                if command.hasPrefix("metab skill install") {
                    Text("Use --project for a repository-local install, or add --claude to link Claude Code.")
                        .font(SettingsTypography.body).foregroundStyle(.secondary)
                        .fixedSize(horizontal: false, vertical: true)
                }
            }

            Divider()
            AgentInstructionsSection(instructions: instructions)
        }
        .frame(maxWidth: .infinity, alignment: .leading)
    }

    private func skillBadge(row: DoctorReport.Row?) -> StatusBadge {
        guard model.setup != nil else {
            return StatusBadge("Install metab first", symbol: "info.circle", color: .secondary)
        }
        if checkSetup.isRunning && checkSetup.answer == nil {
            return StatusBadge("Checking…", symbol: "info.circle", color: .secondary)
        }
        switch checkSetup.answer {
        case .none:
            return StatusBadge("Not Checked", symbol: "info.circle", color: .secondary)
        case .unreadable:
            return StatusBadge("Unavailable", symbol: "info.circle", color: .secondary)
        case .report:
            break
        }
        guard let row else {
            return StatusBadge("Not Installed", symbol: "info.circle", color: .secondary)
        }
        switch row.state {
        case .ok:
            return StatusBadge("Up to date", symbol: "checkmark.circle.fill", color: .green)
        case .info:
            return StatusBadge("Not Installed", symbol: "info.circle", color: .secondary)
        case .warning:
            let isModified = row.summary.localizedCaseInsensitiveContains("modif")
                || row.remedy?.command == "metab skill status"
            return StatusBadge(
                isModified ? "Local modifications" : "Update available",
                symbol: "exclamationmark.triangle.fill",
                color: .orange)
        case .problem, .other:
            return StatusBadge("Needs Attention", symbol: "exclamationmark.triangle.fill", color: .orange)
        }
    }

    private var currentAgentInstructions: String {
        if let setup = model.setup {
            let env = DiscoveryEnvironment.live(saved: nil)
            return SetupGuide.agentInstructions(
                app: app,
                currentSetup: setup,
                tried: model.tried,
                home: env.home)
        }
        if let guide = model.guide {
            return guide.agentInstructions(app: app)
        }
        let env = DiscoveryEnvironment.live(saved: nil)
        return SetupGuide.agentInstructions(
            app: app,
            currentSetup: nil,
            tried: model.tried,
            home: env.home)
    }

    // MARK: - Shared Helpers

    private struct StatusBadge {
        let label: String
        let symbol: String
        let color: Color

        init(_ label: String, symbol: String, color: Color) {
            self.label = label
            self.symbol = symbol
            self.color = color
        }
    }

    private func sectionHeader(title: String, requirement: String, badge: StatusBadge) -> some View {
        HStack(alignment: .firstTextBaseline, spacing: 8) {
            Text(title).font(SettingsTypography.heading)
            Text("· \(requirement)")
                .font(SettingsTypography.body).foregroundStyle(.secondary)
            Spacer(minLength: 8)
            Label {
                Text(badge.label).font(SettingsTypography.body).foregroundStyle(.secondary)
            } icon: {
                Image(systemName: badge.symbol).foregroundStyle(badge.color)
            }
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
        HStack(spacing: 8) {
            // Disabled while a search runs, which a press would only wait for.
            NativePushButton(title: "Refresh", isProminent: model.setup == nil, action: actions.refresh)
                .disabled(model.isSearching)
            NativePushButton(title: "Choose metab…", action: actions.choose)
            NativePushButton(title: "Open Check Setup…", action: openCheckSetup)
            Spacer(minLength: 8)
            ExternalLink(
                "Installation guide",
                destination: ProjectLinks.installationGuide)
        }
    }

    private func found(_ setup: RuntimeSetup) -> some View {
        Grid(alignment: .leadingFirstTextBaseline, horizontalSpacing: 12, verticalSpacing: 6) {
            GridRow {
                Text("Version").foregroundStyle(.secondary)
                VStack(alignment: .leading, spacing: 2) {
                    Text("metab \(setup.runtime.version)")
                        .bold()
                        .fixedSize(horizontal: false, vertical: true)
                    Text("app recommends \(MetabRequirement.minimum)+")
                        .font(SettingsTypography.body).foregroundStyle(.secondary)
                        .fixedSize(horizontal: false, vertical: true)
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
