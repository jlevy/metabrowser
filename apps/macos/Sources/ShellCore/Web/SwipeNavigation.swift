import CoreGraphics
import Foundation

/// What scrollable elements under the pointer can still scroll horizontally, as reported
/// by `HorizontalScrollProbe`.
public struct HorizontalScrollBoundary: Equatable, Sendable {
    /// Content exists to the left of the current scroll offset (`scrollLeft > 0` in LTR).
    public let canScrollLeft: Bool
    /// Content exists to the right of the current scroll offset (`scrollLeft < max` in LTR).
    public let canScrollRight: Bool
    /// An element under the pointer opts out of horizontal overscroll chaining
    /// (`overscroll-behavior-x: none` or `contain`), such as an open modal or palette.
    public let blocksOverscroll: Bool

    public init(canScrollLeft: Bool, canScrollRight: Bool, blocksOverscroll: Bool) {
        self.canScrollLeft = canScrollLeft
        self.canScrollRight = canScrollRight
        self.blocksOverscroll = blocksOverscroll
    }

    public static let none = HorizontalScrollBoundary(
        canScrollLeft: false, canScrollRight: false, blocksOverscroll: false)
    public static let blocked = HorizontalScrollBoundary(
        canScrollLeft: true, canScrollRight: true, blocksOverscroll: true)
}

/// Visual state for the translucent edge chevron pill during a fluid trackpad swipe.
public struct SwipeIndicatorState: Equatable, Sendable {
    public let direction: NavigationHistoryRequests.Direction
    /// Normalized visual progress in `0...1` along `direction`.
    public let progress: Double
    /// Whether releasing now is past the visual arm threshold.
    public let armed: Bool
    public let isVisible: Bool

    public init(
        direction: NavigationHistoryRequests.Direction,
        progress: Double,
        armed: Bool,
        isVisible: Bool
    ) {
        self.direction = direction
        self.progress = progress
        self.armed = armed
        self.isVisible = isVisible
    }
}

/// Pure geometry for placing `SwipeIndicatorView` on the leading (Back) or trailing
/// (Forward) edge of the web view in both LTR and RTL layouts.
public enum SwipeIndicatorLayout {
    public static let diameter: CGFloat = 44
    /// Continuous rounded-square corner radius matching the proportion of the title-bar
    /// Back/Forward rounded-square buttons (`6 pt` on `22 pt` ≈ `11 pt` on `44 pt`).
    public static let cornerRadius: CGFloat = 11
    /// Resting distance inside the web view edge at full progress (`1.0`).
    public static let edgeInset: CGFloat = 18

    /// Computes the indicator's frame and opacity in its superview's coordinate space.
    public static func placement(
        for state: SwipeIndicatorState,
        in webFrame: CGRect,
        isRTL: Bool,
        reduceMotion: Bool
    ) -> (frame: CGRect, alpha: CGFloat) {
        let clamped = max(0, min(1, state.progress))
        // Ease-out curve so the pill peeks promptly as fingers start moving.
        let eased = reduceMotion ? 1.0 : (1.0 - pow(1.0 - clamped, 2.2))
        let travel = diameter + edgeInset
        let onLeftEdge = (state.direction == .back) != isRTL
        let x: CGFloat = if onLeftEdge {
            webFrame.minX - diameter + travel * CGFloat(eased)
        } else {
            webFrame.maxX - travel * CGFloat(eased)
        }
        let y = floor(webFrame.midY - diameter / 2)
        let alpha = CGFloat(min(1.0, clamped / 0.25))
        return (CGRect(x: floor(x), y: y, width: diameter, height: diameter), alpha)
    }
}

/// sRGB color tuple used by `SwipeIndicatorPalette` so appearance contrast rules stay pure
/// and testable in `ShellCore` without AppKit color-space conversions.
public struct SwipeIndicatorColor: Equatable, Sendable {
    public let red: Double
    public let green: Double
    public let blue: Double
    public let alpha: Double

    public init(red: Double, green: Double, blue: Double, alpha: Double = 1.0) {
        self.red = Self.clamp(red)
        self.green = Self.clamp(green)
        self.blue = Self.clamp(blue)
        self.alpha = Self.clamp(alpha)
    }

