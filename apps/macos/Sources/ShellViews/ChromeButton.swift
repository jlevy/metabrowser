import AppKit
import QuartzCore
import ShellCore

/// Drives a rounded, smoothly animated hover/press background plate on a `CALayer`,
/// resolving semantic Light/Dark system fills in a plain appearance so vibrant title bars
/// never distort dark-mode fills.
public final class ChromeHoverPlate {
    /// Fill mode for the hover plate.
    public enum FillStyle: Equatable, Sendable {
        /// Standard title-bar / chrome-bar hover fill (`.secondarySystemFill` hovered,
        /// `.systemFill` pressed) resolved in plain `.aqua` / `.darkAqua`.
        case standard
        /// Subtle translucent light lift overlay for accent-colored prominent push buttons.
        case prominentOverlay
    }

    public weak var layer: CALayer?
    public let fillStyle: FillStyle
    public var cornerRadius: CGFloat {
        didSet {
            guard cornerRadius != oldValue else { return }
            configureLayerGeometry()
        }
    }
    public private(set) var state: NativeChromeStyle.ControlState = .idle
    public private(set) var lastAnimationDuration: Double = 0
    public private(set) var targetColor: CGColor = NSColor.clear.cgColor

    public init(
        layer: CALayer? = nil,
        cornerRadius: CGFloat = NativeChromeStyle.cornerRadius,
        fillStyle: FillStyle = .standard
    ) {
        self.layer = layer
        self.cornerRadius = cornerRadius
        self.fillStyle = fillStyle
        configureLayerGeometry()
    }

    public func attach(to layer: CALayer?) {
        self.layer = layer
        configureLayerGeometry()
        applyCurrentColor(animated: false, duration: 0)
    }

    /// Resolves the system hover/press fill in the plain light or dark appearance: the
    /// title bar's own vibrant appearance gives opaque grays meant for a visual effect view
    /// to blend (its dark secondary fill measured gray 0.08 on macOS 26.5, darker than the
    /// title bar it would lighten).
    public static func fillColor(for appearance: NSAppearance, pressed: Bool) -> NSColor {
        let dark = appearance.bestMatch(from: [.aqua, .darkAqua]) == .darkAqua
        var resolved: NSColor = pressed ? .systemFill : .secondarySystemFill
        NSAppearance(named: dark ? .darkAqua : .aqua)?.performAsCurrentDrawingAppearance {
            let system: NSColor = pressed ? .systemFill : .secondarySystemFill
            resolved = NSColor(cgColor: system.cgColor) ?? system
        }
        return resolved
    }

    /// Subtle translucent white lift overlay for accent-colored prominent push buttons.
    public static func prominentOverlayColor(for appearance: NSAppearance, pressed: Bool) -> NSColor {
        let dark = appearance.bestMatch(from: [.aqua, .darkAqua]) == .darkAqua
        let alpha: CGFloat = switch (dark, pressed) {
        case (false, false): 0.10
        case (false, true): 0.16
        case (true, false): 0.12
        case (true, true): 0.18
        }
        return NSColor(srgbRed: 1, green: 1, blue: 1, alpha: alpha)
    }

    public func resolvedColor(for state: NativeChromeStyle.ControlState, appearance: NSAppearance) -> CGColor {
        let pressed = NativeChromeStyle.isPressedPlate(for: state)
        let base: NSColor = switch fillStyle {
        case .standard: Self.fillColor(for: appearance, pressed: pressed)
        case .prominentOverlay: Self.prominentOverlayColor(for: appearance, pressed: pressed)
        }
        // Keep the same RGB when fading to alpha 0 so Core Animation never interpolates
        // through dark black fringes in Dark Mode.
        return NativeChromeStyle.showsHoverPlate(for: state)
            ? base.cgColor
            : base.withAlphaComponent(0).cgColor
    }

    public func apply(
        state newState: NativeChromeStyle.ControlState,
        appearance: NSAppearance,
        animated: Bool = true,
        reduceMotion: Bool = NSWorkspace.shared.accessibilityDisplayShouldReduceMotion
    ) {
        let previous = state
        state = newState
        let duration = animated
            ? NativeChromeStyle.transitionDuration(from: previous, to: newState, reduceMotion: reduceMotion)
            : 0
        lastAnimationDuration = duration
        targetColor = resolvedColor(for: newState, appearance: appearance)
        configureLayerGeometry()
        applyCurrentColor(animated: duration > 0, duration: duration)
    }

