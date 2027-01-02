import AppKit
import ShellCore
import SwiftUI

/// An explicit recovery action bound to the original diagnostic location.
struct DiagnosticRecovery {
    let location: URL
    private let revealInFinder: (URL) -> Void

    init(location: URL, revealInFinder: @escaping (URL) -> Void) {
        self.location = location
        self.revealInFinder = revealInFinder
    }

    func reveal() { revealInFinder(location) }
}

/// What a folder window shows in place of the page (`WindowPhase`).
@Observable final class WindowStatus {
    var phase: WindowPhase = .starting
    /// While starting: the start waits for another repository's, behind their launch gate.
    var waitsForAnotherStart = false
    /// While a repository starts: what its server says it is doing, such as how far its
    /// clone has got (`ServerSupervisor.startProgress`).
    var progress: StartProgress?
    /// Only an app-owned diagnostic browse carries its original location for recovery.
    var diagnosticRecovery: DiagnosticRecovery?

    var finderRecovery: DiagnosticRecovery? {
        guard case .failed = phase else { return nil }
        return diagnosticRecovery
    }
}

struct StatusView: View {
    let folderName: String
    let folderPath: String
    let status: WindowStatus
    let retry: () -> Void
    let openServerLog: () -> Void
    let showSettings: () -> Void
    var openCheckSetup: () -> Void = {}

    var body: some View {
        ZStack {
            Color(nsColor: .windowBackgroundColor)
            switch status.phase {
            case .starting:
                StartingView(
                    folderName: folderName, folderPath: folderPath, waits: status.waitsForAnotherStart,
                    progress: status.progress)
            case .failed(let failure):
                FailureView(
                    folderName: folderName, folderPath: folderPath, failure: failure, retry: retry,
                    openServerLog: openServerLog, showSettings: showSettings,
                    openCheckSetup: openCheckSetup, finderRecovery: status.finderRecovery)
            case .waitingForSelection:
                VStack(spacing: 12) {
                    Text("Metabrowser opens \(folderName) when you bring it forward.")
                        .font(SettingsTypography.heading)
                    Text("macOS can ask your permission before an app reads this location.")
                        .font(SettingsTypography.body)
                        .foregroundStyle(.secondary)
                    Text(folderPath)
                        .font(SettingsTypography.body)
                        .foregroundStyle(.secondary)
                }
                .padding(32)
            case .waitingForRuntime:
                VStack(spacing: 12) {
                    Text("Metabrowser needs the metab CLI before it can open \(folderName).")
                        .font(SettingsTypography.heading)
                    NativePushButton(title: "Open CLI Setup…", action: showSettings)
                    ExternalLink(
                        "Installation and troubleshooting guide",
                        destination: ProjectLinks.installationGuide,
                        font: SettingsTypography.bodyNSFont)
                }
                .padding(32)
            case .reloading:
                DelayedSpinner()
            }
        }
        .textSelection(.enabled)
    }
}

/// Anchors the spinner, primary status headline, and target path at a stable vertical
/// position while variable waiting and clone-progress details appear and wrap below them
/// without shifting the header (`docs/design-system.md`, "Native macOS App"). Every
/// secondary message under the headline uses one shared body font and muted ink.
private struct StartingView: View {
    let folderName: String
    let folderPath: String
    let waits: Bool
    let progress: StartProgress?

    var body: some View {
        VStack(spacing: 0) {
            Color.clear.frame(minHeight: 24)
            VStack(spacing: 12) {
                DelayedSpinner()
                Text("Starting Metabrowser for \(folderName)…")
                    .font(SettingsTypography.heading)
                    .multilineTextAlignment(.center)
                    .fixedSize(horizontal: false, vertical: true)
                Text(folderPath)
                    .font(SettingsTypography.body)
                    .foregroundStyle(.secondary)
                    .multilineTextAlignment(.center)
                    .fixedSize(horizontal: false, vertical: true)
            }
            .padding(.horizontal, 32)
            Color.clear
                .frame(maxWidth: .infinity, minHeight: 24)
                .overlay(alignment: .top) {
                    if waits || progress != nil {
                        VStack(spacing: 8) {
                            if waits {
                                Text("It starts once another repository has finished starting, which a first clone can take minutes to do.")
                                    .multilineTextAlignment(.center)
                                    .fixedSize(horizontal: false, vertical: true)
                            }
                            if let progress {
                                Text(progress.text)
                                    .monospacedDigit()
                                    .multilineTextAlignment(.center)
                                    .fixedSize(horizontal: false, vertical: true)
                            }
                        }
                        .font(SettingsTypography.body)
                        .foregroundStyle(.secondary)
                        .frame(maxWidth: 520)
                        .padding(.top, 16)
                        .padding(.horizontal, 32)
                    }
                }
        }
        .frame(maxWidth: .infinity, maxHeight: .infinity)
    }
}

