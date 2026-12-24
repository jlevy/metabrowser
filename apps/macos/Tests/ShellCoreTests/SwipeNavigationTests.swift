import CoreGraphics
import Testing
@testable import ShellCore

struct SwipeNavigationTests {
    private let both = SwipeNavigation.Availability(
        isSwipeTrackingEnabled: true, historyAvailable: true, canGoBack: true, canGoForward: true)
    private let backOnly = SwipeNavigation.Availability(
        isSwipeTrackingEnabled: true, historyAvailable: true, canGoBack: true, canGoForward: false)
    private let forwardOnly = SwipeNavigation.Availability(
        isSwipeTrackingEnabled: true, historyAvailable: true, canGoBack: false, canGoForward: true)

    @Test func claimsBackSwipeAtLeftBoundaryOnceAxisDominates() {
        var nav = SwipeNavigation()
        let started = nav.beginCandidate(
            generation: 1, availability: both, hasPreciseDeltas: true, hasMomentum: false)
        #expect(started)
        nav.resolveProbe(.none, generation: 1)

        // Sub-deadzone jitter passes through without locking out the gesture.
        let jitter = nav.handleScroll(
            dx: 1.5, dy: 0.2, phase: .began, hasPreciseDeltas: true, hasMomentum: false, availability: both)
        #expect(jitter == .passThrough)

        // Crossing axis deadzone horizontally begins fluid tracking for Back.
        let action = nav.handleScroll(
            dx: 3.0, dy: 0.5, phase: .changed, hasPreciseDeltas: true, hasMomentum: false, availability: both)
        #expect(action == .beginTracking(.init(initialDirection: .back, canGoBack: true, canGoForward: true)))
    }

    @Test func claimsForwardSwipeAndRespectsUnavailableDirectionBounds() {
        var nav = SwipeNavigation()
        let startedBack = nav.beginCandidate(
            generation: 1, availability: forwardOnly, hasPreciseDeltas: true, hasMomentum: false)
        #expect(startedBack)
        nav.resolveProbe(.none, generation: 1)

        // Swiping toward unavailable Back does not claim tracking.
        let backAttempt = nav.handleScroll(
            dx: 6.0, dy: 0.0, phase: .changed, hasPreciseDeltas: true, hasMomentum: false, availability: forwardOnly)
        #expect(backAttempt == .passThrough)

        // A fresh gesture swiping toward available Forward claims tracking with max == 0.
        let startedForward = nav.beginCandidate(
            generation: 2, availability: forwardOnly, hasPreciseDeltas: true, hasMomentum: false)
        #expect(startedForward)
        nav.resolveProbe(.none, generation: 2)
        let action = nav.handleScroll(
            dx: -6.0, dy: 0.0, phase: .changed, hasPreciseDeltas: true, hasMomentum: false, availability: forwardOnly)
        guard case .beginTracking(let plan) = action else {
            Issue.record("expected beginTracking, got \(action)")
            return
        }
        #expect(plan.initialDirection == .forward)
        #expect(plan.dampenMin == -1.0)
        #expect(plan.dampenMax == 0.0)
    }

    @Test func verticalScrollLocksGestureToContentScroll() {
        var nav = SwipeNavigation()
        let started = nav.beginCandidate(
            generation: 1, availability: both, hasPreciseDeltas: true, hasMomentum: false)
        #expect(started)
        nav.resolveProbe(.none, generation: 1)

        let vertical = nav.handleScroll(
            dx: 1.0, dy: 5.0, phase: .changed, hasPreciseDeltas: true, hasMomentum: false, availability: both)
        #expect(vertical == .passThrough)
        // Even strong later horizontal drift in the same gesture stays content scroll.
        let horizontal = nav.handleScroll(
            dx: 30.0, dy: 0.0, phase: .changed, hasPreciseDeltas: true, hasMomentum: false, availability: both)
        #expect(horizontal == .passThrough)
    }

