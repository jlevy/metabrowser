import AppKit
import ShellCore
import ShellViews
import SwiftUI

/// Guided installation and upgrade steps shown in Settings > CLI Setup when no usable `metab`
/// is selected.
struct SetupGuideView: View {
    let guide: SetupGuide
    let app: AppIdentity

    var body: some View {
        VStack(alignment: .leading, spacing: 14) {
            VStack(alignment: .leading, spacing: 6) {
                Text(guide.heading)
                    .font(SettingsTypography.heading)
                    .fixedSize(horizontal: false, vertical: true)
                Text(guide.lead)
                    .font(SettingsTypography.body)
                    .fixedSize(horizontal: false, vertical: true)
                ForEach(Array(guide.notices.enumerated()), id: \.offset) { _, notice in
                    Text(notice)
                        .font(SettingsTypography.body).foregroundStyle(.secondary)
                        .fixedSize(horizontal: false, vertical: true)
                }
                if guide.suggestsAppUpdate {
                    VStack(alignment: .leading, spacing: 4) {
                        Text(
                            "If a newer metab CLI requires a newer Metabrowser app, download the latest release:"
                        )
                        .font(SettingsTypography.body).foregroundStyle(.secondary)
                        .fixedSize(horizontal: false, vertical: true)
                        ExternalLink(
                            "Check Metabrowser Releases on GitHub",
                            destination: ProjectLinks.releases)
                    }
                    .padding(.top, 2)
                }
            }

            VStack(alignment: .leading, spacing: 6) {
                if guide.uvInstalled {
                    Label {
                        Text("uv is installed").font(SettingsTypography.body).bold()
                    } icon: {
                        Image(systemName: "checkmark.circle.fill").foregroundStyle(.green)
                    }
                    if let uvPath = guide.uvPath {
                        PathText(path: uvPath, font: SettingsTypography.bodyNSFont)
                    }
                    HStack(alignment: .firstTextBaseline, spacing: 4) {
                        Text("Skip straight to installing metab below. More about uv:")
                            .font(SettingsTypography.body).foregroundStyle(.secondary)
                            .fixedSize(horizontal: false, vertical: true)
                        ExternalLink(
                            "docs.astral.sh/uv",
                            destination: ProjectLinks.uvInstallation)
                    }
                } else {
                    Text("Install uv").font(SettingsTypography.body).bold()
                    Text(
                        "The metab CLI is a Python package installed via uv, Astral’s fast Python tool manager. If you don’t have uv yet, install it in your terminal:"
                    )
                    .font(SettingsTypography.body)
                    .fixedSize(horizontal: false, vertical: true)
                    CopyableCommand(text: SetupGuide.uvInstallCommand)
                    HStack(alignment: .firstTextBaseline, spacing: 4) {
                        Text("For more about uv and install options, visit:")
                            .font(SettingsTypography.body).foregroundStyle(.secondary)
                            .fixedSize(horizontal: false, vertical: true)
                        ExternalLink(
                            "docs.astral.sh/uv",
                            destination: ProjectLinks.uvInstallation)
                    }
                }
            }

            VStack(alignment: .leading, spacing: 6) {
                Text("Install or update metab").font(SettingsTypography.body).bold()
                Text("Run this command in your terminal:")
                    .font(SettingsTypography.body)
                    .fixedSize(horizontal: false, vertical: true)
                CopyableCommand(text: SetupGuide.metabInstallCommand)
            }

            VStack(alignment: .leading, spacing: 6) {
                Text(
                    "After installing, click Refresh below to discover metab, or wait a moment while Metabrowser watches for it automatically."
                )
                .font(SettingsTypography.body).foregroundStyle(.secondary)
                .fixedSize(horizontal: false, vertical: true)
                VStack(alignment: .leading, spacing: 2) {
                    Text("Watching for metab in:").font(SettingsTypography.body).foregroundStyle(.secondary)
                    PathText(path: guide.binDirectory, font: SettingsTypography.bodyNSFont)
                }
            }
        }
        .textSelection(.enabled)
        .frame(maxWidth: .infinity, alignment: .leading)
    }
}

/// Displays the full copyable agent setup instructions visibly in a selectable box alongside
/// a fixed-width copy button so users can read or copy them without hidden text or button
/// resizing.
struct AgentInstructionsSection: View {
    let instructions: String

    var body: some View {
        VStack(alignment: .leading, spacing: 8) {
            Text("Instructions for a Coding Agent").font(SettingsTypography.body).bold()
            Text(
                "Give these instructions to a coding agent (such as Claude Code, Codex, or Antigravity) to set up metab, optional GitHub CLI (gh), and the Agent Skill:"
            )
            .font(SettingsTypography.body).foregroundStyle(.secondary)
            .fixedSize(horizontal: false, vertical: true)
            Text(instructions)
                .font(SettingsTypography.monospaced)
                .textSelection(.enabled)
                .fixedSize(horizontal: false, vertical: true)
                .frame(maxWidth: .infinity, alignment: .leading)
                .padding(10)
                .background(Color(nsColor: .textBackgroundColor))
                .clipShape(RoundedRectangle(cornerRadius: 6))
                .overlay(RoundedRectangle(cornerRadius: 6).strokeBorder(Color(nsColor: .separatorColor)))
            CopyActionButton(label: "Copy Instructions for Agent") { instructions }
        }
        .frame(maxWidth: .infinity, alignment: .leading)
    }
}