    private static func clamp(_ value: Double) -> Double {
        value.isNaN ? 0 : min(1, max(0, value))
    }

    /// Relative luminance per WCAG 2.1 for an opaque sRGB color.
    public var relativeLuminance: Double {
        func linearize(_ channel: Double) -> Double {
            channel <= 0.04045 ? channel / 12.92 : pow((channel + 0.055) / 1.055, 2.4)
        }
        return 0.2126 * linearize(red) + 0.7152 * linearize(green) + 0.0722 * linearize(blue)
    }

    /// Composites this translucent color over an opaque `background` color.
    public func composited(over background: SwipeIndicatorColor) -> SwipeIndicatorColor {
        let a = alpha
        let inv = 1 - a
        return SwipeIndicatorColor(
            red: red * a + background.red * inv,
            green: green * a + background.green * inv,
            blue: blue * a + background.blue * inv,
            alpha: 1.0)
    }

    /// WCAG contrast ratio between two opaque colors (in `1...21`).
    public static func contrastRatio(_ a: SwipeIndicatorColor, _ b: SwipeIndicatorColor) -> Double {
        let l1 = max(a.relativeLuminance, b.relativeLuminance)
        let l2 = min(a.relativeLuminance, b.relativeLuminance)
        return (l1 + 0.05) / (l2 + 0.05)
    }
}

/// Appearance- and accent-aware surface colors for `SwipeIndicatorView`.
///
/// Over white pages in light mode, a bare `.hudWindow` `NSVisualEffectView` blends to ~96%
/// white and disappears; adding a neutral smoke tint when unarmed and a high-contrast filled
/// surface when armed (with a dedicated charcoal/frosted fallback when the user's macOS
/// accent is neutral Graphite) keeps both states prominent in light and dark mode.
public struct SwipeIndicatorPalette: Equatable, Sendable {
    /// Minimum RGB channel spread to treat the system accent color as chromatic rather than
    /// neutral Graphite.
    private static let chromaticSpreadThreshold: Double = 0.08
    /// Worst-case backdrop behind the translucent armed tint for WCAG contrast selection.
    private static let lightBackdrop = SwipeIndicatorColor(red: 1.0, green: 1.0, blue: 1.0)
    private static let darkBackdrop = SwipeIndicatorColor(red: 0.22, green: 0.22, blue: 0.23)

    public let tint: SwipeIndicatorColor
    public let border: SwipeIndicatorColor
    public let borderWidth: CGFloat
    public let icon: SwipeIndicatorColor
    public let shadowOpacity: Float

    public init(
        tint: SwipeIndicatorColor,
        border: SwipeIndicatorColor,
        borderWidth: CGFloat,
        icon: SwipeIndicatorColor,
        shadowOpacity: Float
    ) {
        self.tint = tint
        self.border = border
        self.borderWidth = borderWidth
        self.icon = icon
        self.shadowOpacity = shadowOpacity
    }