    @Test func midScrollHorizontalContentLocksOutHistoryHijack() {
        var nav = SwipeNavigation()
        let started = nav.beginCandidate(
            generation: 1, availability: both, hasPreciseDeltas: true, hasMomentum: false)
        #expect(started)
        nav.resolveProbe(
            HorizontalScrollBoundary(canScrollLeft: true, canScrollRight: true, blocksOverscroll: false),
            generation: 1)

        // Content can still scroll left, so dragging right locks to content scroll.
        let first = nav.handleScroll(
            dx: 8.0, dy: 0.0, phase: .changed, hasPreciseDeltas: true, hasMomentum: false, availability: both)
        #expect(first == .passThrough)
        // Subsequent events in the same gesture never hijack navigation even after hitting edge.
        let second = nav.handleScroll(
            dx: 40.0, dy: 0.0, phase: .changed, hasPreciseDeltas: true, hasMomentum: false, availability: both)
        #expect(second == .passThrough)
    }

    @Test func blocksOverscrollContainerPreventsSwipe() {
        var nav = SwipeNavigation()
        let started = nav.beginCandidate(
            generation: 1, availability: both, hasPreciseDeltas: true, hasMomentum: false)
        #expect(started)
        nav.resolveProbe(
            HorizontalScrollBoundary(canScrollLeft: false, canScrollRight: false, blocksOverscroll: true),
            generation: 1)
        let action = nav.handleScroll(
            dx: 10.0, dy: 0.0, phase: .changed, hasPreciseDeltas: true, hasMomentum: false, availability: both)
        #expect(action == .passThrough)
    }

    @Test func ignoresNonPreciseWheelMomentumAndDisabledSystemPreference() {
        var nav = SwipeNavigation()
        let nonPrecise = nav.beginCandidate(
            generation: 1, availability: both, hasPreciseDeltas: false, hasMomentum: false)
        #expect(!nonPrecise)
        let momentum = nav.beginCandidate(
            generation: 2, availability: both, hasPreciseDeltas: true, hasMomentum: true)
        #expect(!momentum)
        let disabled = SwipeNavigation.Availability(
            isSwipeTrackingEnabled: false, historyAvailable: true, canGoBack: true, canGoForward: true)
        let prefOff = nav.beginCandidate(
            generation: 3, availability: disabled, hasPreciseDeltas: true, hasMomentum: false)
        #expect(!prefOff)
        let unavailable = SwipeNavigation.Availability(
            isSwipeTrackingEnabled: true, historyAvailable: false, canGoBack: true, canGoForward: true)
        let notAvailable = nav.beginCandidate(
            generation: 4, availability: unavailable, hasPreciseDeltas: true, hasMomentum: false)
        #expect(!notAvailable)
    }

    @Test func ignoresStaleProbeAndFallsBackWhenProbeStalls() {
        var nav = SwipeNavigation()
        let started = nav.beginCandidate(
            generation: 2, availability: both, hasPreciseDeltas: true, hasMomentum: false)
        #expect(started)
        nav.resolveProbe(.none, generation: 1)  // stale generation
        #expect(nav.isCandidatePendingProbe)

        // Travel past pending-probe fail-safe locks to content scroll.
        let stalled = nav.handleScroll(
            dx: SwipeNavigation.pendingProbeFallbackPoints + 1, dy: 0, phase: .changed,
            hasPreciseDeltas: true, hasMomentum: false, availability: both)
        #expect(stalled == .passThrough)
        nav.resolveProbe(.none, generation: 2)  // too late after fallback
        let after = nav.handleScroll(
            dx: 10, dy: 0, phase: .changed, hasPreciseDeltas: true, hasMomentum: false, availability: both)
        #expect(after == .passThrough)
    }