/// A command shown in a monospaced box, with a fixed-width button that copies it synchronously.
struct CopyableCommand: View {
    let text: String

    var body: some View {
        HStack(spacing: 8) {
            Text(text)
                .font(SettingsTypography.monospaced)
                .textSelection(.enabled)
                .fixedSize(horizontal: false, vertical: true)
                .padding(.horizontal, 8)
                .padding(.vertical, 4)
                .background(Color(nsColor: .textBackgroundColor))
                .clipShape(RoundedRectangle(cornerRadius: 4))
                .overlay(RoundedRectangle(cornerRadius: 4).strokeBorder(Color(nsColor: .separatorColor)))
            CopyActionButton(label: "Copy", accessibilityLabel: "Copy \(text)") { text }
        }
    }
}

/// Button that copies plain text synchronously to `NSPasteboard.general` and briefly confirms
/// with a `"Copied"` label without changing width or shifting layout.
struct CopyActionButton: View {
    let label: String
    var accessibilityLabel: String?
    let payload: () -> String
    @State private var copied = false
    @State private var resetTask: Task<Void, Never>?

    var body: some View {
        NativePushButton(
            title: copied ? "Copied" : label,
            sizingTitles: [label, "Copied"],
            accessibilityLabel: accessibilityLabel ?? label
        ) {
            NSPasteboard.general.clearContents()
            NSPasteboard.general.setString(payload(), forType: .string)
            copied = true
            resetTask?.cancel()
            resetTask = Task {
                try? await Task.sleep(for: .milliseconds(1500))
                guard !Task.isCancelled else { return }
                copied = false
            }
        }
        .onDisappear { resetTask?.cancel() }
    }
}

/// Native AppKit push button wrapper whose intrinsic size stays constant across `sizingTitles`,
/// inheriting `ChromePushButton`'s pointing-hand cursor (when enabled) and smooth hover/press
/// transitions so every button across Settings, Setup, Updates, Doctor, Welcome, and Status
/// shares one interaction contract by construction.
struct NativePushButton: NSViewRepresentable {
    @Environment(\.isEnabled) private var isEnabled
    let title: String
    var sizingTitles: [String] = []
    var accessibilityLabel: String?
    var keyEquivalent: String = ""
    var isProminent: Bool = false
    let action: () -> Void

    func makeCoordinator() -> Coordinator { Coordinator(action: action) }

    func makeNSView(context: Context) -> FixedWidthPushButton {
        let button = FixedWidthPushButton(
            title: title, target: context.coordinator, action: #selector(Coordinator.clicked(_:)))
        button.bezelStyle = .push
        button.font = SettingsTypography.bodyNSFont
        button.setContentHuggingPriority(.required, for: .horizontal)
        button.setContentHuggingPriority(.required, for: .vertical)
        button.setContentCompressionResistancePriority(.required, for: .horizontal)
        button.setContentCompressionResistancePriority(.required, for: .vertical)
        updateNSView(button, context: context)
        return button
    }

    func updateNSView(_ button: FixedWidthPushButton, context: Context) {
        context.coordinator.action = action
        let allTitles = sizingTitles.isEmpty ? [title] : sizingTitles
        button.updateSizingTitles(allTitles)
        if button.title != title {
            button.title = title
        }
        button.isEnabled = isEnabled
        button.keyEquivalent = keyEquivalent
        button.bezelColor = isProminent ? .controlAccentColor : nil
        button.setAccessibilityLabel(accessibilityLabel ?? title)
    }

    func sizeThatFits(_ proposal: ProposedViewSize, nsView button: FixedWidthPushButton, context: Context) -> CGSize? {
        button.intrinsicContentSize
    }

    final class Coordinator: NSObject {
        var action: () -> Void
        init(action: @escaping () -> Void) { self.action = action }
        @objc func clicked(_ sender: Any?) { action() }
    }
}

/// `ChromePushButton` subclass whose `intrinsicContentSize` is the maximum size across a
/// fixed set of candidate titles, guaranteeing the button never resizes when its title
/// toggles.
final class FixedWidthPushButton: ChromePushButton {
    private var measuredTitles: [String] = []
    private var stableSize: NSSize?

    func updateSizingTitles(_ titles: [String]) {
        guard titles != measuredTitles else { return }
        measuredTitles = titles
        let savedTitle = title
        var maxWidth: CGFloat = 0
        var maxHeight: CGFloat = 0
        for candidate in titles {
            title = candidate
            let size = super.intrinsicContentSize
            maxWidth = max(maxWidth, ceil(size.width))
            maxHeight = max(maxHeight, ceil(size.height))
        }
        title = savedTitle
        stableSize = NSSize(width: maxWidth, height: maxHeight)
        invalidateIntrinsicContentSize()
    }

    override var intrinsicContentSize: NSSize {
        stableSize ?? super.intrinsicContentSize
    }
}