    public static func resolve(isDark: Bool, armed: Bool, accent: SwipeIndicatorColor) -> SwipeIndicatorPalette {
        let darkInk = SwipeIndicatorColor(red: 0.10, green: 0.10, blue: 0.12, alpha: 1.0)
        let lightInk = SwipeIndicatorColor(red: 1.0, green: 1.0, blue: 1.0, alpha: 1.0)

        if !armed {
            if isDark {
                return SwipeIndicatorPalette(
                    tint: SwipeIndicatorColor(red: 1.0, green: 1.0, blue: 1.0, alpha: 0.10),
                    border: SwipeIndicatorColor(red: 1.0, green: 1.0, blue: 1.0, alpha: 0.24),
                    borderWidth: 1.0,
                    icon: SwipeIndicatorColor(red: 0.94, green: 0.94, blue: 0.96, alpha: 1.0),
                    shadowOpacity: 0.30)
            }
            return SwipeIndicatorPalette(
                tint: SwipeIndicatorColor(red: 0.0, green: 0.0, blue: 0.0, alpha: 0.18),
                border: SwipeIndicatorColor(red: 0.0, green: 0.0, blue: 0.0, alpha: 0.26),
                borderWidth: 1.0,
                icon: darkInk,
                shadowOpacity: 0.24)
        }

        let spread = max(accent.red, accent.green, accent.blue) - min(accent.red, accent.green, accent.blue)
        if spread >= chromaticSpreadThreshold {
            let tint = SwipeIndicatorColor(red: accent.red, green: accent.green, blue: accent.blue, alpha: 0.92)
            let opaqueAccent = SwipeIndicatorColor(red: accent.red, green: accent.green, blue: accent.blue, alpha: 1.0)
            // Evaluate white-ink contrast against the translucent tint composited over the
            // mode's worst-case backdrop (pure white in light mode, dark HUD gray in dark mode)
            // so borderline accents like macOS Pink never drop below WCAG 2.1 SC 1.4.11 (3.0:1).
            let effectiveSurface = tint.composited(over: isDark ? darkBackdrop : lightBackdrop)
            let icon = SwipeIndicatorColor.contrastRatio(lightInk, effectiveSurface) >= 3.0 ? lightInk : darkInk
            return SwipeIndicatorPalette(
                tint: tint,
                border: opaqueAccent,
                borderWidth: 1.0,
                icon: icon,
                shadowOpacity: isDark ? 0.34 : 0.28)
        }

        if isDark {
            return SwipeIndicatorPalette(
                tint: SwipeIndicatorColor(red: 0.92, green: 0.92, blue: 0.94, alpha: 0.90),
                border: SwipeIndicatorColor(red: 1.0, green: 1.0, blue: 1.0, alpha: 0.45),
                borderWidth: 1.0,
                icon: darkInk,
                shadowOpacity: 0.34)
        }
        return SwipeIndicatorPalette(
            tint: SwipeIndicatorColor(red: 0.14, green: 0.14, blue: 0.16, alpha: 0.88),
            border: SwipeIndicatorColor(red: 0.0, green: 0.0, blue: 0.0, alpha: 0.38),
            borderWidth: 1.0,
            icon: lightInk,
            shadowOpacity: 0.28)
    }
}

/// Pure state machine for trackpad two-finger horizontal swipe navigation on a folder page.
///
/// Decides whether a precise horizontal scroll gesture starts AppKit's fluid swipe
/// tracking (showing the edge chevron pill while keeping the frame and sidebar fixed) or
/// stays a normal content scroll. Once a gesture scrolls horizontal content or moves
/// vertically, it stays locked to content scrolling for its entire lifetime so hitting a
/// horizontal edge mid-scroll never hijacks navigation.
public struct SwipeNavigation: Sendable {
    /// Minimum horizontal travel (in points) before claiming a gesture's axis.
    /// Small enough to feel immediate on light trackpad swipes; large enough to ignore
    /// sub-point finger landing jitter before axis dominance is clear.
    public static let axisDeadzonePoints: Double = 3.0
    /// Horizontal-to-vertical ratio required to claim a swipe rather than vertical scroll.
    public static let horizontalDominanceRatio: Double = 1.25
    /// Fail-safe cumulative travel (points) after which an unresolved DOM probe yields
    /// to normal content scrolling instead of waiting indefinitely.
    public static let pendingProbeFallbackPoints: Double = 24.0
    /// Progress threshold at which the edge chevron pill switches to its armed tint.
    public static let armThreshold: Double = 0.35
    /// Progress threshold during post-release settling (`phase == .none`) where AppKit
    /// is unmistakably animating toward commit (`±1.0`), allowing navigation to fire
    /// immediately without waiting for the tail of the spring animation.
    public static let earlyCommitThreshold: Double = 0.75
    /// Minimum final gesture magnitude on `isComplete == true` required to commit.
    public static let completeCommitThreshold: Double = 0.5

    public struct Availability: Equatable, Sendable {
        public let isSwipeTrackingEnabled: Bool
        public let historyAvailable: Bool
        public let canGoBack: Bool
        public let canGoForward: Bool
        public let isRTL: Bool