    public func refreshAppearance(_ appearance: NSAppearance) {
        targetColor = resolvedColor(for: state, appearance: appearance)
        lastAnimationDuration = 0
        configureLayerGeometry()
        applyCurrentColor(animated: false, duration: 0)
    }

    private func configureLayerGeometry() {
        guard let layer else { return }
        CATransaction.begin()
        CATransaction.setDisableActions(true)
        layer.cornerRadius = cornerRadius
        layer.cornerCurve = .continuous
        CATransaction.commit()
    }

    private func applyCurrentColor(animated: Bool, duration: Double) {
        guard let layer else { return }
        let startColor = layer.presentation()?.backgroundColor ?? layer.backgroundColor ?? targetColor
        CATransaction.begin()
        CATransaction.setDisableActions(true)
        if !animated {
            layer.removeAnimation(forKey: "chromeHoverPlate")
        }
        layer.backgroundColor = targetColor
        CATransaction.commit()

        guard animated, duration > 0 else { return }
        let animation = CABasicAnimation(keyPath: "backgroundColor")
        animation.fromValue = startColor
        animation.toValue = targetColor
        animation.duration = duration
        animation.timingFunction = CAMediaTimingFunction(name: .easeOut)
        layer.add(animation, forKey: "chromeHoverPlate")
    }
}

/// Non-hit-testing layer-backed view hosting a `ChromeHoverPlate` for controls whose hover
/// surface is a sub-rect of their bounds (`TitleBarMarkButton`, `TitleBarTitleView`) or
/// an overlay over a prominent button bezel.
public final class ChromeHoverPlateView: NSView {
    public let plate: ChromeHoverPlate

    public init(
        cornerRadius: CGFloat = NativeChromeStyle.cornerRadius,
        fillStyle: ChromeHoverPlate.FillStyle = .standard
    ) {
        plate = ChromeHoverPlate(cornerRadius: cornerRadius, fillStyle: fillStyle)
        super.init(frame: .zero)
        wantsLayer = true
        setAccessibilityElement(false)
        plate.attach(to: layer)
    }

    @available(*, unavailable)
    public required init?(coder: NSCoder) { fatalError("unused") }

    override public func hitTest(_ point: NSPoint) -> NSView? { nil }

    public func setPlateFrame(_ rect: NSRect) {
        guard frame != rect else { return }
        CATransaction.begin()
        CATransaction.setDisableActions(true)
        frame = rect
        CATransaction.commit()
    }
}

/// Shared controller for `NSView`-based title-bar controls (`TitleBarMarkButton` and
/// `TitleBarTitleView`) whose interactive hover/cursor region is a sub-rect of the view's
/// bounds. Provides the exact same rounded corner radius, smooth ease-out transitions,
/// dynamic Light/Dark fill, and leak-free pointing-hand cursor contract as `ChromeButton`.
public final class ChromeHoverPlateController {
    public let plateView: ChromeHoverPlateView
    public var plate: ChromeHoverPlate { plateView.plate }
    private var trackingArea: NSTrackingArea?

    public init(
        in host: NSView,
        cornerRadius: CGFloat = NativeChromeStyle.cornerRadius,
        fillStyle: ChromeHoverPlate.FillStyle = .standard
    ) {
        plateView = ChromeHoverPlateView(cornerRadius: cornerRadius, fillStyle: fillStyle)
        if let first = host.subviews.first {
            host.addSubview(plateView, positioned: .below, relativeTo: first)
        } else {
            host.addSubview(plateView)
        }
    }

    public func setFrame(_ rect: NSRect) {
        plateView.setPlateFrame(rect)
    }

    public func apply(
        state: NativeChromeStyle.ControlState,
        appearance: NSAppearance,
        animated: Bool = true,
        reduceMotion: Bool = NSWorkspace.shared.accessibilityDisplayShouldReduceMotion
    ) {
        plate.apply(state: state, appearance: appearance, animated: animated, reduceMotion: reduceMotion)
    }

