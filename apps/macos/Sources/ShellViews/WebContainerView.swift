import AppKit
import ShellCore
import WebKit

/// A window's content: the web view, the status view that covers it until the page
/// commits, and the slot above the page for the find bar (`FindBar`), which keeps the
/// shape of an `NSTextFinderBarContainer`.
public final class WebContainerView: NSView, NSTextFinderBarContainer {
    public private(set) var webView: WKWebView
    private let statusView: NSView
    public let swipeIndicator = SwipeIndicatorView()

    public init(webView: WKWebView, statusView: NSView) {
        self.webView = webView
        self.statusView = statusView
        super.init(frame: .zero)
        addSubview(webView)
        addSubview(swipeIndicator)
        addSubview(statusView)
        webView.isHidden = true
    }

    @available(*, unavailable)
    public required init?(coder: NSCoder) { fatalError("unused") }

    public var showsStatus = true {
        didSet {
            webView.isHidden = showsStatus
            statusView.isHidden = !showsStatus
            if showsStatus {
                (webView as? DropAwareWebView)?.cancelSwipeNavigation()
                swipeIndicator.update(nil, in: webView.frame)
            }
            needsLayout = true
        }
    }

    /// Unhides the web view behind the opaque `statusView` once a navigation has committed
    /// so WebKit reports `document.visibilityState === "visible"` and runs
    /// `requestAnimationFrame`, layout, and paint while `statusView` stays on top until
    /// `metabrowser:first-view-settled` lifts it (`showsStatus = false`).
    public func prepareWebViewForReveal() {
        guard showsStatus else { return }
        webView.isHidden = false
        statusView.isHidden = false
        needsLayout = true
    }

    /// Swaps in the web view of a page that gave up its last one, hidden like the old one would be.
    public func replaceWebView(_ replacement: WKWebView) {
        webView.removeFromSuperview()
        webView = replacement
        addSubview(replacement, positioned: .below, relativeTo: swipeIndicator)
        replacement.isHidden = showsStatus
        swipeIndicator.update(nil, in: webView.frame)
        needsLayout = true
    }

    public func setSwipeIndicator(_ state: SwipeIndicatorState?) {
        swipeIndicator.update(state, in: webView.frame)
    }

    public var findBarView: NSView? {
        didSet {
            oldValue?.removeFromSuperview()
            needsLayout = true
        }
    }

    // Insert the bar here, not in findBarView's setter: when the bar was already in the
    // view tree, NSTextFinder never set isFindBarVisible (measured on macOS 26.5).
    public var isFindBarVisible = false {
        didSet {
            if isFindBarVisible, let findBarView, findBarView.superview == nil {
                addSubview(findBarView)
            } else if !isFindBarVisible {
                findBarView?.removeFromSuperview()
            }
            needsLayout = true
        }
    }

    public func findBarViewDidChangeHeight() { needsLayout = true }
    public func contentView() -> NSView? { webView }

    public override func layout() {
        super.layout()
        statusView.frame = bounds
        var webFrame = bounds
        if isFindBarVisible, let bar = findBarView {
            let height = bar.frame.height
            bar.frame = NSRect(x: 0, y: bounds.maxY - height, width: bounds.width, height: height)
            webFrame.size.height -= height
        }
        webView.frame = webFrame
        swipeIndicator.relayout(in: webFrame)
    }
}

/// Translucent macOS rounded-square edge chevron shown during fluid two-finger trackpad
/// history swipes while the window chrome and navigation sidebar stay stationary. Matches
/// the rounded-square silhouette of the title-bar Back and Forward buttons.
public final class SwipeIndicatorView: NSView {
    private let backdrop = NSVisualEffectView()
    private let tintView = NSView()
    private let iconView = NSImageView()
    private let backSymbol = NSImage(systemSymbolName: "chevron.backward", accessibilityDescription: nil)?
        .withSymbolConfiguration(.init(pointSize: 18, weight: .semibold))
    private let forwardSymbol = NSImage(systemSymbolName: "chevron.forward", accessibilityDescription: nil)?
        .withSymbolConfiguration(.init(pointSize: 18, weight: .semibold))
    private var systemColorsObserver: NSObjectProtocol?
    private var appliedArmed: Bool?
    public private(set) var state: SwipeIndicatorState?
    public private(set) var currentPalette: SwipeIndicatorPalette = SwipeIndicatorPalette.resolve(
        isDark: false, armed: false, accent: SwipeIndicatorColor(red: 0.5, green: 0.5, blue: 0.5))

