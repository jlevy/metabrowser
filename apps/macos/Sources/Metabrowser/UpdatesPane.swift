import AppKit
import ShellCore
import SwiftUI

/// Observable state for Settings > Updates and cached update banners in Settings > CLI Setup.
/// Shares `CheckSetupModel`'s runtime eligibility and invalidation contract: eligibility is
/// checked synchronously on withholding, immediately before spawning `metab updates`, and
/// again before publishing a result.
@Observable final class UpdatesModel {
    var setup: RuntimeSetup?
    var isChecking = false
    var report: UpdateReport?
    var errorMessage: String?
    var lastCheckedAt: Date?

    private var task: Task<Void, Never>?
    private var generation = 0

    /// Runtime withholding invalidates any pending or cached CLI-backed update report
    /// synchronously whenever the eligible runtime changes or disappears.
    func withholdUnless(_ eligible: RuntimeSetup?) {
        guard setup != eligible else { return }
        invalidate(setup: eligible)
    }

    /// Cancels any in-flight check and clears stale update status (for example, when the
    /// active `metab` runtime is upgraded, switched, or lost).
    func invalidate(setup: RuntimeSetup? = nil) {
        generation += 1
        task?.cancel()
        task = nil
        isChecking = false
        report = nil
        errorMessage = nil
        self.setup = setup
    }

    /// Cancels any active update check and returns its running task so app termination can
    /// await subprocess teardown before exiting.
    func cancelAndDrainTask() -> Task<Void, Never>? {
        generation += 1
        let active = task
        active?.cancel()
        task = nil
        isChecking = false
        return active
    }

    func check(
        app: AppIdentity,
        eligible: @escaping () -> RuntimeSetup?,
        discovered: @escaping () -> DiscoveredCLI = { .missing },
        refresh: Bool,
        inherited: [String: String] = ProcessInfo.processInfo.environment,
        execute: @escaping (LaunchSpec, Duration) async -> CommandResult = CommandRunner.live,
        fetchManifest: @escaping ([String: String]) async -> ReleasesManifest? = { env in
            await ReleasesManifest.fetch(inherited: env)
        },
        onComplete: ((UpdateReport?) -> Void)? = nil
    ) {
        let initialSetup = eligible()
        if self.setup != initialSetup {
            invalidate(setup: initialSetup)
        }
        if isChecking && !refresh { return }
        generation += 1
        let current = generation
        task?.cancel()
        self.setup = initialSetup
        isChecking = true
        errorMessage = nil

        task = Task { [weak self] in
            guard let self, !Task.isCancelled, self.generation == current else { return }
            let before = eligible()
            guard before == initialSetup else {
                self.invalidate(setup: before)
                return
            }
            guard !Task.isCancelled, self.generation == current else { return }

            let offline = ["1", "true", "yes", "on"].contains(
                inherited[ChildEnvironment.offlineVariable]?
                    .trimmingCharacters(in: .whitespacesAndNewlines).lowercased() ?? "")

            let resolvedReport: UpdateReport?
            var resolvedError: String?

            if let activeSetup = before {
                let spec = UpdateCheck.spec(
                    setup: activeSetup,
                    appVersion: app.version,
                    appMinimumCLI: MetabRequirement.minimum,
                    refresh: refresh,
                    inherited: inherited)
                let result = await execute(spec, UpdateCheck.timeout)
                guard !Task.isCancelled, self.generation == current else { return }
                let after = eligible()
                guard after == activeSetup else {
                    self.invalidate(setup: after)
                    return
                }
                guard !Task.isCancelled, self.generation == current else { return }
                switch UpdateCheck.answer(result) {
                case .report(let decoded):
                    resolvedReport = decoded
                case .unreadable(let reason, let diagnostic):
                    if let diagnostic {
                        AppLog.app.error("metab updates failed: \(diagnostic, privacy: .public)")
                    }
                    resolvedError = reason
                    let manifest = offline ? nil : await fetchManifest(inherited)
                    guard !Task.isCancelled, self.generation == current else { return }
                    let afterFallback = eligible()
                    guard afterFallback == activeSetup else {
                        self.invalidate(setup: afterFallback)
                        return
                    }
                    guard !Task.isCancelled, self.generation == current else { return }
                    resolvedReport = UpdateReport.localFallback(
                        appVersion: app.version,
                        discoveredCLI: .runnable(version: activeSetup.runtime.version),
                        appMinimumCLI: MetabRequirement.minimum,
                        manifest: manifest,
                        isOffline: offline)
                }
            } else {
                let currentDiscovered = discovered()
                let manifest = offline ? nil : await fetchManifest(inherited)
                guard !Task.isCancelled, self.generation == current else { return }
                let after = eligible()
                guard after == nil else {
                    self.invalidate(setup: after)
                    return
                }
                guard !Task.isCancelled, self.generation == current else { return }
                resolvedReport = UpdateReport.localFallback(
                    appVersion: app.version,
                    discoveredCLI: currentDiscovered,
                    appMinimumCLI: MetabRequirement.minimum,
                    manifest: manifest,
                    isOffline: offline)
            }

            guard !Task.isCancelled, self.generation == current else { return }
            self.report = resolvedReport
            self.errorMessage = resolvedError
            self.lastCheckedAt = Date()
            self.isChecking = false
            self.task = nil
            onComplete?(resolvedReport)
        }
    }
}