/// A spinner that appears only after `delay`, so a quick start or reload never flashes one.
private struct DelayedSpinner: View {
    /// Below this, a delay reads as instant, and a spinner would only flash.
    static let delay = Duration.milliseconds(300)
    @State private var showsSpinner = false

    var body: some View {
        ProgressView().opacity(showsSpinner ? 1 : 0)
            .task {
                try? await Task.sleep(for: Self.delay)  // cancelled: the view went away
                showsSpinner = true
            }
    }
}

private struct FailureView: View {
    let folderName: String
    let folderPath: String
    let failure: ServerFailure
    let retry: () -> Void
    let openServerLog: () -> Void
    let showSettings: () -> Void
    let openCheckSetup: () -> Void
    let finderRecovery: DiagnosticRecovery?

    var body: some View {
        VStack(alignment: .leading, spacing: 12) {
            if let gitHub = failure.gitHub {
                Label("Metabrowser could not open \(folderPath)", systemImage: "exclamationmark.triangle.fill")
                    .font(.title3.weight(.semibold))
                    .symbolRenderingMode(.multicolor)
                GitHubFailureDetails(failure: gitHub)
                DisclosureGroup {
                    RecentOutput(lines: failure.recentOutput)
                } label: {
                    Text("Recent server output").textSelection(.disabled).nativePointerCursor()
                }
            } else {
                Label("Metabrowser could not serve \(folderName)", systemImage: "exclamationmark.triangle.fill")
                    .font(.title3.weight(.semibold))
                    .symbolRenderingMode(.multicolor)
                Text(failure.summary)
                ExternalLink(
                    "Installation and troubleshooting guide",
                    destination: ProjectLinks.macosSetupGuide,
                    font: SettingsTypography.bodyNSFont)
                if !failure.recentOutput.isEmpty {
                    DisclosureGroup {
                        RecentOutput(lines: failure.recentOutput)
                    } label: {
                        Text("Recent server output").textSelection(.disabled).nativePointerCursor()
                    }
                }
            }
            VStack(alignment: .leading, spacing: 8) {
                HStack(spacing: 8) {
                    NativePushButton(title: "Retry", keyEquivalent: "\r", isProminent: true, action: retry)
                    if let gitHub = failure.gitHub {
                        NativePushButton(title: "Copy Message") {
                            NSPasteboard.general.clearContents()
                            NSPasteboard.general.setString(gitHub.copiedText(location: folderPath), forType: .string)
                        }
                    }
                    NativePushButton(title: "Open Server Log", action: openServerLog)
                }
                HStack(spacing: 8) {
                    NativePushButton(title: "CLI Setup…", action: showSettings)
                    NativePushButton(title: "Check Setup…", action: openCheckSetup)
                }
            }
            if let finderRecovery {
                Text("You can reveal this diagnostic in Finder while repairing metab.")
                    .foregroundStyle(.secondary)
                HStack {
                    Text(finderRecovery.location.path(percentEncoded: false))
                        .font(SettingsTypography.body)
                        .fixedSize(horizontal: false, vertical: true)
                    Spacer()
                    NativePushButton(title: "Reveal in Finder", action: finderRecovery.reveal)
                }
            }
        }
        .textSelection(.enabled)
        .padding(28)
        .frame(maxWidth: 760)
    }
}

/// Shows the failure and any commands to copy. For sign-in failures, switching back to
/// the app retries the request.
private struct GitHubFailureDetails: View {
    let failure: GitHubFailure

    var body: some View {
        VStack(alignment: .leading, spacing: 10) {
            Text(failure.headline).font(.headline)
            Text(failure.explanation).fixedSize(horizontal: false, vertical: true)
            Text(failure.message)
                .foregroundStyle(.secondary)
                .fixedSize(horizontal: false, vertical: true)
            ForEach(Array(failure.steps.enumerated()), id: \.offset) { _, step in
                VStack(alignment: .leading, spacing: 4) {
                    Text(step.purpose)
                    CopyableCommand(text: step.command)
                }
            }
            if failure.rechecksOnActivation {
                Text(GitHubFailure.recheckNote).foregroundStyle(.secondary)
            }
        }
    }
}

/// The server's newest lines, scrolled to the end; Open Server Log shows the rest.
private struct RecentOutput: View {
    let lines: [String]

    /// The newest lines fit the view.
    private static let shownLines = 120

    private var text: String {
        lines.isEmpty ? "(no output)" : lines.suffix(Self.shownLines).joined(separator: "\n")
    }

    var body: some View {
        ScrollView {
            Text(text)
                .font(.system(size: 11, design: .monospaced))
                .frame(maxWidth: .infinity, alignment: .leading)
                .textSelection(.enabled)
                .padding(8)
        }
        .defaultScrollAnchor(.bottom)
        .frame(minHeight: 120, maxHeight: 320)
        .background(Color(nsColor: .textBackgroundColor))
        .clipShape(RoundedRectangle(cornerRadius: 6))
        .overlay(RoundedRectangle(cornerRadius: 6).stroke(Color(nsColor: .separatorColor)))
    }
}