    public func refreshAppearance(_ appearance: NSAppearance) {
        plate.refreshAppearance(appearance)
    }

    public func updateTrackingArea(in host: NSView, rect: NSRect, interactive: Bool) {
        if let trackingArea {
            host.removeTrackingArea(trackingArea)
            self.trackingArea = nil
        }
        guard interactive, !rect.isEmpty else { return }
        let area = NSTrackingArea(
            rect: rect,
            options: [.mouseEnteredAndExited, .cursorUpdate, .activeInKeyWindow],
            owner: host,
            userInfo: nil)
        host.addTrackingArea(area)
        trackingArea = area
    }

    public func addCursorRect(in host: NSView, rect: NSRect, interactive: Bool) {
        guard NativeChromeStyle.showsPointingHandCursor(enabled: interactive), !rect.isEmpty else { return }
        host.addCursorRect(rect, cursor: .pointingHand)
    }

    public func updateCursor(interactive: Bool) {
        if NativeChromeStyle.showsPointingHandCursor(enabled: interactive) {
            NSCursor.pointingHand.set()
        } else {
            NSCursor.arrow.set()
        }
    }
}

/// Shared base class for frameless interactive bar buttons across the title bar
/// (`NavigationArrow`, `NavigationIconButton`, `NavigationURLButton`), `WebPane` header,
/// and `FindBar` step arrows.
///
/// Guarantees by construction:
/// - Unified rounded hover/press plate (`NativeChromeStyle.cornerRadius`, continuous curve)
/// - Smooth ease-out hover & press transitions respecting `accessibilityDisplayShouldReduceMotion`
/// - Dynamic Light & Dark fill adaptation in plain appearance
/// - `NSCursor.pointingHand` on hover when enabled, standard arrow cursor when disabled
///   (`resetCursorRects()` + `.cursorUpdate` + cursor-rect invalidation on `isEnabled`)
/// - Zero hover plate when disabled, and automatic hover cleanup on window/app deactivation
open class ChromeButton: NSButton {
    public let hoverPlate: ChromeHoverPlate
    private var trackingArea: NSTrackingArea?
    private var deactivationObservers: [NSObjectProtocol] = []

    /// Extra padding applied to `intrinsicContentSize` for auto-sized bar buttons (such as
    /// `WebPane`'s text header buttons).
    public var contentPadding = NSEdgeInsets() {
        didSet { invalidateIntrinsicContentSize() }
    }

    /// Optional minimum intrinsic size for icon-only bar buttons laid out by stack views.
    public var minimumIntrinsicSize = NSSize.zero {
        didSet { invalidateIntrinsicContentSize() }
    }

    public private(set) var isHovered = false {
        didSet {
            guard isHovered != oldValue else { return }
            syncChromeState(animated: true)
        }
    }

    /// Set true while a button-anchored menu (such as Back/Forward history) is open so the
    /// plate remains lit and clears cleanly as soon as the menu dismisses.
    public var isMenuOpen = false {
        didSet {
            guard isMenuOpen != oldValue else { return }
            if isMenuOpen {
                isHovered = false
            } else {
                refreshHoverFromPointer()
            }
            syncChromeState(animated: true)
        }
    }

    override open var isEnabled: Bool {
        didSet {
            if !isEnabled {
                isHovered = false
                isMenuOpen = false
            }
            if isEnabled != oldValue {
                window?.invalidateCursorRects(for: self)
            }
            syncChromeState(animated: true)
        }
    }

    public var chromeControlState: NativeChromeStyle.ControlState {
        NativeChromeStyle.controlState(
            enabled: isEnabled,
            hovered: isHovered,
            pressed: isHighlighted,
            menuOpen: isMenuOpen)
    }

    public var showsPointingHandCursor: Bool {
        NativeChromeStyle.showsPointingHandCursor(enabled: isEnabled)
    }

    public static func inkColor(for state: NativeChromeStyle.ControlState) -> NSColor {
        switch NativeChromeStyle.inkRole(for: state) {
        case .disabled: .tertiaryLabelColor
        case .resting: .secondaryLabelColor
        case .active: .labelColor
        }
    }