        public init(
            isSwipeTrackingEnabled: Bool,
            historyAvailable: Bool,
            canGoBack: Bool,
            canGoForward: Bool,
            isRTL: Bool = false
        ) {
            self.isSwipeTrackingEnabled = isSwipeTrackingEnabled
            self.historyAvailable = historyAvailable
            self.canGoBack = canGoBack
            self.canGoForward = canGoForward
            self.isRTL = isRTL
        }

        public var canSwipeEitherWay: Bool {
            isSwipeTrackingEnabled && historyAvailable && (canGoBack || canGoForward)
        }

        public func canNavigate(_ direction: NavigationHistoryRequests.Direction) -> Bool {
            guard isSwipeTrackingEnabled, historyAvailable else { return false }
            return direction == .back ? canGoBack : canGoForward
        }

        /// Maps a physical horizontal scroll delta (`> 0` pulling right, `< 0` pulling left)
        /// to logical history direction, mirroring in RTL layouts.
        public func direction(forPhysicalDelta delta: Double) -> NavigationHistoryRequests.Direction {
            (delta > 0) != isRTL ? .back : .forward
        }
    }

    public struct TrackingPlan: Equatable, Sendable {
        public let initialDirection: NavigationHistoryRequests.Direction
        public let expectedSign: Double
        public let dampenMin: Double
        public let dampenMax: Double

        public init(
            initialDirection: NavigationHistoryRequests.Direction,
            isRTL: Bool = false
        ) {
            self.initialDirection = initialDirection
            let sign: Double = ((initialDirection == .back) != isRTL) ? 1.0 : -1.0
            self.expectedSign = sign
            self.dampenMin = sign < 0 ? -1.0 : 0.0
            self.dampenMax = sign > 0 ? 1.0 : 0.0
        }
    }

    public enum ScrollPhase: Equatable, Sendable {
        case mayBegin
        case began
        case changed
        case stationary
        case ended
        case cancelled
        case none
    }

    public enum ScrollAction: Equatable, Sendable {
        case passThrough
        case beginTracking(TrackingPlan)
        case consume
    }

    public struct TrackingUpdate: Equatable, Sendable {
        public let indicator: SwipeIndicatorState?
        public let commit: NavigationHistoryRequests.Direction?
        public let shouldStop: Bool

        public init(
            indicator: SwipeIndicatorState?,
            commit: NavigationHistoryRequests.Direction?,
            shouldStop: Bool
        ) {
            self.indicator = indicator
            self.commit = commit
            self.shouldStop = shouldStop
        }
    }

    private enum Mode: Equatable, Sendable {
        case idle
        case candidate(
            generation: UInt64,
            boundary: HorizontalScrollBoundary?,
            accumulatedX: Double,
            accumulatedAbsY: Double,
            fromMayBegin: Bool
        )
        case contentScroll
        case tracking(
            initialDirection: NavigationHistoryRequests.Direction,
            expectedSign: Double,
            endedAmount: Double?,
            hasCommitted: Bool
        )
    }

    private var mode: Mode = .idle

    public init() {}

    /// Whether a probe is currently expected for the active gesture.
    public var isCandidatePendingProbe: Bool {
        if case .candidate(_, boundary: nil, _, _, _) = mode { return true }
        return false
    }

    /// Whether `.mayBegin` already started (and possibly already resolved) a candidate
    /// for the upcoming `.began` event of the same gesture.
    public var hasPreparedMayBeginCandidate: Bool {
        if case .candidate(_, _, _, _, fromMayBegin: true) = mode { return true }
        return false
    }

    /// Starts evaluating a new gesture on `.mayBegin` or `.began`. Returns `true` when
    /// the caller should launch an asynchronous `HorizontalScrollProbe` for `generation`.
    @discardableResult
    public mutating func beginCandidate(
        generation: UInt64,
        availability: Availability,
        hasPreciseDeltas: Bool,
        hasMomentum: Bool,
        fromMayBegin: Bool = false
    ) -> Bool {
        guard hasPreciseDeltas, !hasMomentum, availability.canSwipeEitherWay else {
            mode = .contentScroll
            return false
        }
        mode = .candidate(
            generation: generation, boundary: nil, accumulatedX: 0, accumulatedAbsY: 0,
            fromMayBegin: fromMayBegin)
        return true
    }

