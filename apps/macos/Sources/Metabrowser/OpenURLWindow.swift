import AppKit
import ShellCore
import ShellViews

/// File > Open URL… displays the submission's progress and errors under the field.
/// It stays open until the app presents the repository's window. Editing or closing
/// drops the current submission.
///
/// A panel, so it never becomes the main window: the File and View items aimed at a
/// folder's window still reach the window behind it.
final class OpenURLWindowController: NSWindowController, NSWindowDelegate, NSTextFieldDelegate {
    private var panel = OpenURLPanel()
    private let field = NSTextField()
    private let errorIcon = NSImageView()
    private let message = NSTextField.selectableWrappingLabel()
    private let errorRow = NSStackView()
    private let spinner = NSProgressIndicator()
    private let progressLabel = NSTextField.selectableLabel()
    private let recoveryButton = ChromePushButton(
        title: SetupRecoveryAction.openCLISetup.buttonTitle, target: nil, action: nil)
    private let openButton = ChromePushButton(title: "Open", target: nil, action: nil)
    private let cancelButton = ChromePushButton(title: "Cancel", target: nil, action: nil)
    private let content = NSStackView()
    private let onOpen: (OpenURLPanel.Request) -> Void
    private let onDrop: (OpenURLPanel.Request) -> Void
    private let onRecovery: (SetupRecoveryAction) -> Void

    /// The panel's width, in points: a pull request's URL shows whole.
    private static let width: CGFloat = 520
    private static let margin: CGFloat = 20

    init(
        onOpen: @escaping (OpenURLPanel.Request) -> Void,
        onDrop: @escaping (OpenURLPanel.Request) -> Void,
        onRecovery: @escaping (SetupRecoveryAction) -> Void = { _ in }
    ) {
        self.onOpen = onOpen
        self.onDrop = onDrop
        self.onRecovery = onRecovery
        let window = NSPanel(
            contentRect: NSRect(x: 0, y: 0, width: Self.width, height: 160),
            styleMask: [.titled, .closable], backing: .buffered, defer: true)
        window.title = "Open URL"
        window.isReleasedWhenClosed = false
        window.hidesOnDeactivate = false
        super.init(window: window)
        window.delegate = self
        build(in: window)
        render()
    }

    @available(*, unavailable)
    required init?(coder: NSCoder) { fatalError("unused") }

    private func build(in window: NSWindow) {
        let inner = Self.width - 2 * Self.margin
        let prompt = NSTextField.selectableWrappingLabel(
            "Open a GitHub repository, pull request, commit, file, or folder in Metabrowser’s copy.")
        prompt.font = SettingsTypography.bodyNSFont
        prompt.preferredMaxLayoutWidth = inner
        let examples = NSTextField.selectableWrappingLabel("""
            https://github.com/jlevy/metabrowser
            github.com/jlevy/metabrowser
            jlevy/metabrowser
            """)
        examples.preferredMaxLayoutWidth = inner
        examples.font = SettingsTypography.monospacedNSFont
        examples.textColor = .secondaryLabelColor
        examples.setAccessibilityElement(true)
        examples.setAccessibilityRole(.staticText)
        field.placeholderString = "GitHub link or repository"
        field.setAccessibilityLabel("GitHub link or repository")
        field.usesSingleLineMode = true
        field.cell?.isScrollable = true
        field.cell?.wraps = false
        field.delegate = self
        field.widthAnchor.constraint(equalToConstant: inner).isActive = true
        errorIcon.image = NSImage(systemSymbolName: "xmark.octagon.fill", accessibilityDescription: "Error")
        errorIcon.symbolConfiguration = NSImage.SymbolConfiguration(pointSize: 14, weight: .regular)
        errorIcon.contentTintColor = .systemRed
        errorIcon.setContentHuggingPriority(.required, for: .horizontal)
        errorIcon.setContentCompressionResistancePriority(.required, for: .horizontal)
        message.font = SettingsTypography.bodyNSFont
        message.textColor = .labelColor
        message.preferredMaxLayoutWidth = inner - 22
        errorRow.orientation = .horizontal
        errorRow.alignment = .top
        errorRow.spacing = 8
        errorRow.addArrangedSubview(errorIcon)
        errorRow.addArrangedSubview(message)
        spinner.style = .spinning
        spinner.controlSize = .small
        spinner.isDisplayedWhenStopped = false
        spinner.setAccessibilityElement(false)  // the status text describes the work
        progressLabel.font = SettingsTypography.bodyNSFont
        progressLabel.textColor = .secondaryLabelColor
        recoveryButton.target = self
        recoveryButton.action = #selector(openRecovery(_:))
        cancelButton.target = self
        cancelButton.action = #selector(cancelPanel(_:))
        cancelButton.keyEquivalent = "\u{1b}"
        openButton.target = self
        openButton.action = #selector(openLink(_:))
        openButton.keyEquivalent = "\r"
        let buttons = NSStackView()
        buttons.orientation = .horizontal
        buttons.alignment = .centerY
        buttons.addView(spinner, in: .leading)
        buttons.addView(progressLabel, in: .leading)
        buttons.addView(recoveryButton, in: .leading)
        buttons.addView(cancelButton, in: .trailing)
        buttons.addView(openButton, in: .trailing)
        buttons.widthAnchor.constraint(equalToConstant: inner).isActive = true
        content.orientation = .vertical
        content.alignment = .leading
        content.spacing = 12
        content.edgeInsets = NSEdgeInsets(top: Self.margin, left: Self.margin, bottom: Self.margin, right: Self.margin)
        for view in [prompt, field, errorRow, examples, buttons] { content.addArrangedSubview(view) }
        content.setCustomSpacing(6, after: field)
        window.contentView = content
        window.initialFirstResponder = field
    }

