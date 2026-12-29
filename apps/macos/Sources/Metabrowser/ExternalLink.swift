import AppKit
import SwiftUI

/// External browser link for native SwiftUI surfaces: system link color, trailing
/// `arrow.up.right` icon, hover underline, native pointing-hand cursor, destination URL
/// tooltip, and keyboard focus (`docs/design-system.md`, "Native macOS App").
///
/// Backed by an AppKit `NSButton` (`ExternalLinkButton`, as `PathText` wraps
/// `NSTextField`) because SwiftUI's stock `Link` on macOS omits hover underline,
/// pointing-hand cursor, outward-arrow indicator, and reliable tooltips inside scrolled
/// selectable panes.
struct ExternalLink: NSViewRepresentable {
    let title: String
    let destination: URL
    var font: NSFont = SettingsTypography.smallNSFont

    init(_ title: String, destination: URL, font: NSFont = SettingsTypography.smallNSFont) {
        self.title = title
        self.destination = destination
        self.font = font
    }

    func makeNSView(context: Context) -> ExternalLinkButton {
        ExternalLinkButton(title: title, destination: destination, font: font)
    }

    func updateNSView(_ button: ExternalLinkButton, context: Context) {
        button.configure(title: title, destination: destination, font: font)
    }

    func sizeThatFits(_ proposal: ProposedViewSize, nsView button: ExternalLinkButton, context: Context) -> CGSize? {
        button.intrinsicContentSize
    }
}

/// Borderless native AppKit external-link button with trailing `arrow.up.right` glyph,
/// pointing-hand cursor, hover underline, and link accessibility semantics.
final class ExternalLinkButton: NSButton {
    private(set) var linkTitle: String
    private(set) var destination: URL
    private var linkFont: NSFont
    private var trackingArea: NSTrackingArea?
    private var deactivationObservers: [NSObjectProtocol] = []
    /// Destination opener; tests override this to verify clicks without launching a browser.
    var openURL: (URL) -> Void = { NSWorkspace.shared.open($0) }

    private(set) var isHovered = false {
        didSet {
            guard isHovered != oldValue else { return }
            renderAppearance()
        }
    }

    init(title: String, destination: URL, font: NSFont) {
        linkTitle = title
        self.destination = destination
        linkFont = font
        super.init(frame: .zero)
        isBordered = false
        setButtonType(.momentaryChange)
        imagePosition = .imageTrailing
        imageHugsTitle = true
        setContentHuggingPriority(.required, for: .horizontal)
        setContentHuggingPriority(.required, for: .vertical)
        setContentCompressionResistancePriority(.required, for: .vertical)
        target = self
        action = #selector(openDestination(_:))
        setAccessibilityRole(.link)
        configure(title: title, destination: destination, font: font)
    }

    @available(*, unavailable)
    required init?(coder: NSCoder) { fatalError("unused") }

    func configure(title: String, destination: URL, font: NSFont) {
        linkTitle = title
        self.destination = destination
        linkFont = font
        image = NSImage(systemSymbolName: "arrow.up.right", accessibilityDescription: nil)?
            .withSymbolConfiguration(.init(pointSize: font.pointSize * 0.85, weight: .medium))
        toolTip = destination.absoluteString
        setAccessibilityTitle(title)
        setAccessibilityLabel(title)
        setAccessibilityHelp(destination.absoluteString)
        renderAppearance()
        invalidateIntrinsicContentSize()
    }

    func setHovered(_ hovered: Bool) {
        isHovered = hovered
    }

    @objc private func openDestination(_ sender: Any?) {
        openURL(destination)
    }

    private func renderAppearance() {
        let ink = NSColor.linkColor
        contentTintColor = ink
        let underline = (isHovered || isHighlighted) ? NSUnderlineStyle.single.rawValue : 0
        attributedTitle = NSAttributedString(string: linkTitle, attributes: [
            .font: linkFont,
            .foregroundColor: ink,
            .underlineStyle: underline,
        ])
    }

    override func resetCursorRects() {
        super.resetCursorRects()
        addCursorRect(bounds, cursor: .pointingHand)
    }

    override func updateTrackingAreas() {
        super.updateTrackingAreas()
        if let trackingArea { removeTrackingArea(trackingArea) }
        let area = NSTrackingArea(
            rect: bounds,
            options: [.mouseEnteredAndExited, .cursorUpdate, .activeInKeyWindow, .inVisibleRect],
            owner: self,
            userInfo: nil)
        addTrackingArea(area)
        trackingArea = area
    }

    override func mouseEntered(with event: NSEvent) {
        isHovered = true
    }

    override func mouseExited(with event: NSEvent) {
        isHovered = false
    }

    override func cursorUpdate(with event: NSEvent) {
        NSCursor.pointingHand.set()
    }

    override func highlight(_ flag: Bool) {
        super.highlight(flag)
        if !flag {
            if let window {
                let local = convert(window.mouseLocationOutsideOfEventStream, from: nil)
                isHovered = bounds.contains(local)
            } else {
                isHovered = false
            }
        }
        renderAppearance()
    }

    override func viewDidChangeEffectiveAppearance() {
        super.viewDidChangeEffectiveAppearance()
        renderAppearance()
    }

    override func viewWillMove(toWindow newWindow: NSWindow?) {
        super.viewWillMove(toWindow: newWindow)
        let center = NotificationCenter.default
        for token in deactivationObservers {
            center.removeObserver(token)
        }
        deactivationObservers.removeAll(keepingCapacity: true)
        isHovered = false
    }

    override func viewDidMoveToWindow() {
        super.viewDidMoveToWindow()
        guard let window else { return }
        let center = NotificationCenter.default
        let clearHover: @Sendable (Notification) -> Void = { [weak self] _ in
            MainActor.assumeIsolated { self?.isHovered = false }
        }
        deactivationObservers = [
            center.addObserver(
                forName: NSWindow.didResignKeyNotification, object: window, queue: .main, using: clearHover),
            center.addObserver(
                forName: NSApplication.didResignActiveNotification, object: NSApp, queue: .main, using: clearHover),
        ]
    }
}