    /// Delivers the asynchronous DOM boundary probe for `generation`. Late results from
    /// older gestures are ignored. Preserves `.candidate` (including `blocksOverscroll`)
    /// so a `.mayBegin` pre-probe is not discarded when `.began` arrives.
    public mutating func resolveProbe(_ boundary: HorizontalScrollBoundary, generation: UInt64) {
        guard case .candidate(let activeGeneration, nil, let dx, let absY, let fromMayBegin) = mode,
              activeGeneration == generation
        else { return }
        mode = .candidate(
            generation: activeGeneration, boundary: boundary,
            accumulatedX: dx, accumulatedAbsY: absY, fromMayBegin: fromMayBegin)
    }

    /// Processes a scroll-wheel event and returns whether to pass it to WebKit or start
    /// AppKit's fluid `trackSwipeEvent`.
    public mutating func handleScroll(
        dx: Double,
        dy: Double,
        phase: ScrollPhase,
        hasPreciseDeltas: Bool,
        hasMomentum: Bool,
        availability: Availability
    ) -> ScrollAction {
        if phase == .ended || phase == .cancelled {
            if case .tracking = mode {
                return .consume
            }
            mode = .idle
            return .passThrough
        }

        if hasMomentum || !hasPreciseDeltas || !availability.canSwipeEitherWay {
            if case .tracking = mode {
                return .consume
            }
            mode = .contentScroll
            return .passThrough
        }

        switch mode {
        case .idle, .contentScroll:
            return .passThrough

        case .tracking:
            return .consume

        case .candidate(let generation, let boundary, let prevX, let prevAbsY, _):
            if boundary?.blocksOverscroll == true {
                mode = .contentScroll
                return .passThrough
            }

            let totalX = prevX + dx
            let totalAbsY = prevAbsY + abs(dy)
            let absX = abs(totalX)

            // Once cumulative travel leaves the deadzone in either axis, require strict
            // horizontal dominance immediately so diagonal or down-then-up vertical
            // scrolling locks to content scrolling and never hijacks Back/Forward mid-scroll.
            if max(absX, totalAbsY) >= Self.axisDeadzonePoints {
                guard absX >= Self.axisDeadzonePoints,
                      absX > totalAbsY * Self.horizontalDominanceRatio
                else {
                    mode = .contentScroll
                    return .passThrough
                }
            } else {
                mode = .candidate(
                    generation: generation, boundary: boundary,
                    accumulatedX: totalX, accumulatedAbsY: totalAbsY, fromMayBegin: false)
                return .passThrough
            }

            // Horizontal axis is established. Wait briefly if the DOM probe is still in
            // flight, but never block past the fail-safe travel bound.
            guard let boundary else {
                if absX + totalAbsY >= Self.pendingProbeFallbackPoints {
                    mode = .contentScroll
                } else {
                    mode = .candidate(
                        generation: generation, boundary: nil,
                        accumulatedX: totalX, accumulatedAbsY: totalAbsY, fromMayBegin: false)
                }
                return .passThrough
            }

            // Physical edge check always tracks physical delta sign: positive deltaX moves
            // toward the left edge (`canScrollLeft`), negative toward the right edge.
            let direction = availability.direction(forPhysicalDelta: totalX)
            let canScrollContent = totalX > 0 ? boundary.canScrollLeft : boundary.canScrollRight
            if boundary.blocksOverscroll || canScrollContent || !availability.canNavigate(direction) {
                mode = .contentScroll
                return .passThrough
            }

            // Valid only when AppKit gives a `.began` or `.changed` scroll event whose own
            // horizontal delta moves in the claimed direction so `trackSwipeEvent(.lockDirection)`
            // locks onto the validated sign.
            let triggeringDeltaMatches = (dx > 0 && totalX > 0) || (dx < 0 && totalX < 0)
            guard (phase == .began || phase == .changed), triggeringDeltaMatches else {
                if (dx > 0 && totalX < 0) || (dx < 0 && totalX > 0) {
                    let reversedCanScroll = dx > 0 ? boundary.canScrollLeft : boundary.canScrollRight
                    if reversedCanScroll {
                        mode = .contentScroll
                        return .passThrough
                    }
                }
                mode = .candidate(
                    generation: generation, boundary: boundary,
                    accumulatedX: totalX, accumulatedAbsY: totalAbsY, fromMayBegin: false)
                return .passThrough
            }

            let plan = TrackingPlan(initialDirection: direction, isRTL: availability.isRTL)
            mode = .tracking(
                initialDirection: direction, expectedSign: plan.expectedSign,
                endedAmount: nil, hasCommitted: false)
            return .beginTracking(plan)
        }
    }