    /// Brings the panel forward with its field focused. A panel not on screen starts
    /// empty and centered: what it held when it closed, and any answer still on its way,
    /// is dropped.
    func show() {
        guard let window else { return }
        if !window.isVisible {
            if let dropped = panel.cancel() { onDrop(dropped) }
            panel = OpenURLPanel()
            field.stringValue = ""
            render()
            window.center()
        }
        window.makeKeyAndOrderFront(nil)
        window.makeFirstResponder(field)
    }

    func answered(_ answer: PresentAnswer, for request: OpenURLPanel.Request, metab: String) -> PresentPlan? {
        let plan = panel.answered(answer, for: request, metab: metab)
        render()
        return plan
    }

    func setWaitingForRuntime(_ waiting: Bool, for request: OpenURLPanel.Request) -> Bool {
        guard panel.setWaitingForRuntime(waiting, for: request) else { return false }
        render()
        return true
    }

    func failed(_ reason: String, recovery: SetupRecoveryAction? = nil, for request: OpenURLPanel.Request) {
        panel.failed(reason, recovery: recovery, for: request)
        render()
    }

    func presented(for request: OpenURLPanel.Request) {
        if panel.presented(for: request) { window?.close() }
    }

    @objc private func openLink(_ sender: Any?) {
        let request = panel.open()
        // Open writes a GitHub URL typed without its scheme in full: the field shows it.
        if field.stringValue != panel.text { field.stringValue = panel.text }
        render()
        if let request { onOpen(request) }
    }

    @objc private func openRecovery(_ sender: Any?) {
        guard let recovery = panel.recovery else { return }
        onRecovery(recovery)
    }

    @objc private func cancelPanel(_ sender: Any?) {
        window?.close()
    }

    private func render() {
        field.isEnabled = panel.canEdit
        openButton.isEnabled = panel.canOpen
        let progress = panel.progress
        progressLabel.stringValue = progress ?? ""
        progressLabel.isHidden = progress == nil
        spinner.isHidden = progress == nil
        if progress != nil { spinner.startAnimation(nil) } else { spinner.stopAnimation(nil) }
        message.stringValue = panel.message ?? ""
        errorRow.isHidden = panel.message == nil
        if let recovery = panel.recovery, progress == nil {
            recoveryButton.title = recovery.buttonTitle
            recoveryButton.isHidden = false
        } else {
            recoveryButton.isHidden = true
        }
        fit()
    }

    /// Sizes the panel to its content, keeping its top edge where it is, so a message
    /// grows it downward.
    private func fit() {
        guard let window else { return }
        let size = NSSize(width: Self.width, height: content.fittingSize.height)
        var frame = window.frameRect(forContentRect: NSRect(origin: .zero, size: size))
        frame.origin = NSPoint(x: window.frame.minX, y: window.frame.maxY - frame.height)
        guard frame != window.frame else { return }
        window.setFrame(frame, display: window.isVisible)
    }

    // MARK: - NSTextFieldDelegate

    func controlTextDidChange(_ notification: Notification) {
        if let dropped = panel.edit(field.stringValue) { onDrop(dropped) }
        render()
    }

    /// Return opens and Escape cancels from inside the field, whatever the field editor
    /// would do with them.
    func control(_ control: NSControl, textView: NSTextView, doCommandBy selector: Selector) -> Bool {
        switch selector {
        case #selector(NSResponder.insertNewline(_:)):
            openLink(nil)
            return true
        case #selector(NSResponder.cancelOperation(_:)):
            cancelPanel(nil)
            return true
        default:
            return false
        }
    }

    // MARK: - NSWindowDelegate

    func windowWillClose(_ notification: Notification) {
        if let dropped = panel.cancel() { onDrop(dropped) }
        spinner.stopAnimation(nil)
    }
}
