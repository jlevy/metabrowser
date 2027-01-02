import AppKit
import QuartzCore
import ShellCore

/// Drives a rounded, smoothly animated hover/press background plate on a `CALayer`,
/// resolving semantic Light/Dark/High-Contrast system fills in a plain appearance so
/// vibrant title bars never distort dark-mode fills.
public final class ChromeHoverPlate {
    /// Fill mode for the hover plate.
    public enum FillStyle: Equatable, Sendable {
        /// Standard title-bar / chrome-bar hover fill (`.secondarySystemFill` hovered,
        /// `.systemFill` pressed) resolved in plain Light/Dark/High-Contrast appearance.
        case standard
        /// Subtle translucent light lift overlay for accent-colored prominent push buttons.
        case prominentOverlay
    }

    public weak var layer: CALayer?
    public var fillStyle: FillStyle
    public var cornerRadius: CGFloat {
        didSet {
            guard cornerRadius != oldValue else { return }
            configureLayerGeometry()
        }
    }
    /// Optional test override for Reduce Motion so animation tests stay deterministic
    /// regardless of host macOS accessibility settings.
    public var reduceMotionOverride: Bool?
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

    /// Attaches to `layer`. Re-attaching the already-attached layer is a no-op so in-flight
    /// Core Animations and `layer.presentation()` stay intact for mid-flight reversals.
    public func attach(to layer: CALayer?) {
        guard self.layer !== layer else { return }
        self.layer = layer
        configureLayerGeometry()
        applyCurrentColor(animated: false, duration: 0)
    }

    /// Resolves the system hover/press fill in the plain light, dark, or high-contrast
    /// appearance: the title bar's own vibrant appearance gives opaque grays meant for a
    /// visual effect view to blend (its dark secondary fill measured gray 0.08 on macOS
    /// 26.5, darker than the title bar it would lighten).
    public static func fillColor(for appearance: NSAppearance, pressed: Bool) -> NSColor {
        let matched = appearance.bestMatch(from: [
            .aqua,
            .darkAqua,
            .accessibilityHighContrastAqua,
            .accessibilityHighContrastDarkAqua,
        ]) ?? .aqua
        var resolved: NSColor = pressed ? .systemFill : .secondarySystemFill
        NSAppearance(named: matched)?.performAsCurrentDrawingAppearance {
            let system: NSColor = pressed ? .systemFill : .secondarySystemFill
            resolved = NSColor(cgColor: system.cgColor) ?? system
        }
        return resolved
    }