    public init() {
        super.init(frame: NSRect(x: 0, y: 0, width: SwipeIndicatorLayout.diameter, height: SwipeIndicatorLayout.diameter))
        wantsLayer = true
        layer?.cornerRadius = SwipeIndicatorLayout.cornerRadius
        layer?.cornerCurve = .continuous
        layer?.masksToBounds = false
        layer?.shadowColor = NSColor.black.cgColor
        layer?.shadowOpacity = 0.24
        layer?.shadowRadius = 9
        layer?.shadowOffset = CGSize(width: 0, height: -2)
        setAccessibilityElement(false)

        backdrop.material = .hudWindow
        backdrop.blendingMode = .withinWindow
        backdrop.state = .active
        backdrop.wantsLayer = true
        backdrop.layer?.cornerRadius = SwipeIndicatorLayout.cornerRadius
        backdrop.layer?.cornerCurve = .continuous
        backdrop.layer?.masksToBounds = true
        backdrop.layer?.borderWidth = 1.0
        backdrop.autoresizingMask = [.width, .height]
        backdrop.frame = bounds
        addSubview(backdrop)

        tintView.wantsLayer = true
        tintView.autoresizingMask = [.width, .height]
        tintView.frame = bounds
        backdrop.addSubview(tintView)

        iconView.imageAlignment = .alignCenter
        iconView.imageScaling = .scaleNone
        iconView.autoresizingMask = [.width, .height]
        iconView.frame = bounds
        backdrop.addSubview(iconView)

        isHidden = true
        alphaValue = 0
        applyAppearance()
    }

    @available(*, unavailable)
    public required init?(coder: NSCoder) { fatalError("unused") }

    public override func hitTest(_ point: NSPoint) -> NSView? { nil }

    public override func viewWillMove(toWindow newWindow: NSWindow?) {
        super.viewWillMove(toWindow: newWindow)
        if let systemColorsObserver {
            NotificationCenter.default.removeObserver(systemColorsObserver)
            self.systemColorsObserver = nil
        }
    }

    public override func viewDidMoveToWindow() {
        super.viewDidMoveToWindow()
        if let systemColorsObserver {
            NotificationCenter.default.removeObserver(systemColorsObserver)
            self.systemColorsObserver = nil
        }
        guard window != nil else { return }
        systemColorsObserver = NotificationCenter.default.addObserver(
            forName: NSColor.systemColorsDidChangeNotification, object: nil, queue: .main
        ) { [weak self] _ in
            MainActor.assumeIsolated { self?.applyAppearance() }
        }
        applyAppearance()
    }

    public override func viewDidChangeEffectiveAppearance() {
        super.viewDidChangeEffectiveAppearance()
        applyAppearance()
    }

    public func update(_ next: SwipeIndicatorState?, in webFrame: NSRect) {
        state = next
        guard let next, next.isVisible else {
            isHidden = true
            alphaValue = 0
            return
        }
        iconView.image = next.direction == .back ? backSymbol : forwardSymbol
        if appliedArmed != next.armed {
            applyAppearance()
        }
        relayout(in: webFrame)
        isHidden = false
    }

    public func relayout(in webFrame: NSRect) {
        guard let state, state.isVisible else { return }
        let isRTL = userInterfaceLayoutDirection == .rightToLeft
        let reduceMotion = NSWorkspace.shared.accessibilityDisplayShouldReduceMotion
        let placed = SwipeIndicatorLayout.placement(
            for: state, in: webFrame, isRTL: isRTL, reduceMotion: reduceMotion)
        frame = placed.frame
        alphaValue = placed.alpha
    }

