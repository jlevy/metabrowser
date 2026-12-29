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
        #expect(action == .beginTracking(.init(initialDirection: .back)))
        if case .beginTracking(let plan) = action {
            #expect(plan.dampenMin == 0.0)
            #expect(plan.dampenMax == 1.0)
        }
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

    @Test func mayBeginResolvedProbeIsPreservedAcrossBeganForBothClearAndBlockedBoundaries() {
        var nav = SwipeNavigation()
        let started = nav.beginCandidate(
            generation: 1, availability: both, hasPreciseDeltas: true, hasMomentum: false, fromMayBegin: true)
        #expect(started)
        #expect(nav.hasPreparedMayBeginCandidate)
        nav.resolveProbe(.none, generation: 1)
        // Still prepared for `.began` even though the probe already resolved before motion started.
        #expect(nav.hasPreparedMayBeginCandidate)
        let action = nav.handleScroll(
            dx: 5.0, dy: 0.0, phase: .began, hasPreciseDeltas: true, hasMomentum: false, availability: both)
        #expect(action == .beginTracking(.init(initialDirection: .back)))

        // A `.mayBegin` pre-probe that resolves to `.blocked` also stays prepared until `.began`
        // consumes it and locks to `.contentScroll` without firing a duplicate probe.
        var blockedNav = SwipeNavigation()
        let blockedStarted = blockedNav.beginCandidate(
            generation: 2, availability: both, hasPreciseDeltas: true, hasMomentum: false, fromMayBegin: true)
        #expect(blockedStarted)
        blockedNav.resolveProbe(.blocked, generation: 2)
        #expect(blockedNav.hasPreparedMayBeginCandidate)
        let blockedBegan = blockedNav.handleScroll(
            dx: 0.0, dy: 0.0, phase: .began, hasPreciseDeltas: true, hasMomentum: false, availability: both)
        #expect(blockedBegan == .passThrough)
        #expect(!blockedNav.hasPreparedMayBeginCandidate)
        let blockedAfter = blockedNav.handleScroll(
            dx: 12.0, dy: 0.0, phase: .changed, hasPreciseDeltas: true, hasMomentum: false, availability: both)
        #expect(blockedAfter == .passThrough)
    }

    @Test func diagonalAndDownThenUpVerticalScrollingLockToContentScroll() {
        // Repeated diagonal events inside the former 38.7°–45° deadband lock immediately.
        var diagonal = SwipeNavigation()
        diagonal.beginCandidate(generation: 1, availability: both, hasPreciseDeltas: true, hasMomentum: false)
        diagonal.resolveProbe(.none, generation: 1)
        for _ in 0..<10 {
            let step = diagonal.handleScroll(
                dx: 10, dy: 9, phase: .changed, hasPreciseDeltas: true, hasMomentum: false, availability: both)
            #expect(step == .passThrough)
        }
        let bendHorizontal = diagonal.handleScroll(
            dx: 20, dy: 0, phase: .changed, hasPreciseDeltas: true, hasMomentum: false, availability: both)
        #expect(bendHorizontal == .passThrough)

        // Down-then-up vertical scrubbing accumulates unsigned magnitude and cannot cancel to 0.
        var scrub = SwipeNavigation()
        scrub.beginCandidate(generation: 2, availability: both, hasPreciseDeltas: true, hasMomentum: false)
        scrub.resolveProbe(.none, generation: 2)
        let down = scrub.handleScroll(
            dx: 1.0, dy: 1.8, phase: .changed, hasPreciseDeltas: true, hasMomentum: false, availability: both)
        #expect(down == .passThrough)
        let up = scrub.handleScroll(
            dx: 1.0, dy: -1.8, phase: .changed, hasPreciseDeltas: true, hasMomentum: false, availability: both)
        #expect(up == .passThrough)
        let afterScrub = scrub.handleScroll(
            dx: 20.0, dy: 0.0, phase: .changed, hasPreciseDeltas: true, hasMomentum: false, availability: both)
        #expect(afterScrub == .passThrough)
    }

    @Test func trackingPlanLocksOppositeDirectionAndIgnoresReversedDeltaAndOppositeSign() {
        // Pending +6 while probe in flight, probe resolves at left edge of wide scroller,
        // next event reverses to dx = -1: must lock to content scroll instead of tracking Forward.
        var reversed = SwipeNavigation()
        reversed.beginCandidate(generation: 1, availability: both, hasPreciseDeltas: true, hasMomentum: false)
        let pending = reversed.handleScroll(
            dx: 6.0, dy: 0.0, phase: .changed, hasPreciseDeltas: true, hasMomentum: false, availability: both)
        #expect(pending == .passThrough)
        reversed.resolveProbe(
            HorizontalScrollBoundary(canScrollLeft: false, canScrollRight: true, blocksOverscroll: false),
            generation: 1)
        let flip = reversed.handleScroll(
            dx: -1.0, dy: 0.0, phase: .changed, hasPreciseDeltas: true, hasMomentum: false, availability: both)
        #expect(flip == .passThrough)
        let follow = reversed.handleScroll(
            dx: -10.0, dy: 0.0, phase: .changed, hasPreciseDeltas: true, hasMomentum: false, availability: both)
        #expect(follow == .passThrough)

        // Once tracking Back, opposite-sign callbacks never show Forward or commit Forward.
        var nav = SwipeNavigation()
        nav.beginCandidate(generation: 2, availability: both, hasPreciseDeltas: true, hasMomentum: false)
        nav.resolveProbe(.none, generation: 2)
        let action = nav.handleScroll(
            dx: 6.0, dy: 0.0, phase: .changed, hasPreciseDeltas: true, hasMomentum: false, availability: both)
        guard case .beginTracking(let plan) = action else {
            Issue.record("expected beginTracking, got \(action)")
            return
        }
        #expect(plan.dampenMin == 0.0 && plan.dampenMax == 1.0)
        let wrongWay = nav.handleTracking(gestureAmount: -0.4, phase: .changed, isComplete: false)
        #expect(wrongWay.indicator == nil && wrongWay.commit == nil && !wrongWay.shouldStop)
        let wrongComplete = nav.handleTracking(gestureAmount: -1.0, phase: .none, isComplete: true)
        #expect(wrongComplete.indicator == nil && wrongComplete.commit == nil && wrongComplete.shouldStop)
    }

    @Test func rtlSwipeMappingMirrorsDirectionAndKeepsPhysicalBoundaryChecks() {
        let rtlBoth = SwipeNavigation.Availability(
            isSwipeTrackingEnabled: true, historyAvailable: true, canGoBack: true, canGoForward: true, isRTL: true)
        var nav = SwipeNavigation()
        nav.beginCandidate(generation: 1, availability: rtlBoth, hasPreciseDeltas: true, hasMomentum: false)
        // Right edge clear, left edge scrollable: pulling left (dx < 0) in RTL means Back.
        nav.resolveProbe(
            HorizontalScrollBoundary(canScrollLeft: true, canScrollRight: false, blocksOverscroll: false),
            generation: 1)
        let action = nav.handleScroll(
            dx: -6.0, dy: 0.0, phase: .changed, hasPreciseDeltas: true, hasMomentum: false, availability: rtlBoth)
        guard case .beginTracking(let plan) = action else {
            Issue.record("expected RTL Back beginTracking, got \(action)")
            return
        }
        #expect(plan.initialDirection == .back)
        #expect(plan.dampenMin == -1.0 && plan.dampenMax == 0.0)
        let mid = nav.handleTracking(gestureAmount: -0.5, phase: .changed, isComplete: false)
        #expect(mid.indicator == SwipeIndicatorState(direction: .back, progress: 0.5, armed: true, isVisible: true))
        let done = nav.handleTracking(gestureAmount: -1.0, phase: .none, isComplete: true)
        #expect(done.commit == .back && done.shouldStop)
    }

    @Test func stationaryAndReengagedTrackingClearsEndedAmountWithoutFalseCommit() {
        var nav = SwipeNavigation()
        nav.beginCandidate(generation: 1, availability: both, hasPreciseDeltas: true, hasMomentum: false)
        nav.resolveProbe(.none, generation: 1)
        _ = nav.handleScroll(
            dx: 6.0, dy: 0.0, phase: .changed, hasPreciseDeltas: true, hasMomentum: false, availability: both)

        _ = nav.handleTracking(gestureAmount: 0.4, phase: .ended, isComplete: false)
        let reengaged = nav.handleTracking(gestureAmount: 0.8, phase: .changed, isComplete: false)
        #expect(reengaged.commit == nil && !reengaged.shouldStop)
        let stationary = nav.handleTracking(gestureAmount: 0.8, phase: .stationary, isComplete: false)
        #expect(stationary.commit == nil && !stationary.shouldStop)
        let noneAfterReengage = nav.handleTracking(gestureAmount: 0.85, phase: .none, isComplete: false)
        #expect(noneAfterReengage.commit == nil && !noneAfterReengage.shouldStop)
    }

    @Test func swipeIndicatorPaletteMaintainsContrastAcrossModesAndAccents() {
        let pureWhite = SwipeIndicatorColor(red: 1.0, green: 1.0, blue: 1.0)
        let lightHudBase = SwipeIndicatorColor(red: 0.96, green: 0.96, blue: 0.96)
        let darkHudBase = SwipeIndicatorColor(red: 0.22, green: 0.22, blue: 0.23)
        // All 8 macOS System Settings accents, including macOS 26.5 pink/blue/red sRGB values.
        let accents: [(String, SwipeIndicatorColor)] = [
            ("graphite", SwipeIndicatorColor(red: 0.596, green: 0.596, blue: 0.596)),
            ("blue", SwipeIndicatorColor(red: 0.0, green: 0.478, blue: 1.0)),
            ("purple", SwipeIndicatorColor(red: 0.686, green: 0.322, blue: 0.871)),
            ("pink", SwipeIndicatorColor(red: 0.969, green: 0.310, blue: 0.620)),
            ("red", SwipeIndicatorColor(red: 1.0, green: 0.231, blue: 0.188)),
            ("orange", SwipeIndicatorColor(red: 1.0, green: 0.584, blue: 0.0)),
            ("yellow", SwipeIndicatorColor(red: 1.0, green: 0.80, blue: 0.0)),
            ("green", SwipeIndicatorColor(red: 0.204, green: 0.780, blue: 0.349)),
        ]

        // Light mode unarmed darkens the light HUD backdrop visibly against white pages.
        let lightIdle = SwipeIndicatorPalette.resolve(isDark: false, armed: false, accent: accents[0].1)
        let lightIdleSurface = lightIdle.tint.composited(over: lightHudBase)
        #expect(lightIdleSurface.relativeLuminance < lightHudBase.relativeLuminance - 0.25)

        for (name, accent) in accents {
            for isDark in [false, true] {
                let hudBase = isDark ? darkHudBase : lightHudBase
                let idle = SwipeIndicatorPalette.resolve(isDark: isDark, armed: false, accent: accent)
                let armed = SwipeIndicatorPalette.resolve(isDark: isDark, armed: true, accent: accent)
                let idleSurface = idle.tint.composited(over: hudBase)
                let armedSurface = armed.tint.composited(over: hudBase)
                let worstLightSurface = armed.tint.composited(over: pureWhite)

                // Neutral unarmed surfaces exceed text-grade 4.5:1; armed surfaces exceed
                // WCAG 2.1 SC 1.4.11's 3.0:1 non-text graphical icon contrast over both
                // HUD backdrops and worst-case pure white in light mode.
                #expect(
                    SwipeIndicatorColor.contrastRatio(idle.icon, idleSurface) >= 4.5,
                    "idle icon contrast too low for \(name) dark=\(isDark)")
                #expect(
                    SwipeIndicatorColor.contrastRatio(armed.icon, armedSurface) >= 3.0,
                    "armed icon contrast too low for \(name) dark=\(isDark)")
                if !isDark {
                    #expect(
                        SwipeIndicatorColor.contrastRatio(armed.icon, worstLightSurface) >= 3.0,
                        "armed icon contrast over white too low for \(name)")
                }
                #expect(
                    armed != idle,
                    "armed and idle palettes must remain visually distinct for \(name) dark=\(isDark)")
            }
        }
        // System blue keeps crisp white ink while bright yellow and borderline light-mode pink
        // switch to dark ink to preserve WCAG 3.0:1 contrast over white.
        #expect(SwipeIndicatorPalette.resolve(isDark: false, armed: true, accent: accents[1].1).icon.relativeLuminance > 0.9)
        #expect(SwipeIndicatorPalette.resolve(isDark: false, armed: true, accent: accents[3].1).icon.relativeLuminance < 0.05)
        #expect(SwipeIndicatorPalette.resolve(isDark: false, armed: true, accent: accents[6].1).icon.relativeLuminance < 0.05)

        // Chromatic-spread threshold (0.08): near-neutral falls back to Graphite, chromatic tints directly.
        let nearNeutral = SwipeIndicatorColor(red: 0.50, green: 0.54, blue: 0.57)
        let chromatic = SwipeIndicatorColor(red: 0.50, green: 0.54, blue: 0.59)
        #expect(
            SwipeIndicatorPalette.resolve(isDark: false, armed: true, accent: nearNeutral)
                == SwipeIndicatorPalette.resolve(isDark: false, armed: true, accent: accents[0].1))
        #expect(
            SwipeIndicatorPalette.resolve(isDark: false, armed: true, accent: chromatic).tint.blue == chromatic.blue)

        // Out-of-range P3 extended sRGB / non-finite channels clamp cleanly to 0...1.
        let clamped = SwipeIndicatorColor(red: -0.25, green: 1.4, blue: .nan, alpha: .infinity)
        #expect(clamped == SwipeIndicatorColor(red: 0, green: 1, blue: 0, alpha: 1))
        let ratio = SwipeIndicatorColor.contrastRatio(clamped, pureWhite)
        #expect(ratio.isFinite && ratio >= 1.0 && ratio <= 21.0)
    }
}