    /// Subtle translucent white lift overlay for accent-colored prominent push buttons.
    public static func prominentOverlayColor(for appearance: NSAppearance, pressed: Bool) -> NSColor {
        let matched = appearance.bestMatch(from: [
            .aqua,
            .darkAqua,
            .accessibilityHighContrastAqua,
            .accessibilityHighContrastDarkAqua,
        ]) ?? .aqua
        let dark = matched == .darkAqua || matched == .accessibilityHighContrastDarkAqua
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
        reduceMotion: Bool? = nil
    ) {
        let newColor = resolvedColor(for: newState, appearance: appearance)
        if animated, state == newState, targetColor == newColor {
            return
        }
        let previous = state
        state = newState
        let effectiveReduceMotion = reduceMotion
            ?? reduceMotionOverride
            ?? NSWorkspace.shared.accessibilityDisplayShouldReduceMotion
        let duration = animated
            ? NativeChromeStyle.transitionDuration(from: previous, to: newState, reduceMotion: effectiveReduceMotion)
            : 0
        lastAnimationDuration = duration
        targetColor = newColor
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
/// surface is a sub-rect of their bounds (`TitleBarMarkButton`, `TitleBarTitleView`,
/// `ChromePushButton`).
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
/// dynamic Light/Dark/High-Contrast fill, and leak-free pointing-hand cursor contract as
/// `ChromeButton`.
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
        reduceMotion: Bool? = nil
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
/// - Dynamic Light, Dark, and High-Contrast fill adaptation in plain appearance
/// - `NSCursor.pointingHand` on hover when enabled, standard arrow cursor when disabled
///   (`resetCursorRects()` + `.cursorUpdate` + cursor-rect invalidation on `isEnabled`)
/// - Zero hover plate when disabled, and automatic hover cleanup on hide / window / app deactivation
/// - Refuses keyboard first responder (`refusesFirstResponder = true`, `focusRingType = .none`)
///   so clicking title-bar or header chrome never steals focus from the active page or search
///   field and never draws a narrow focus ring around an icon
open class ChromeButton: NSButton {
    public let hoverPlate: ChromeHoverPlate
    private var trackingArea: NSTrackingArea?
    private var isUpdatingChromeAppearance = false

    /// Extra padding applied to `intrinsicContentSize` for auto-sized bar buttons (such as
    /// `WebPane`'s text header buttons).
    public var contentPadding = NSEdgeInsets() {
        didSet { invalidateIntrinsicContentSize() }
    }

    /// Optional minimum intrinsic size for icon-only bar buttons laid out by stack views.
    public var minimumIntrinsicSize = NSSize.zero {
        didSet { invalidateIntrinsicContentSize() }
    }

    override open var title: String {
        didSet {
            guard title != oldValue, !isUpdatingChromeAppearance else { return }
            updateChromeAppearance(state: chromeControlState)
        }
    }

    override open var font: NSFont? {
        didSet {
            guard font != oldValue, !isUpdatingChromeAppearance else { return }
            updateChromeAppearance(state: chromeControlState)
        }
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
                if isHighlighted { super.highlight(false) }
                isHovered = false
                isMenuOpen = false
            } else if !oldValue {
                refreshHoverFromPointer()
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
        (cell as? NSButtonCell)?.highlightsBy = []
        refusesFirstResponder = true
        focusRingType = .none
        wantsLayer = true
        hoverPlate.attach(to: layer)
        syncChromeState(animated: false)
    }

    @available(*, unavailable)
    public required init?(coder: NSCoder) { fatalError("unused") }

    override open var acceptsFirstResponder: Bool {
        !refusesFirstResponder && super.acceptsFirstResponder
    }

    override open func becomeFirstResponder() -> Bool {
        guard !refusesFirstResponder else { return false }
        return super.becomeFirstResponder()
    }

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

    override open func viewDidHide() {
        super.viewDidHide()
        isHovered = false
        window?.invalidateCursorRects(for: self)
    }

    override open func viewDidChangeEffectiveAppearance() {
        super.viewDidChangeEffectiveAppearance()
        hoverPlate.refreshAppearance(effectiveAppearance)
        updateChromeAppearance(state: chromeControlState)
    }

    @objc private func handleDeactivation(_ notification: Notification) {
        isHovered = false
    }

    override open func viewWillMove(toWindow newWindow: NSWindow?) {
        super.viewWillMove(toWindow: newWindow)
        NotificationCenter.default.removeObserver(self)
        isHovered = false
    }

    override open func viewDidMoveToWindow() {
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
        isUpdatingChromeAppearance = true
        defer { isUpdatingChromeAppearance = false }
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
/// Preserves the authentic macOS bezel while hosting its hover plate strictly within
/// `alignmentRect(forFrame: bounds)` (never painting onto `NSButton.layer` shadow margins),
/// guaranteeing uniform pointing-hand cursor behavior (gated on `isEnabled` with automatic
/// cursor-rect invalidation) and smooth, reduced-motion-aware hover/press transitions
/// across Light, Dark, and High-Contrast modes.
open class ChromePushButton: NSButton {
    public let hoverPlateView: ChromeHoverPlateView
    public var hoverPlate: ChromeHoverPlate { hoverPlateView.plate }
    private var trackingArea: NSTrackingArea?

    /// Prominent buttons (explicit `bezelColor` or default `\r` key equivalent) receive a
    /// subtle white lift overlay instead of a dark-ink fill over their accent bezel.
    public var isProminent: Bool { bezelColor != nil || keyEquivalent == "\r" }

    public private(set) var isHovered = false {
        didSet {
            guard isHovered != oldValue else { return }
            syncHoverAppearance(animated: true)
        }
    }

    override open var isEnabled: Bool {
        didSet {
            if !isEnabled {
                if isHighlighted { super.highlight(false) }
                isHovered = false
            } else if !oldValue {
                refreshHoverFromPointer()
            }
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

    override open var keyEquivalent: String {
        didSet { syncHoverAppearance(animated: false) }
    }

    public var chromeControlState: NativeChromeStyle.ControlState {
        NativeChromeStyle.controlState(enabled: isEnabled, hovered: isHovered, pressed: isHighlighted)
    }

    public var showsPointingHandCursor: Bool {
        NativeChromeStyle.showsPointingHandCursor(enabled: isEnabled)
    }

    public override init(frame frameRect: NSRect) {
        hoverPlateView = ChromeHoverPlateView(
            cornerRadius: NativeChromeStyle.cornerRadius, fillStyle: .standard)
        super.init(frame: frameRect)
        addSubview(hoverPlateView)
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
        hoverPlateView.setPlateFrame(alignmentRect(forFrame: bounds))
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
        syncHoverAppearance(animated: true)
    }

    override open func viewDidHide() {
        super.viewDidHide()
        isHovered = false
        window?.invalidateCursorRects(for: self)
    }

    override open func viewDidChangeEffectiveAppearance() {
        super.viewDidChangeEffectiveAppearance()
        hoverPlate.refreshAppearance(effectiveAppearance)
    }

    @objc private func handleDeactivation(_ notification: Notification) {
        isHovered = false
    }

    override open func viewWillMove(toWindow newWindow: NSWindow?) {
        super.viewWillMove(toWindow: newWindow)
        NotificationCenter.default.removeObserver(self)
        isHovered = false
    }

    override open func viewDidMoveToWindow() {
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

    private func updatePlateCornerRadius() {
        hoverPlate.cornerRadius = controlSize == .small
            ? NativeChromeStyle.smallControlCornerRadius
            : NativeChromeStyle.cornerRadius
    }

    private func syncHoverAppearance(animated: Bool) {
        hoverPlate.fillStyle = isProminent ? .prominentOverlay : .standard
        hoverPlate.apply(
            state: chromeControlState,
            appearance: effectiveAppearance,
            animated: animated)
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