    private func applyAppearance() {
        let dark = effectiveAppearance.bestMatch(from: [.aqua, .darkAqua]) == .darkAqua
        let armed = state?.armed == true
        var accent = SwipeIndicatorColor(red: 0.5, green: 0.5, blue: 0.5)
        NSAppearance(named: dark ? .darkAqua : .aqua)?.performAsCurrentDrawingAppearance {
            if let srgb = NSColor.controlAccentColor.usingColorSpace(.sRGB) {
                accent = SwipeIndicatorColor(
                    red: Double(srgb.redComponent),
                    green: Double(srgb.greenComponent),
                    blue: Double(srgb.blueComponent),
                    alpha: Double(srgb.alphaComponent))
            }
        }
        let palette = SwipeIndicatorPalette.resolve(isDark: dark, armed: armed, accent: accent)
        appliedArmed = armed
        currentPalette = palette
        tintView.layer?.backgroundColor = Self.nsColor(palette.tint).cgColor
        backdrop.layer?.borderWidth = palette.borderWidth
        backdrop.layer?.borderColor = Self.nsColor(palette.border).cgColor
        iconView.contentTintColor = Self.nsColor(palette.icon)
        layer?.shadowOpacity = palette.shadowOpacity
    }

    private static func nsColor(_ color: SwipeIndicatorColor) -> NSColor {
        NSColor(srgbRed: color.red, green: color.green, blue: color.blue, alpha: color.alpha)
    }
}

/// Hooks wired by `FolderPage` so `DropAwareWebView` drives native fluid swipe tracking
/// without coupling `ShellViews` to `FolderPage`.
public struct SwipeNavigationHooks {
    public let availability: () -> SwipeNavigation.Availability
    /// Dispatches the horizontal scroll probe synchronously and delivers its result on `@MainActor`.
    public let probeBoundary: (NSPoint, @escaping @MainActor (HorizontalScrollBoundary) -> Void) -> Void
    public let onIndicatorChange: (SwipeIndicatorState?) -> Void
    public let onCommit: (NavigationHistoryRequests.Direction) -> Void

    public init(
        availability: @escaping () -> SwipeNavigation.Availability,
        probeBoundary: @escaping (NSPoint, @escaping @MainActor (HorizontalScrollBoundary) -> Void) -> Void,
        onIndicatorChange: @escaping (SwipeIndicatorState?) -> Void,
        onCommit: @escaping (NavigationHistoryRequests.Direction) -> Void
    ) {
        self.availability = availability
        self.probeBoundary = probeBoundary
        self.onIndicatorChange = onIndicatorChange
        self.onCommit = onCommit
    }
}

/// Hands files and folders dropped on the page to the app (`FileDrop`), which opens a
/// folder in its own window and a file at its page. Anything else falls through
/// to WebKit's ordinary drag and drop. Also drives AppKit fluid two-finger swipe
/// navigation when `swipeHooks` is installed by `FolderPage`.
public final class DropAwareWebView: WKWebView {
    public var onFileDrop: (([URL]) -> Bool)?
    public var swipeHooks: SwipeNavigationHooks?
    private var swipe = SwipeNavigation()
    private var swipeGeneration: UInt64 = 0

    public func cancelSwipeNavigation() {
        swipeGeneration &+= 1
        swipe.reset()
        swipeHooks?.onIndicatorChange(nil)
    }