    public override init(frame frameRect: NSRect) {
        hoverPlate = ChromeHoverPlate(cornerRadius: NativeChromeStyle.cornerRadius, fillStyle: .standard)
        super.init(frame: frameRect)
        isBordered = false
        setButtonType(.momentaryChange)
        wantsLayer = true
        hoverPlate.attach(to: layer)
        syncChromeState(animated: false)
    }

    @available(*, unavailable)
    public required init?(coder: NSCoder) { fatalError("unused") }

    override open var intrinsicContentSize: NSSize {
        let base = super.intrinsicContentSize
        let width = max(
            minimumIntrinsicSize.width,
            base.width == NSView.noIntrinsicMetric
                ? NSView.noIntrinsicMetric
                : ceil(base.width) + contentPadding.left + contentPadding.right)
        let height = max(
            minimumIntrinsicSize.height,
            base.height == NSView.noIntrinsicMetric
                ? NSView.noIntrinsicMetric
                : ceil(base.height) + contentPadding.top + contentPadding.bottom)
        return NSSize(width: width, height: height)
    }

    override open func resetCursorRects() {
        super.resetCursorRects()
        if showsPointingHandCursor {
            addCursorRect(bounds, cursor: .pointingHand)
        }
    }

    override open func updateTrackingAreas() {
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

    override open func mouseEntered(with event: NSEvent) {
        guard isEnabled else { return }
        isHovered = true
    }

    override open func mouseExited(with event: NSEvent) {
        isHovered = false
    }

    override open func cursorUpdate(with event: NSEvent) {
        if showsPointingHandCursor {
            NSCursor.pointingHand.set()
        } else {
            NSCursor.arrow.set()
        }
    }

    override open func highlight(_ flag: Bool) {
        super.highlight(flag)
        if !flag {
            refreshHoverFromPointer()
        }
        syncChromeState(animated: true)
    }

    override open func viewDidChangeEffectiveAppearance() {
        super.viewDidChangeEffectiveAppearance()
        hoverPlate.refreshAppearance(effectiveAppearance)
        updateChromeAppearance(state: chromeControlState)
    }

    override open func viewWillMove(toWindow newWindow: NSWindow?) {
        super.viewWillMove(toWindow: newWindow)
        let center = NotificationCenter.default
        for token in deactivationObservers {
            center.removeObserver(token)
        }
        deactivationObservers.removeAll(keepingCapacity: true)
        isHovered = false
    }

    override open func viewDidMoveToWindow() {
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
        window.invalidateCursorRects(for: self)
    }

    /// Clears hover state (for example before presenting a contextual or history menu).
    public func clearHover() {
        isHovered = false
    }

    /// Re-evaluates foreground ink and hover plate for the current state.
    public func syncChromeState(animated: Bool) {
        let state = chromeControlState
        hoverPlate.attach(to: layer)
        hoverPlate.apply(state: state, appearance: effectiveAppearance, animated: animated)
        updateChromeAppearance(state: state)
    }

    /// Subclasses override to apply ink colors to child views or custom tint states.
    open func updateChromeAppearance(state: NativeChromeStyle.ControlState) {
        let ink = Self.inkColor(for: state)
        contentTintColor = ink
        if !title.isEmpty, imagePosition != .imageOnly {
            let buttonFont = font ?? .systemFont(ofSize: NSFont.systemFontSize(for: controlSize))
            attributedTitle = NSAttributedString(
                string: title,
                attributes: [.font: buttonFont, .foregroundColor: ink])
        }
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

/// Shared base class for native macOS push buttons (`.push` / `.rounded`) across Settings,
/// Setup, Updates, Doctor, Welcome, Status, FindBar, Open URL, and WebPane overlays.
///
/// Preserves the authentic macOS bezel while guaranteeing uniform pointing-hand cursor
/// behavior (gated on `isEnabled` with automatic cursor-rect invalidation) and smooth,
/// reduced-motion-aware hover/press transitions across Light and Dark modes.
open class ChromePushButton: NSButton {
    public let hoverPlate: ChromeHoverPlate
    private let prominentOverlayView: ChromeHoverPlateView
    private var trackingArea: NSTrackingArea?
    private var deactivationObservers: [NSObjectProtocol] = []

    public private(set) var isHovered = false {
        didSet {
            guard isHovered != oldValue else { return }
            syncHoverAppearance(animated: true)
        }
    }

    override open var isEnabled: Bool {
        didSet {
            if !isEnabled { isHovered = false }
            if isEnabled != oldValue {
                window?.invalidateCursorRects(for: self)
            }
            syncHoverAppearance(animated: true)
        }
    }

    override open var controlSize: NSControl.ControlSize {
        didSet { updatePlateCornerRadius() }
    }

    override open var bezelColor: NSColor? {
        didSet { syncHoverAppearance(animated: false) }
    }

    public var chromeControlState: NativeChromeStyle.ControlState {
        NativeChromeStyle.controlState(enabled: isEnabled, hovered: isHovered, pressed: isHighlighted)
    }

    public var showsPointingHandCursor: Bool {
        NativeChromeStyle.showsPointingHandCursor(enabled: isEnabled)
    }

    public override init(frame frameRect: NSRect) {
        hoverPlate = ChromeHoverPlate(cornerRadius: NativeChromeStyle.cornerRadius, fillStyle: .standard)
        prominentOverlayView = ChromeHoverPlateView(
            cornerRadius: NativeChromeStyle.cornerRadius, fillStyle: .prominentOverlay)
        super.init(frame: frameRect)
        wantsLayer = true
        hoverPlate.attach(to: layer)
        addSubview(prominentOverlayView)
        updatePlateCornerRadius()
        syncHoverAppearance(animated: false)
    }

    public convenience init(title: String, target: AnyObject?, action: Selector?) {
        self.init(frame: .zero)
        self.title = title
        self.target = target
        self.action = action
        bezelStyle = .push
    }

    @available(*, unavailable)
    public required init?(coder: NSCoder) { fatalError("unused") }

    override open func layout() {
        super.layout()
        prominentOverlayView.setPlateFrame(alignmentRect(forFrame: bounds))
    }

    override open func resetCursorRects() {
        super.resetCursorRects()
        if showsPointingHandCursor {
            addCursorRect(bounds, cursor: .pointingHand)
        }
    }

    override open func updateTrackingAreas() {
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

    override open func mouseEntered(with event: NSEvent) {
        guard isEnabled else { return }
        isHovered = true
    }

    override open func mouseExited(with event: NSEvent) {
        isHovered = false
    }

    override open func cursorUpdate(with event: NSEvent) {
        if showsPointingHandCursor {
            NSCursor.pointingHand.set()
        } else {
            NSCursor.arrow.set()
        }
    }

    override open func highlight(_ flag: Bool) {
        super.highlight(flag)
        if !flag {
            if let window, window.isKeyWindow, isEnabled {
                let local = convert(window.mouseLocationOutsideOfEventStream, from: nil)
                isHovered = bounds.contains(local)
            } else {
                isHovered = false
            }
        }
        syncHoverAppearance(animated: true)
    }

    override open func viewDidChangeEffectiveAppearance() {
        super.viewDidChangeEffectiveAppearance()
        hoverPlate.refreshAppearance(effectiveAppearance)
        prominentOverlayView.plate.refreshAppearance(effectiveAppearance)
    }

    override open func viewWillMove(toWindow newWindow: NSWindow?) {
        super.viewWillMove(toWindow: newWindow)
        let center = NotificationCenter.default
        for token in deactivationObservers {
            center.removeObserver(token)
        }
        deactivationObservers.removeAll(keepingCapacity: true)
        isHovered = false
    }

    override open func viewDidMoveToWindow() {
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
        window.invalidateCursorRects(for: self)
    }

    private func updatePlateCornerRadius() {
        let radius = controlSize == .small
            ? NativeChromeStyle.smallControlCornerRadius
            : NativeChromeStyle.cornerRadius
        hoverPlate.cornerRadius = radius
        prominentOverlayView.plate.cornerRadius = radius
    }

    private func syncHoverAppearance(animated: Bool) {
        let state = chromeControlState
        let isProminent = bezelColor != nil
        hoverPlate.attach(to: layer)
        hoverPlate.apply(
            state: isProminent ? .idle : state,
            appearance: effectiveAppearance,
            animated: animated)
        prominentOverlayView.plate.apply(
            state: isProminent ? state : .idle,
            appearance: effectiveAppearance,
            animated: animated)
    }
}
