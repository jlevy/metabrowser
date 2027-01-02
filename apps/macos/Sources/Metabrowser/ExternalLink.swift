import AppKit
import QuartzCore
import ShellCore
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
    @Environment(\.isEnabled) private var isEnabled
    let title: String
    let destination: URL
    var font: NSFont = SettingsTypography.bodyNSFont

    init(_ title: String, destination: URL, font: NSFont = SettingsTypography.bodyNSFont) {
        self.title = title
        self.destination = destination
        self.font = font
    }

    func makeNSView(context: Context) -> ExternalLinkButton {
        let button = ExternalLinkButton(title: title, destination: destination, font: font)
        button.isEnabled = isEnabled
        return button
    }

    func updateNSView(_ button: ExternalLinkButton, context: Context) {
        button.isEnabled = isEnabled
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
    private var lastState: NativeChromeStyle.ControlState = .idle
    /// Optional test override for Reduce Motion so animation tests stay deterministic.
    var reduceMotionOverride: Bool?
    /// Destination opener; tests override this to verify clicks without launching a browser.
    var openURL: (URL) -> Void = { NSWorkspace.shared.open($0) }

    private(set) var isHovered = false {
        didSet {
            guard isHovered != oldValue else { return }
            renderAppearance(animated: true)
        }
    }

    override var isEnabled: Bool {
        didSet {
            if !isEnabled {
                isHovered = false
            } else if !oldValue {
                refreshHoverFromPointer()
            }
            if isEnabled != oldValue {
                window?.invalidateCursorRects(for: self)
            }
            renderAppearance(animated: true)
        }
    }

    var chromeControlState: NativeChromeStyle.ControlState {
        NativeChromeStyle.controlState(enabled: isEnabled, hovered: isHovered, pressed: isHighlighted)
    }

    var showsPointingHandCursor: Bool {
        NativeChromeStyle.showsPointingHandCursor(enabled: isEnabled)
    }

    init(title: String, destination: URL, font: NSFont) {
        linkTitle = title
        self.destination = destination
        linkFont = font
        super.init(frame: .zero)
        wantsLayer = true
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
        renderAppearance(animated: false)
        invalidateIntrinsicContentSize()
    }

    func setHovered(_ hovered: Bool) {
        isHovered = isEnabled && hovered
    }

    @objc private func openDestination(_ sender: Any?) {
        openURL(destination)
    }

    private func renderAppearance(animated: Bool) {
        let state = chromeControlState
        let previous = lastState
        lastState = state

        let ink: NSColor = state == .disabled ? .tertiaryLabelColor : .linkColor
        contentTintColor = ink
        let underline = NativeChromeStyle.showsHoverPlate(for: state) ? NSUnderlineStyle.single.rawValue : 0
        attributedTitle = NSAttributedString(string: linkTitle, attributes: [
            .font: linkFont,
            .foregroundColor: ink,
            .underlineStyle: underline,
        ])

        let targetOpacity: Float = state == .pressed ? 0.76 : 1.0
        guard let layer else { return }
        if animated, previous == state, targetOpacity == layer.opacity {
            return
        }
        let reduceMotion = reduceMotionOverride ?? NSWorkspace.shared.accessibilityDisplayShouldReduceMotion
        let duration = animated
            ? NativeChromeStyle.transitionDuration(from: previous, to: state, reduceMotion: reduceMotion)
            : 0
        let startOpacity = layer.presentation()?.opacity ?? layer.opacity
        CATransaction.begin()
        CATransaction.setDisableActions(true)
        if duration == 0 { layer.removeAnimation(forKey: "externalLinkOpacity") }
        layer.opacity = targetOpacity
        CATransaction.commit()
        if duration > 0, startOpacity != targetOpacity {
            let animation = CABasicAnimation(keyPath: "opacity")
            animation.fromValue = startOpacity
            animation.toValue = targetOpacity
            animation.duration = duration
            animation.timingFunction = CAMediaTimingFunction(name: .easeOut)
            layer.add(animation, forKey: "externalLinkOpacity")
        }
    }

    override func resetCursorRects() {
        super.resetCursorRects()
        if showsPointingHandCursor {
            addCursorRect(bounds, cursor: .pointingHand)
        }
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
        guard isEnabled else { return }
        isHovered = true
    }

    override func mouseExited(with event: NSEvent) {
        isHovered = false
    }

    override func cursorUpdate(with event: NSEvent) {
        if showsPointingHandCursor {
            NSCursor.pointingHand.set()
        } else {
            NSCursor.arrow.set()
        }
    }

    override func highlight(_ flag: Bool) {
        super.highlight(flag)
        if !flag {
            refreshHoverFromPointer()
        }
        renderAppearance(animated: true)
    }

    override func viewDidHide() {
        super.viewDidHide()
        isHovered = false
        window?.invalidateCursorRects(for: self)
    }

    override func viewDidChangeEffectiveAppearance() {
        super.viewDidChangeEffectiveAppearance()
        renderAppearance(animated: false)
    }

    @objc private func handleDeactivation(_ notification: Notification) {
        isHovered = false
    }

    override func viewWillMove(toWindow newWindow: NSWindow?) {
        super.viewWillMove(toWindow: newWindow)
        NotificationCenter.default.removeObserver(self)
        isHovered = false
    }

    override func viewDidMoveToWindow() {
        super.viewDidMoveToWindow()
        guard let window else { return }
        let center = NotificationCenter.default
        center.addObserver(
            self, selector: #selector(handleDeactivation(_:)), name: NSWindow.didResignKeyNotification, object: window)
        center.addObserver(
            self, selector: #selector(handleDeactivation(_:)),
            name: NSApplication.didResignActiveNotification, object: NSApp)
        window.invalidateCursorRects(for: self)
    }

    private func refreshHoverFromPointer() {
        if let window, window.isKeyWindow, isEnabled {
            let local = convert(window.mouseLocationOutsideOfEventStream, from: nil)
            isHovered = bounds.contains(local)
        } else {
            isHovered = false
        }
    }
}
