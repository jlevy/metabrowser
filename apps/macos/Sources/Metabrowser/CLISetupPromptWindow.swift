import AppKit
import ShellCore
import SwiftUI

/// Non-modal startup window shown when automatic discovery finds no usable `metab` CLI,
/// on first launch of a new app version, or when prioritized update actions are needed.
///
/// Never runs a modal loop, so `SetupWatch`, external link clicks, and signal-driven quit
/// remain responsive.
final class CLISetupPromptWindowController: NSWindowController, NSWindowDelegate {
    static let contentWidth: CGFloat = 520

    var onContinue: () -> Void = {}
    var onOpenCheckSetup: () -> Void = {}
    var onAction: ((StartupSetupPrompt.ActionTarget) -> Void)?
    var onDismiss: () -> Void = {}

    private(set) var currentPrompt: StartupSetupPrompt?
    private let hosting: NSHostingController<CLISetupPromptContainer>
    private var placed = false
    private var suppressDismissOnClose = false

    init() {
        let hosting = NSHostingController(
            rootView: CLISetupPromptContainer(prompt: nil, onAction: { _ in }, onDismiss: {}))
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
            onAction: { [weak self] target in self?.handleAction(target) },
            onDismiss: { [weak self] in self?.handleDismiss() })
        guard let window else { return }
        window.title = prompt.windowTitle
        hosting.view.layoutSubtreeIfNeeded()
        let fitting = hosting.sizeThatFits(in: NSSize(width: Self.contentWidth, height: 1200))
        window.setContentSize(NSSize(width: Self.contentWidth, height: max(220, ceil(fitting.height))))
        hosting.view.layoutSubtreeIfNeeded()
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

    private func handleAction(_ target: StartupSetupPrompt.ActionTarget) {
        closePrompt()
        if let onAction {
            onAction(target)
            return
        }
        switch target {
        case .openCLISetup:
            onContinue()
        case .openCheckSetup:
            onOpenCheckSetup()
        case .openWebsite(let url):
            NSWorkspace.shared.open(url)
            onDismiss()
        case .dismiss:
            onDismiss()
        }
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
    let onAction: (StartupSetupPrompt.ActionTarget) -> Void
    let onDismiss: () -> Void

    var body: some View {
        if let prompt {
            CLISetupPromptView(prompt: prompt, onAction: onAction, onDismiss: onDismiss)
        } else {
            Color.clear.frame(width: CLISetupPromptWindowController.contentWidth, height: 1)
        }
    }
}

/// Content view of the non-modal startup Welcome and CLI setup prompt window.
struct CLISetupPromptView: View {
    let prompt: StartupSetupPrompt
    let onAction: (StartupSetupPrompt.ActionTarget) -> Void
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
                            .font(SettingsTypography.body)
                            .foregroundStyle(.secondary)
                            .fixedSize(horizontal: false, vertical: true)
                    }
                    if !prompt.actionSections.isEmpty {
                        VStack(alignment: .leading, spacing: 10) {
                            ForEach(prompt.actionSections) { section in
                                VStack(alignment: .leading, spacing: 6) {
                                    Text(section.title)
                                        .font(SettingsTypography.body).bold()
                                        .fixedSize(horizontal: false, vertical: true)
                                    Text(section.body)
                                        .font(SettingsTypography.body)
                                        .foregroundStyle(.secondary)
                                        .fixedSize(horizontal: false, vertical: true)
                                    NativePushButton(title: section.buttonTitle) {
                                        onAction(section.target)
                                    }
                                }
                                .padding(10)
                                .frame(maxWidth: .infinity, alignment: .leading)
                                .background(Color(nsColor: .controlBackgroundColor))
                                .clipShape(RoundedRectangle(cornerRadius: 6))
                                .overlay(
                                    RoundedRectangle(cornerRadius: 6)
                                        .strokeBorder(Color(nsColor: .separatorColor)))
                            }
                        }
                    }
                    if !prompt.guidanceNotes.isEmpty {
                        VStack(alignment: .leading, spacing: 6) {
                            ForEach(Array(prompt.guidanceNotes.enumerated()), id: \.offset) { _, note in
                                Text(note)
                                    .font(SettingsTypography.body)
                                    .foregroundStyle(.secondary)
                                    .fixedSize(horizontal: false, vertical: true)
                            }
                        }
                    }
                    if prompt.setupGuideURL != nil || prompt.releasesURL != nil {
                        VStack(alignment: .leading, spacing: 4) {
                            if let setupGuideURL = prompt.setupGuideURL {
                                ExternalLink(
                                    "Installation guide on metabrowser.dev",
                                    destination: setupGuideURL)
                            }
                            if let releasesURL = prompt.releasesURL {
                                ExternalLink(
                                    "Metabrowser Releases on GitHub",
                                    destination: releasesURL)
                            }
                        }
                    }
                }
                .textSelection(.enabled)
            }
            HStack {
                if let auxiliary = prompt.auxiliaryAction {
                    NativePushButton(title: auxiliary.title) {
                        onAction(auxiliary.target)
                    }
                }
                Spacer()
                if let secondary = prompt.secondaryActionLabel {
                    NativePushButton(
                        title: secondary,
                        keyEquivalent: "\u{1b}",
                        action: onDismiss)
                }
                NativePushButton(
                    title: prompt.primaryActionLabel,
                    keyEquivalent: "\r",
                    isProminent: true)
                {
                    onAction(prompt.primaryTarget)
                }
            }
        }
        .padding(20)
        .frame(width: CLISetupPromptWindowController.contentWidth, alignment: .leading)
    }
}