    public override func scrollWheel(with event: NSEvent) {
        guard let hooks = swipeHooks else {
            super.scrollWheel(with: event)
            return
        }

        let phase = Self.scrollPhase(event.phase)
        let hasMomentum = !event.momentumPhase.isEmpty
        let availability = hooks.availability()

        if phase == .mayBegin {
            startProbe(
                for: event, availability: availability, hasMomentum: hasMomentum,
                fromMayBegin: true, hooks: hooks)
            super.scrollWheel(with: event)
            return
        }

        if phase == .began && !swipe.hasPreparedMayBeginCandidate {
            startProbe(
                for: event, availability: availability, hasMomentum: hasMomentum,
                fromMayBegin: false, hooks: hooks)
        }

        let action = swipe.handleScroll(
            dx: Double(event.scrollingDeltaX),
            dy: Double(event.scrollingDeltaY),
            phase: phase,
            hasPreciseDeltas: event.hasPreciseScrollingDeltas,
            hasMomentum: hasMomentum,
            availability: availability)

        switch action {
        case .passThrough:
            super.scrollWheel(with: event)
        case .consume:
            return
        case .beginTracking(let plan):
            let activeGeneration = swipeGeneration
            event.trackSwipeEvent(
                options: [.lockDirection, .clampGestureAmount],
                dampenAmountThresholdMin: CGFloat(plan.dampenMin),
                max: CGFloat(plan.dampenMax)
            ) { [weak self] gestureAmount, trackPhase, isComplete, stop in
                MainActor.assumeIsolated {
                    guard let self, let hooks = self.swipeHooks, self.swipeGeneration == activeGeneration else {
                        stop.pointee = true
                        return
                    }
                    let update = self.swipe.handleTracking(
                        gestureAmount: Double(gestureAmount),
                        phase: Self.scrollPhase(trackPhase),
                        isComplete: isComplete)
                    hooks.onIndicatorChange(update.indicator)
                    if let commit = update.commit {
                        hooks.onCommit(commit)
                    }
                    if update.shouldStop {
                        stop.pointee = true
                    }
                }
            }
        }
    }

    private func startProbe(
        for event: NSEvent,
        availability: SwipeNavigation.Availability,
        hasMomentum: Bool,
        fromMayBegin: Bool,
        hooks: SwipeNavigationHooks
    ) {
        // Superseding an active or retracting swipe generation must clear its indicator
        // immediately, because the old `trackSwipeEvent` callback will stop early.
        hooks.onIndicatorChange(nil)
        swipeGeneration &+= 1
        let generation = swipeGeneration
        guard swipe.beginCandidate(
            generation: generation,
            availability: availability,
            hasPreciseDeltas: event.hasPreciseScrollingDeltas,
            hasMomentum: hasMomentum,
            fromMayBegin: fromMayBegin)
        else { return }
        let location = convert(event.locationInWindow, from: nil)
        hooks.probeBoundary(location) { [weak self] boundary in
            guard let self, self.swipeGeneration == generation else { return }
            self.swipe.resolveProbe(boundary, generation: generation)
        }
    }

    private static func scrollPhase(_ phase: NSEvent.Phase) -> SwipeNavigation.ScrollPhase {
        if phase.contains(.mayBegin) { return .mayBegin }
        if phase.contains(.began) { return .began }
        if phase.contains(.changed) { return .changed }
        if phase.contains(.stationary) { return .stationary }
        if phase.contains(.ended) { return .ended }
        if phase.contains(.cancelled) { return .cancelled }
        return .none
    }

    private func fileURLs(_ info: any NSDraggingInfo) -> [URL] {
        let pasteboard = info.draggingPasteboard
        let urls = pasteboard.readObjects(forClasses: [NSURL.self], options: [.urlReadingFileURLsOnly: true]) as? [URL]
        return FileDrop.opens(urls ?? [], items: pasteboard.pasteboardItems?.count ?? 0)
    }

    public override func draggingUpdated(_ sender: any NSDraggingInfo) -> NSDragOperation {
        let operation = super.draggingUpdated(sender)
        guard onFileDrop != nil, !fileURLs(sender).isEmpty else { return operation }
        return .copy
    }

    public override func performDragOperation(_ sender: any NSDraggingInfo) -> Bool {
        let files = fileURLs(sender)
        if !files.isEmpty, let onFileDrop, onFileDrop(files) { return true }
        return super.performDragOperation(sender)
    }
}