    @Test func trackingArmsUpdatesAndCommitsExactlyOnce() {
        var nav = SwipeNavigation()
        nav.beginCandidate(generation: 1, availability: backOnly, hasPreciseDeltas: true, hasMomentum: false)
        nav.resolveProbe(.none, generation: 1)
        _ = nav.handleScroll(
            dx: 6, dy: 0, phase: .changed, hasPreciseDeltas: true, hasMomentum: false, availability: backOnly)

        // Below arm threshold: visible, muted.
        let early = nav.handleTracking(gestureAmount: 0.2, phase: .changed, isComplete: false)
        #expect(early.indicator == SwipeIndicatorState(direction: .back, progress: 0.2, armed: false, isVisible: true))
        #expect(early.commit == nil && !early.shouldStop)

        // Past arm threshold: armed.
        let armed = nav.handleTracking(gestureAmount: 0.5, phase: .changed, isComplete: false)
        #expect(armed.indicator == SwipeIndicatorState(direction: .back, progress: 0.5, armed: true, isVisible: true))
        #expect(armed.commit == nil && !armed.shouldStop)

        // Finger lift at 0.6, then AppKit animates past earlyCommitThreshold -> commits once and stops.
        let lifted = nav.handleTracking(gestureAmount: 0.6, phase: .ended, isComplete: false)
        #expect(lifted.commit == nil && !lifted.shouldStop)
        let committed = nav.handleTracking(gestureAmount: 0.82, phase: .none, isComplete: false)
        #expect(committed.commit == .back && committed.indicator == nil && committed.shouldStop)

        // Any subsequent callback after stop never double-commits.
        let after = nav.handleTracking(gestureAmount: 1.0, phase: .none, isComplete: true)
        #expect(after.commit == nil && after.indicator == nil && after.shouldStop)
    }

    @Test func shortFlickOvershootThatSpringsBackDoesNotFalseCommit() {
        var nav = SwipeNavigation()
        nav.beginCandidate(generation: 1, availability: both, hasPreciseDeltas: true, hasMomentum: false)
        nav.resolveProbe(.none, generation: 1)
        _ = nav.handleScroll(
            dx: 5, dy: 0, phase: .changed, hasPreciseDeltas: true, hasMomentum: false, availability: both)

        _ = nav.handleTracking(gestureAmount: 0.15, phase: .ended, isComplete: false)
        // Small inertial overshoot stays below earlyCommitThreshold.
        let overshoot = nav.handleTracking(gestureAmount: 0.24, phase: .none, isComplete: false)
        #expect(overshoot.commit == nil && !overshoot.shouldStop)
        let retract = nav.handleTracking(gestureAmount: 0.08, phase: .none, isComplete: false)
        #expect(retract.commit == nil && !retract.shouldStop)
        let done = nav.handleTracking(gestureAmount: 0.0, phase: .none, isComplete: true)
        #expect(done.commit == nil && done.indicator == nil && done.shouldStop)
    }

    @Test func directCompleteAtThresholdCommitsCleanly() {
        var nav = SwipeNavigation()
        nav.beginCandidate(generation: 1, availability: forwardOnly, hasPreciseDeltas: true, hasMomentum: false)
        nav.resolveProbe(.none, generation: 1)
        _ = nav.handleScroll(
            dx: -6, dy: 0, phase: .changed, hasPreciseDeltas: true, hasMomentum: false, availability: forwardOnly)

        let complete = nav.handleTracking(gestureAmount: -1.0, phase: .none, isComplete: true)
        #expect(complete.commit == .forward && complete.indicator == nil && complete.shouldStop)
    }

