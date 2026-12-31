import AppKit
import ShellCore
import SwiftUI

/// Non-modal startup window shown when automatic discovery finds no usable `metab` CLI.
///
/// Explains why Metabrowser needs `metab` and `uv`, links to Astral’s `uv` docs and
/// Metabrowser’s GitHub setup guide via `ExternalLink`, and leads directly to
/// Settings → CLI Setup on Continue. Never runs a modal loop, so `SetupWatch`, external
/// link clicks, and signal-driven quit remain responsive.
final class CLISetupPromptWindowController: NSWindowController, NSWindowDelegate {
    static let contentWidth: CGFloat = 500

    var onContinue: () -> Void = {}
    var onDismiss: () -> Void = {}

    private(set) var currentPrompt: StartupSetupPrompt?
    private let hosting: NSHostingController<CLISetupPromptContainer>
    private var placed = false
    private var suppressDismissOnClose = false

    init() {
        let hosting = NSHostingController(
            rootView: CLISetupPromptContainer(prompt: nil, onContinue: {}, onDismiss: {}))
        hosting.sizingOptions = []
        self.hosting = hosting
        let window = NSWindow(contentViewController: hosting)
        window.styleMask = [.titled, .closable]
        window.isReleasedWhenClosed = false
        window.title = "Metabrowser CLI Setup"
        window.setContentSize(NSSize(width: Self.contentWidth, height: 260))
        super.init(window: window)
        window.delegate = self
    }

    @available(*, unavailable)
    required init?(coder: NSCoder) { fatalError("unused") }

    /// Updates the displayed copy for `prompt`, sizes the window to fit cleanly, and brings
    /// it forward without entering a modal loop.
    func show(_ prompt: StartupSetupPrompt) {
        currentPrompt = prompt
        hosting.rootView = CLISetupPromptContainer(
            prompt: prompt,
            onContinue: { [weak self] in self?.handleContinue() },
            onDismiss: { [weak self] in self?.handleDismiss() })
        guard let window else { return }
        window.title = prompt.windowTitle
        hosting.view.layoutSubtreeIfNeeded()
        let fitting = hosting.sizeThatFits(in: NSSize(width: Self.contentWidth, height: 1200))
        window.setContentSize(NSSize(width: Self.contentWidth, height: max(220, ceil(fitting.height))))
        if !placed {
            placed = true
            window.center()
        }
        showWindow(nil)
        window.makeKeyAndOrderFront(nil)
    }

    /// Closes the prompt programmatically (on Continue, opening Settings, or automatic
    /// runtime adoption) without firing `onDismiss`.
    func closePrompt() {
        guard let window, window.isVisible else { return }
        suppressDismissOnClose = true
        defer { suppressDismissOnClose = false }
        window.close()
    }

    private func handleContinue() {
        closePrompt()
        onContinue()
    }

    private func handleDismiss() {
        closePrompt()
        onDismiss()
    }

    // MARK: - NSWindowDelegate

    func windowWillClose(_ notification: Notification) {
        guard !suppressDismissOnClose else { return }
        onDismiss()
    }
}

private struct CLISetupPromptContainer: View {
    let prompt: StartupSetupPrompt?
    let onContinue: () -> Void
    let onDismiss: () -> Void

    var body: some View {
        if let prompt {
            CLISetupPromptView(prompt: prompt, onContinue: onContinue, onDismiss: onDismiss)
        } else {
            Color.clear.frame(width: CLISetupPromptWindowController.contentWidth, height: 1)
        }
    }
}

/// Content view of the non-modal startup CLI setup prompt window.
struct CLISetupPromptView: View {
    let prompt: StartupSetupPrompt
    let onContinue: () -> Void
    let onDismiss: () -> Void

    var body: some View {
        VStack(alignment: .leading, spacing: 16) {
            HStack(alignment: .top, spacing: 16) {
                Image(nsImage: NSApplication.shared.applicationIconImage)
                    .resizable()
                    .frame(width: 56, height: 56)
                    .accessibilityHidden(true)
                VStack(alignment: .leading, spacing: 10) {
                    Text(prompt.headline)
                        .font(SettingsTypography.heading)
                        .fixedSize(horizontal: false, vertical: true)
                    Text(prompt.leadText)
                        .font(SettingsTypography.body)
                        .fixedSize(horizontal: false, vertical: true)
                    if let detail = prompt.detailText {
                        Text(detail)
                            .font(SettingsTypography.small)
                            .foregroundStyle(.secondary)
                            .fixedSize(horizontal: false, vertical: true)
                    }
                    Text(prompt.moreHelpText)
                        .font(SettingsTypography.body)
                        .fixedSize(horizontal: false, vertical: true)
                    VStack(alignment: .leading, spacing: 4) {
                        ExternalLink(
                            "About uv (docs.astral.sh/uv)",
                            destination: prompt.uvLinkURL,
                            font: SettingsTypography.smallNSFont)
                        ExternalLink(
                            "Setup instructions on github.com/jlevy/metabrowser",
                            destination: prompt.setupGuideURL,
                            font: SettingsTypography.smallNSFont)
                        if let releasesURL = prompt.releasesURL {
                            ExternalLink(
                                "Metabrowser Releases on GitHub",
                                destination: releasesURL,
                                font: SettingsTypography.smallNSFont)
                        }
                    }
                }
                .textSelection(.enabled)
            }
            HStack {
                Spacer()
                NativePushButton(
                    title: prompt.secondaryActionLabel,
                    keyEquivalent: "\u{1b}",
                    action: onDismiss)
                NativePushButton(
                    title: prompt.primaryActionLabel,
                    keyEquivalent: "\r",
                    isProminent: true,
                    action: onContinue)
            }
        }
        .padding(20)
        .frame(width: CLISetupPromptWindowController.contentWidth, alignment: .leading)
    }
}