struct UpdatesActions {
    var checkAgain: () -> Void
    var openWebsite: (URL) -> Void
    var openCLISetup: () -> Void = {}
    var openCheckSetup: () -> Void = {}
}

/// Settings > Updates: shows native app and `metab` CLI versions, prioritized update cards
/// (native macOS app first, then CLI), and a Check Again action matching Check Setup's style.
struct UpdatesView: View {
    let model: UpdatesModel
    let runtime: RuntimeModel
    let app: AppIdentity
    let actions: UpdatesActions

    var body: some View {
        VStack(alignment: .leading, spacing: 12) {
            ScrollView(.vertical) {
                VStack(alignment: .leading, spacing: 14) {
                    Text("Updates checks installed Metabrowser and metab CLI versions against local requirements and published releases.")
                        .font(SettingsTypography.body)
                        .fixedSize(horizontal: false, vertical: true)

                    statusSection

                    if let error = model.errorMessage {
                        Label {
                            Text(error).font(SettingsTypography.body)
                        } icon: {
                            Image(systemName: "info.circle").foregroundStyle(.secondary)
                        }
                        .fixedSize(horizontal: false, vertical: true)
                    }

                    Divider()

                    recommendationsSection
                }
                .padding(12)
                .frame(maxWidth: .infinity, alignment: .leading)
            }
            .accessibilityLabel("Updates")
            .clipShape(RoundedRectangle(cornerRadius: 6))
            .overlay(RoundedRectangle(cornerRadius: 6).strokeBorder(Color(nsColor: .separatorColor)))

            HStack {
                NativePushButton(title: "Check Again", action: actions.checkAgain)
                    .disabled(model.isChecking)
                if model.isChecking {
                    ProgressView().controlSize(.small)
                }
                if let checkedLabel = lastCheckedLabel {
                    Text(checkedLabel)
                        .font(SettingsTypography.body)
                        .foregroundStyle(.secondary)
                }
                Spacer()
                NativePushButton(title: "Check Setup…", action: actions.openCheckSetup)
                ExternalLink("metabrowser.dev", destination: ProjectLinks.website, font: SettingsTypography.bodyNSFont)
            }
        }
        .textSelection(.enabled)
        .padding(20)
        .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .topLeading)
    }

    private var lastCheckedLabel: String? {
        if let iso = model.report?.checkedAt, let formatted = UpdateCheck.formattedTimestamp(iso) {
            return "Last checked: \(formatted)"
        }
        if let date = model.lastCheckedAt {
            let formatter = DateFormatter()
            formatter.dateStyle = .medium
            formatter.timeStyle = .short
            return "Last checked: \(formatter.string(from: date))"
        }
        return nil
    }

    private var statusSection: some View {
        let report = model.report
        let discovered = DiscoveredCLI.classify(setup: runtime.setup, tried: runtime.tried)
        let appInstalled = report?.app.installed ?? app.version ?? app.aboutApplicationVersion
        let appLatest = report?.app.latest
        let cliInstalled = report?.cli.installed ?? discovered.discoveredVersion
        let cliMinimum = report?.cli.appMinimum ?? MetabRequirement.minimum
        let cliLatest = report?.cli.latest

        return Grid(alignment: .leadingFirstTextBaseline, horizontalSpacing: 12, verticalSpacing: 8) {
            GridRow {
                Text("Metabrowser.app")
                    .font(SettingsTypography.body).bold()
                HStack(spacing: 8) {
                    Text(appStatusLine(installed: appInstalled, latest: appLatest, report: report))
                        .font(SettingsTypography.body)
                        .fixedSize(horizontal: false, vertical: true)
                    Spacer()
                    appBadge(report: report)
                }
            }
            GridRow {
                Text("metab CLI")
                    .font(SettingsTypography.body).bold()
                HStack(spacing: 8) {
                    Text(cliStatusLine(
                        discovered: discovered,
                        installed: cliInstalled,
                        minimum: cliMinimum,
                        latest: cliLatest))
                        .font(SettingsTypography.body)
                        .fixedSize(horizontal: false, vertical: true)
                    Spacer()
                    cliBadge(discovered: discovered, installed: cliInstalled, report: report)
                }
            }
        }
    }

    private func appStatusLine(installed: String, latest: String?, report: UpdateReport?) -> String {
        if let latest {
            return "\(installed) (latest: \(latest))"
        }
        if report?.remoteStatus == "offline" {
            return "\(installed) (offline)"
        }
        return installed
    }

    private func cliStatusLine(
        discovered: DiscoveredCLI,
        installed: String?,
        minimum: String,
        latest: String?
    ) -> String {
        var parts: [String] = []
        switch discovered {
        case .tooOld(let version, _, _):
            parts.append("metab \(version) (below required \(minimum))")
        case .untrusted:
            parts.append("skipped untrusted copy")
            parts.append("app requires \(minimum)+")
        case .unusable:
            parts.append("installed copy could not be verified")
            parts.append("app requires \(minimum)+")
        case .runnable:
            if let installed {
                parts.append("metab \(installed)")
            }
            parts.append("app recommends \(minimum)+")
        case .missing:
            if let installed {
                parts.append("metab \(installed)")
            } else {
                parts.append("not installed")
            }
            parts.append("app recommends \(minimum)+")
        }
        if let latest {
            parts.append("latest \(latest)")
        }
        return parts.joined(separator: " · ")
    }

    @ViewBuilder private func appBadge(report: UpdateReport?) -> some View {
        if model.isChecking && report == nil {
            Text("Checking…").font(SettingsTypography.body).foregroundStyle(.secondary)
        } else if let report {
            if report.app.behindCLIMinimum {
                statusBadge("Update required", symbol: "exclamationmark.triangle.fill", color: .orange)
            } else if report.hasAppUpdate {
                statusBadge("Update available", symbol: "arrow.down.circle.fill", color: .orange)
            } else if report.remoteStatus == "ok"
                || report.remoteStatus == "cached"
                || (report.remoteStatus == "partial" && report.app.latest != nil)
            {
                statusBadge("Up to date", symbol: "checkmark.circle.fill", color: .green)
            } else if report.remoteStatus == "offline" {
                statusBadge("Offline", symbol: "info.circle", color: .secondary)
            } else {
                statusBadge("Local only", symbol: "info.circle", color: .secondary)
            }
        }
    }

    @ViewBuilder private func cliBadge(
        discovered: DiscoveredCLI,
        installed: String?,
        report: UpdateReport?
    ) -> some View {
        switch discovered {
        case .tooOld:
            statusBadge("Update required", symbol: "exclamationmark.triangle.fill", color: .orange)
        case .untrusted:
            statusBadge("Needs confirmation", symbol: "exclamationmark.triangle.fill", color: .orange)
        case .unusable:
            statusBadge("Needs attention", symbol: "exclamationmark.triangle.fill", color: .orange)
        case .missing:
            if installed == nil {
                statusBadge("Not installed", symbol: "exclamationmark.triangle.fill", color: .orange)
            } else if let report {
                runnableCLIBadge(report: report)
            }
        case .runnable:
            if let report {
                runnableCLIBadge(report: report)
            }
        }
    }

    @ViewBuilder private func runnableCLIBadge(report: UpdateReport) -> some View {
        if report.cli.behindAppMinimum {
            statusBadge("Update required", symbol: "exclamationmark.triangle.fill", color: .orange)
        } else if report.cli.updateAvailable {
            statusBadge("Update available", symbol: "arrow.down.circle.fill", color: .orange)
        } else if report.remoteStatus == "ok"
            || report.remoteStatus == "cached"
            || (report.remoteStatus == "partial" && report.cli.latest != nil)
        {
            statusBadge("Up to date", symbol: "checkmark.circle.fill", color: .green)
        } else {
            statusBadge("Compatible", symbol: "checkmark.circle.fill", color: .green)
        }
    }

    private func statusBadge(_ label: String, symbol: String, color: Color) -> some View {
        Label {
            Text(label).font(SettingsTypography.body).foregroundStyle(.secondary)
        } icon: {
            Image(systemName: symbol).foregroundStyle(color)
        }
    }

    @ViewBuilder private var recommendationsSection: some View {
        if model.isChecking && model.report == nil {
            HStack(spacing: 8) {
                ProgressView().controlSize(.small)
                Text("Checking for updates…")
                    .font(SettingsTypography.body)
                    .foregroundStyle(.secondary)
            }
        } else if let report = model.report {
            if !report.recommendations.isEmpty {
                let ordered = report.recommendations.sorted { $0.priority < $1.priority }
                ForEach(ordered) { rec in
                    if rec.isAppUpdate {
                        appUpdateCard(rec: rec, report: report)
                    } else {
                        cliUpdateCard(rec: rec)
                    }
                }
            } else if report.isUpToDate {
                Label {
                    Text("Metabrowser and metab are up to date.")
                        .font(SettingsTypography.heading)
                } icon: {
                    Image(systemName: "checkmark.circle.fill").foregroundStyle(.green)
                }
            } else if report.remoteStatus == "offline" {
                Label {
                    Text("Offline mode active. Local compatibility checks passed.")
                        .font(SettingsTypography.body)
                        .foregroundStyle(.secondary)
                } icon: {
                    Image(systemName: "info.circle").foregroundStyle(.secondary)
                }
            } else {
                Label {
                    Text("Could not reach remote update sources. Local compatibility checks passed.")
                        .font(SettingsTypography.body)
                        .foregroundStyle(.secondary)
                } icon: {
                    Image(systemName: "info.circle").foregroundStyle(.secondary)
                }
            }
        } else {
            Text("Click Check Again to check for updates.")
                .font(SettingsTypography.body)
                .foregroundStyle(.secondary)
        }
    }

    private func appUpdateCard(rec: UpdateReport.Recommendation, report: UpdateReport) -> some View {
        VStack(alignment: .leading, spacing: 8) {
            Label {
                Text(rec.title).font(SettingsTypography.heading)
            } icon: {
                Image(systemName: "arrow.down.circle.fill").foregroundStyle(.orange)
            }
            Text(rec.summary)
                .font(SettingsTypography.body)
                .fixedSize(horizontal: false, vertical: true)
            VStack(alignment: .leading, spacing: 4) {
                Text("1. Quit Metabrowser (⌘Q).")
                Text("2. Download the latest disk image from metabrowser.dev and drag Metabrowser to Applications to replace your current copy.")
                Text("3. Reopen Metabrowser from Applications.")
            }
            .font(SettingsTypography.body)
            .foregroundStyle(.secondary)
            .fixedSize(horizontal: false, vertical: true)
            HStack(spacing: 12) {
                NativePushButton(title: "Open metabrowser.dev", isProminent: true) {
                    actions.openWebsite(rec.resolvedURL ?? report.app.resolvedWebsiteURL)
                }
                if let releaseURL = report.app.resolvedReleaseURL {
                    ExternalLink("Release Notes on GitHub", destination: releaseURL)
                }
            }
        }
        .padding(12)
        .frame(maxWidth: .infinity, alignment: .leading)
        .background(Color(nsColor: .controlBackgroundColor))
        .clipShape(RoundedRectangle(cornerRadius: 6))
        .overlay(RoundedRectangle(cornerRadius: 6).strokeBorder(Color(nsColor: .separatorColor)))
    }

    private func cliUpdateCard(rec: UpdateReport.Recommendation) -> some View {
        VStack(alignment: .leading, spacing: 8) {
            Label {
                Text(rec.title).font(SettingsTypography.heading)
            } icon: {
                Image(systemName: rec.severity == "required" ? "exclamationmark.triangle.fill" : "arrow.down.circle.fill")
                    .foregroundStyle(.orange)
            }
            Text(rec.summary)
                .font(SettingsTypography.body)
                .fixedSize(horizontal: false, vertical: true)
            if let command = rec.command {
                CopyableCommand(text: command)
            }
            NativePushButton(title: "Open CLI Setup", action: actions.openCLISetup)
        }
        .padding(12)
        .frame(maxWidth: .infinity, alignment: .leading)
        .background(Color(nsColor: .controlBackgroundColor))
        .clipShape(RoundedRectangle(cornerRadius: 6))
        .overlay(RoundedRectangle(cornerRadius: 6).strokeBorder(Color(nsColor: .separatorColor)))
    }
}