    /// Processes a callback from `NSEvent.trackSwipeEvent`.
    public mutating func handleTracking(
        gestureAmount: Double,
        phase: ScrollPhase,
        isComplete: Bool
    ) -> TrackingUpdate {
        guard case .tracking(let initialDirection, let expectedSign, var endedAmount, var hasCommitted) = mode else {
            return TrackingUpdate(indicator: nil, commit: nil, shouldStop: true)
        }

        if phase == .cancelled {
            mode = .idle
            return TrackingUpdate(indicator: nil, commit: nil, shouldStop: true)
        }

        let signedAmount = gestureAmount * expectedSign
        if phase == .began || phase == .changed || phase == .stationary {
            endedAmount = nil
        } else if phase == .ended {
            endedAmount = max(0.0, signedAmount)
        }

        var commit: NavigationHistoryRequests.Direction?
        var shouldStop = isComplete

        if !hasCommitted {
            if isComplete, signedAmount >= Self.completeCommitThreshold {
                commit = initialDirection
                hasCommitted = true
            } else if phase == .none, let liftedAt = endedAmount {
                let movingTowardCommit = signedAmount >= liftedAt
                    && (signedAmount > liftedAt || signedAmount >= 0.999)
                if movingTowardCommit, signedAmount >= Self.earlyCommitThreshold {
                    commit = initialDirection
                    hasCommitted = true
                    shouldStop = true
                }
            }
        }

        if shouldStop {
            mode = .idle
            return TrackingUpdate(indicator: nil, commit: commit, shouldStop: true)
        }

        mode = .tracking(
            initialDirection: initialDirection, expectedSign: expectedSign,
            endedAmount: endedAmount, hasCommitted: hasCommitted)

        let progress = max(0.0, min(1.0, signedAmount))
        let indicator: SwipeIndicatorState? = progress > 0.001
            ? SwipeIndicatorState(
                direction: initialDirection,
                progress: progress,
                armed: progress >= Self.armThreshold,
                isVisible: true)
            : nil
        return TrackingUpdate(indicator: indicator, commit: nil, shouldStop: false)
    }

    /// Resets any active gesture (for example, when the window resigns key or swaps pages).
    public mutating func reset() {
        mode = .idle
    }
}

/// Pure key-equivalent matcher for navigation shortcuts in native chrome and unhandled web
/// key events. Arrow keys on macOS always include `.function` and `.numericPad` in their
/// modifier flags, so callers strip those when checking exact `.command` chords.
public enum NavigationKeyEquivalent {
    public static let leftArrowKeyCode: UInt16 = 123
    public static let rightArrowKeyCode: UInt16 = 124

    /// Returns the history direction for bare `[`/`]` or `⌘←`/`⌘→` when no other
    /// user modifier (`shift`, `option`, `control`) is held.
    public static func direction(
        keyCode: UInt16,
        characters: String?,
        command: Bool,
        shift: Bool,
        option: Bool,
        control: Bool,
        function: Bool,
        allowBareBrackets: Bool
    ) -> NavigationHistoryRequests.Direction? {
        guard !shift, !option, !control else { return nil }
        if command {
            switch keyCode {
            case leftArrowKeyCode: return .back
            case rightArrowKeyCode: return .forward
            default: return nil
            }
        }
        guard allowBareBrackets, !function else { return nil }
        switch characters {
        case "[": return .back
        case "]": return .forward
        default: return nil
        }
    }
}