    @Test func indicatorLayoutMirrorsInRTLAndHonorsReduceMotion() {
        let webFrame = CGRect(x: 0, y: 0, width: 800, height: 600)
        let backState = SwipeIndicatorState(direction: .back, progress: 1.0, armed: true, isVisible: true)
        let forwardState = SwipeIndicatorState(direction: .forward, progress: 1.0, armed: true, isVisible: true)

        let ltrBack = SwipeIndicatorLayout.placement(for: backState, in: webFrame, isRTL: false, reduceMotion: false)
        let ltrForward = SwipeIndicatorLayout.placement(for: forwardState, in: webFrame, isRTL: false, reduceMotion: false)
        let rtlBack = SwipeIndicatorLayout.placement(for: backState, in: webFrame, isRTL: true, reduceMotion: false)
        let rtlForward = SwipeIndicatorLayout.placement(for: forwardState, in: webFrame, isRTL: true, reduceMotion: false)

        #expect(ltrBack.frame.minX == SwipeIndicatorLayout.edgeInset)
        #expect(ltrForward.frame.maxX == webFrame.maxX - SwipeIndicatorLayout.edgeInset)
        #expect(rtlBack.frame.maxX == webFrame.maxX - SwipeIndicatorLayout.edgeInset)
        #expect(rtlForward.frame.minX == SwipeIndicatorLayout.edgeInset)

        // With Reduce Motion enabled, even small progress rests at edgeInset and fades in.
        let lowProgress = SwipeIndicatorState(direction: .back, progress: 0.1, armed: false, isVisible: true)
        let reduced = SwipeIndicatorLayout.placement(for: lowProgress, in: webFrame, isRTL: false, reduceMotion: true)
        #expect(reduced.frame.minX == SwipeIndicatorLayout.edgeInset)
        #expect(reduced.alpha > 0 && reduced.alpha < 1)
    }

    @Test func keyEquivalentMatchesCommandArrowsWithMacOSFunctionFlagAndRejectsOtherChords() {
        // Real macOS arrow key events carry `.function` alongside `.command`.
        #expect(NavigationKeyEquivalent.direction(
            keyCode: NavigationKeyEquivalent.leftArrowKeyCode, characters: nil,
            command: true, shift: false, option: false, control: false, function: true,
            allowBareBrackets: true) == .back)
        #expect(NavigationKeyEquivalent.direction(
            keyCode: NavigationKeyEquivalent.rightArrowKeyCode, characters: nil,
            command: true, shift: false, option: false, control: false, function: true,
            allowBareBrackets: true) == .forward)

        // Modified selection / word / control chords are left untouched.
        #expect(NavigationKeyEquivalent.direction(
            keyCode: NavigationKeyEquivalent.leftArrowKeyCode, characters: nil,
            command: true, shift: true, option: false, control: false, function: true,
            allowBareBrackets: true) == nil)
        #expect(NavigationKeyEquivalent.direction(
            keyCode: NavigationKeyEquivalent.leftArrowKeyCode, characters: nil,
            command: true, shift: false, option: true, control: false, function: true,
            allowBareBrackets: true) == nil)
        #expect(NavigationKeyEquivalent.direction(
            keyCode: NavigationKeyEquivalent.leftArrowKeyCode, characters: nil,
            command: false, shift: false, option: false, control: false, function: true,
            allowBareBrackets: true) == nil)

        // Bare brackets work only when allowed and unmodified.
        #expect(NavigationKeyEquivalent.direction(
            keyCode: 33, characters: "[",
            command: false, shift: false, option: false, control: false, function: false,
            allowBareBrackets: true) == .back)
        #expect(NavigationKeyEquivalent.direction(
            keyCode: 30, characters: "]",
            command: false, shift: false, option: false, control: false, function: false,
            allowBareBrackets: true) == .forward)
        #expect(NavigationKeyEquivalent.direction(
            keyCode: 33, characters: "[",
            command: false, shift: false, option: false, control: false, function: false,
            allowBareBrackets: false) == nil)
    }

    @Test func cssPointHandlesFlipAndPageZoom() {
        let unflipped = HorizontalScrollProbe.cssPoint(
            from: CGPoint(x: 150, y: 100), boundsHeight: 400, isFlipped: false, pageZoom: 1.5)
        #expect(unflipped.x == 100)
        #expect(unflipped.y == 200)

        let flipped = HorizontalScrollProbe.cssPoint(
            from: CGPoint(x: 150, y: 100), boundsHeight: 400, isFlipped: true, pageZoom: 2.0)
        #expect(flipped.x == 75)
        #expect(flipped.y == 50)
    }
}
