import AppKit
import Foundation
import Testing
@testable import Metabrowser
@testable import ShellCore
@testable import ShellViews

@Suite struct NativeChromeStyleTests {
    @Test func disabledControlsNeverShowHoverPlateOrPointingHandCursor() {
        for hovered in [false, true] {
            for pressed in [false, true] {
                for menuOpen in [false, true] {
                    let state = NativeChromeStyle.controlState(
                        enabled: false, hovered: hovered, pressed: pressed, menuOpen: menuOpen)
                    #expect(state == .disabled)
                    #expect(!NativeChromeStyle.showsHoverPlate(for: state))
                    #expect(!NativeChromeStyle.isPressedPlate(for: state))
                    #expect(NativeChromeStyle.inkRole(for: state) == .disabled)
                }
            }
        }
        #expect(!NativeChromeStyle.showsPointingHandCursor(enabled: false))
        #expect(NativeChromeStyle.showsPointingHandCursor(enabled: true))
    }

    @Test func enabledControlStatePrioritizesPressedOverMenuOpenOverHoveredOverIdle() {
        #expect(
            NativeChromeStyle.controlState(enabled: true, hovered: false, pressed: false, menuOpen: false) == .idle)
        #expect(
            NativeChromeStyle.controlState(enabled: true, hovered: true, pressed: false, menuOpen: false) == .hovered)
        #expect(
            NativeChromeStyle.controlState(enabled: true, hovered: true, pressed: false, menuOpen: true) == .menuOpen)
        #expect(
            NativeChromeStyle.controlState(enabled: true, hovered: true, pressed: true, menuOpen: true) == .pressed)

        #expect(!NativeChromeStyle.showsHoverPlate(for: .idle))
        #expect(NativeChromeStyle.showsHoverPlate(for: .hovered))
        #expect(NativeChromeStyle.showsHoverPlate(for: .menuOpen))
        #expect(NativeChromeStyle.showsHoverPlate(for: .pressed))
        #expect(!NativeChromeStyle.isPressedPlate(for: .hovered))
        #expect(!NativeChromeStyle.isPressedPlate(for: .menuOpen))
        #expect(NativeChromeStyle.isPressedPlate(for: .pressed))

        #expect(NativeChromeStyle.inkRole(for: .idle) == .resting)
        #expect(NativeChromeStyle.inkRole(for: .hovered) == .active)
        #expect(NativeChromeStyle.inkRole(for: .menuOpen) == .active)
        #expect(NativeChromeStyle.inkRole(for: .pressed) == .active)
    }

    @Test func transitionDurationsRespectReduceMotionAndPressCrispness() {
        #expect(NativeChromeStyle.transitionDuration(from: .idle, to: .hovered, reduceMotion: false)
            == NativeChromeStyle.hoverTransitionDuration)
        #expect(NativeChromeStyle.transitionDuration(from: .hovered, to: .idle, reduceMotion: false)
            == NativeChromeStyle.hoverTransitionDuration)
        #expect(NativeChromeStyle.transitionDuration(from: .hovered, to: .pressed, reduceMotion: false)
            == NativeChromeStyle.pressTransitionDuration)
        #expect(NativeChromeStyle.pressTransitionDuration < NativeChromeStyle.hoverTransitionDuration)
        #expect(NativeChromeStyle.transitionDuration(from: .hovered, to: .hovered, reduceMotion: false) == 0)

        for (from, to): (NativeChromeStyle.ControlState, NativeChromeStyle.ControlState) in [
            (.idle, .hovered), (.hovered, .pressed), (.pressed, .idle), (.idle, .menuOpen),
        ] {
            #expect(NativeChromeStyle.transitionDuration(from: from, to: to, reduceMotion: true) == 0)
        }
    }
}

@Suite struct NativeChromeControlsTests {
    @Test func everyTitleBarControlSharesOneRoundedCornerRadiusAndSmoothPlate() throws {
        let markController = TitleBarMarkController()
        let mark = markController.button
        let bar = NavigationTitleBar(trailingView: mark)
        bar.chooser.chooser = { NSMenu() }
        bar.update(
            FolderNavigationState(url: URL(string: "http://127.0.0.1:8457/view/")!, back: true, forward: true))

        let plates: [ChromeHoverPlate] = [
            bar.chooser.hoverPlate,
            bar.back.hoverPlate,
            bar.forward.hoverPlate,
            bar.copy.hoverPlate,
            bar.openInBrowser.hoverPlate,
            mark.hoverPlate,
        ]
        for plate in plates {
            #expect(plate.cornerRadius == NativeChromeStyle.cornerRadius)
            #expect(plate.layer?.cornerRadius == NativeChromeStyle.cornerRadius)
            #expect(plate.layer?.cornerCurve == .continuous)
        }
        #expect(TitleBarMarkLayout.highlightCornerRadius == NativeChromeStyle.cornerRadius)
    }

    @Test func titleBarHoverPlatesShareHeightAndVerticalAlignmentByConstruction() throws {
        for barHeight: CGFloat in [28, 32] {
            let mark = TitleBarMarkController().button
            mark.frame = NSRect(x: 0, y: 0, width: mark.frame.width, height: barHeight)
            let bar = NavigationTitleBar(trailingView: mark)
            bar.frame = NSRect(x: 0, y: 0, width: 640, height: barHeight)
            bar.chooser.chooser = { NSMenu() }
            bar.chooser.show(
                WindowTitle(FolderIdentity.localFolder(URL(filePath: "/tmp/metabrowser"))),
                representing: URL(filePath: "/tmp/metabrowser"))
            bar.update(
                FolderNavigationState(url: URL(string: "http://127.0.0.1:8457/view/")!, back: true, forward: true))
            mark.layoutSubtreeIfNeeded()
            bar.layoutSubtreeIfNeeded()

            let chooserPlateInBar = bar.chooser.convert(bar.chooser.hoverPlateController.plateView.frame, to: bar)
            let markPlate = mark.hoverPlateController.plateView.frame
            let expectedMinY = (barHeight - NativeChromeStyle.titleBarControlHeight) / 2
            let expectedMidY = barHeight / 2

            let plateRects: [(String, NSRect)] = [
                ("chooser", chooserPlateInBar),
                ("back", bar.back.frame),
                ("forward", bar.forward.frame),
                ("copy", bar.copy.frame),
                ("openInBrowser", bar.openInBrowser.frame),
                ("mark", markPlate),
            ]
            for (name, rect) in plateRects {
                #expect(
                    rect.height == NativeChromeStyle.titleBarControlHeight,
                    "\(name) hover plate height should match NativeChromeStyle.titleBarControlHeight")
                #expect(abs(rect.minY - expectedMinY) <= 0.5, "\(name) hover plate minY should align")
                #expect(abs(rect.midY - expectedMidY) <= 0.5, "\(name) hover plate midY should align")
            }
            #expect(markPlate.height == bar.openInBrowser.frame.height)
            #expect(markPlate.minY == bar.openInBrowser.frame.minY)
            #expect(markPlate.maxY == bar.openInBrowser.frame.maxY)
            #expect(bar.copy.frame.width == NativeChromeStyle.titleBarControlHeight)
        }
    }

    @Test func titleBarControlsRefuseFirstResponderAndSuppressFocusRings() throws {
        let mark = TitleBarMarkController().button
        let bar = NavigationTitleBar(trailingView: mark)
        bar.chooser.chooser = { NSMenu() }
        bar.update(
            FolderNavigationState(url: URL(string: "http://127.0.0.1:8457/view/")!, back: true, forward: true))

        // Every frameless ChromeButton refuses first responder and suppresses focus rings.
        let findBar = FindBar()
        let chromeButtons: [ChromeButton] = [
            bar.back, bar.forward, bar.copy, bar.openInBrowser,
            findBar.previousButton, findBar.nextButton,
        ]
        for button in chromeButtons {
            #expect(button.refusesFirstResponder)
            #expect(button.focusRingType == .none)
            #expect(!button.acceptsFirstResponder)
            #expect(!button.becomeFirstResponder())
        }
        let allTitleBarControls: [NSView] = [
            bar.chooser, bar.back, bar.forward, bar.copy, bar.openInBrowser, mark,
        ]
        for control in allTitleBarControls {
            #expect(!control.acceptsFirstResponder)
            #expect(!control.becomeFirstResponder())
            #expect(control.focusRingType == .none)
        }

        // Regular dialog/form push buttons keep standard AppKit focusability.
        let dialogPush = ChromePushButton(title: "Save", target: nil, action: nil)
        #expect(!dialogPush.refusesFirstResponder)
        #expect(dialogPush.focusRingType == .default)
    }

    @Test func hoverPlateAnimationsSurviveDoubleSyncHighlightDisableMenuCloseAndMidFlightReversal() throws {
        let button = ChromeButton(frame: NSRect(x: 0, y: 0, width: 28, height: 22))
        button.hoverPlate.reduceMotionOverride = false

        // Hover enter installs an ease-out backgroundColor animation.
        button.mouseEntered(with: NSEvent())
        #expect(button.layer?.animation(forKey: "chromeHoverPlate") != nil)

        // Mid-flight reversal (hover -> exit) replaces cleanly without calling removeAnimation first.
        button.mouseExited(with: NSEvent())
        #expect(button.layer?.animation(forKey: "chromeHoverPlate") != nil)

        // highlight(false) clears hover and calls syncChromeState twice; animation must survive.
        button.mouseEntered(with: NSEvent())
        button.highlight(true)
        #expect(button.layer?.animation(forKey: "chromeHoverPlate") != nil)
        button.highlight(false)
        #expect(button.layer?.animation(forKey: "chromeHoverPlate") != nil)

        // Disabling while hovered clears hover and calls syncChromeState; animation must survive.
        button.mouseEntered(with: NSEvent())
        button.isEnabled = false
        #expect(button.layer?.animation(forKey: "chromeHoverPlate") != nil)

        // Opening and closing menu: closing clears menuOpen and must keep its exit animation alive.
        button.isEnabled = true
        button.isMenuOpen = true
        #expect(button.layer?.animation(forKey: "chromeHoverPlate") != nil)
        button.isMenuOpen = false
        #expect(button.layer?.animation(forKey: "chromeHoverPlate") != nil)

        // Re-attaching the same layer must never strip an active animation.
        button.hoverPlate.attach(to: button.layer)
        #expect(button.layer?.animation(forKey: "chromeHoverPlate") != nil)

        // Redundant animated sync to the same state/color must not strip an active animation.
        button.syncChromeState(animated: true)
        #expect(button.layer?.animation(forKey: "chromeHoverPlate") != nil)
    }

    @Test func backAndForwardArrowsSuppressHoverAndPointerWhenDisabledAndAnimateWhenEnabled() throws {
        let mark = TitleBarMarkController().button
        let bar = NavigationTitleBar(trailingView: mark)
        let back = bar.back
        let forward = bar.forward

        // Disabled by default (no history): no hover plate, no pointing-hand cursor, tertiary ink.
        #expect(!back.isEnabled && !forward.isEnabled)
        #expect(!back.showsPointingHandCursor && !forward.showsPointingHandCursor)
        #expect(back.chromeControlState == .disabled)
        #expect(back.contentTintColor == .tertiaryLabelColor)
        #expect(back.hoverPlate.targetColor.alpha == 0)

        back.mouseEntered(with: NSEvent())
        #expect(!back.isHovered)
        #expect(back.chromeControlState == .disabled)
        #expect(back.hoverPlate.targetColor.alpha == 0)

        // Enable Back only: Back gains pointing-hand cursor and rounded hover plate; Forward stays disabled.
        bar.update(FolderNavigationState(url: URL(string: "http://127.0.0.1:8457/")!, back: true, forward: false))
        #expect(back.showsPointingHandCursor)
        #expect(!forward.showsPointingHandCursor)
        #expect(back.chromeControlState == .idle)
        #expect(back.contentTintColor == .secondaryLabelColor)

        back.mouseEntered(with: NSEvent())
        #expect(back.isHovered)
        #expect(back.chromeControlState == .hovered)
        #expect(back.contentTintColor == .labelColor)
        #expect(back.hoverPlate.targetColor.alpha > 0)

        // Hiding a hovered button clears hover immediately.
        back.isHidden = true
        #expect(!back.isHovered)
        #expect(back.hoverPlate.targetColor.alpha == 0)
        back.isHidden = false

        // History menu open keeps plate lit and clears hover cleanly once dismissed.
        back.isMenuOpen = true
        #expect(back.chromeControlState == .menuOpen)
        #expect(!back.isHovered)
        #expect(back.hoverPlate.targetColor.alpha > 0)
        back.isMenuOpen = false
        #expect(back.chromeControlState == .idle)
        #expect(back.hoverPlate.targetColor.alpha == 0)

        // Becoming disabled while hovered clears hover and plate immediately.
        back.mouseEntered(with: NSEvent())
        #expect(back.isHovered && back.hoverPlate.targetColor.alpha > 0)
        back.isEnabled = false
        #expect(!back.isHovered)
        #expect(!back.showsPointingHandCursor)
        #expect(back.chromeControlState == .disabled)
        #expect(back.hoverPlate.targetColor.alpha == 0)

        // Right-click and Control-click clear hover before opening history menu.
        back.isEnabled = true
        var historyOpened = 0
        back.openHistory = { historyOpened += 1 }
        back.mouseEntered(with: NSEvent())
        #expect(back.isHovered)
        let rightDown = try #require(NSEvent.mouseEvent(
            with: .rightMouseDown, location: .zero, modifierFlags: [], timestamp: 0,
            windowNumber: 0, context: nil, eventNumber: 1, clickCount: 1, pressure: 1))
        back.rightMouseDown(with: rightDown)
        #expect(historyOpened == 1)
        #expect(!back.isHovered)

        back.mouseEntered(with: NSEvent())
        #expect(back.isHovered)
        let controlDown = try #require(NSEvent.mouseEvent(
            with: .leftMouseDown, location: .zero, modifierFlags: [.control], timestamp: 0,
            windowNumber: 0, context: nil, eventNumber: 2, clickCount: 1, pressure: 1))
        back.mouseDown(with: controlDown)
        #expect(historyOpened == 2)
        #expect(!back.isHovered)
    }

    @Test func disablingHighlightedChromeButtonsClearsHighlightAndSuppressesSecondaryCellHighlight() throws {
        let chrome = ChromeButton(frame: NSRect(x: 0, y: 0, width: 28, height: 22))
        let chromeCell = try #require(chrome.cell as? NSButtonCell)
        #expect(chromeCell.highlightsBy.isEmpty)

        chrome.highlight(true)
        #expect(chrome.isHighlighted)
        #expect(chrome.chromeControlState == .pressed)
        chrome.isEnabled = false
        #expect(!chrome.isHighlighted, "disabling a highlighted ChromeButton must clear isHighlighted immediately")
        #expect(!chrome.isHovered)
        #expect(chrome.chromeControlState == .disabled)
        #expect(chrome.hoverPlate.targetColor.alpha == 0)

        let arrow = NavigationArrow(.back)
        let arrowCell = try #require(arrow.cell as? NSButtonCell)
        #expect(arrowCell.highlightsBy.isEmpty)
        arrow.isEnabled = true
        arrow.highlight(true)
        #expect(arrow.isHighlighted)
        #expect(arrow.contentTintColor == .labelColor)
        #expect(arrow.contentTintColor != .controlAccentColor)
        arrow.isEnabled = false
        #expect(!arrow.isHighlighted)
        #expect(arrow.contentTintColor == .tertiaryLabelColor)
        #expect(arrow.hoverPlate.targetColor.alpha == 0)

        let push = ChromePushButton(title: "Apply", target: nil, action: nil)
        push.highlight(true)
        #expect(push.isHighlighted)
        #expect(push.chromeControlState == .pressed)
        push.isEnabled = false
        #expect(!push.isHighlighted, "disabling a highlighted ChromePushButton must clear isHighlighted immediately")
        #expect(!push.isHovered)
        #expect(push.chromeControlState == .disabled)
        #expect(push.hoverPlate.targetColor.alpha == 0)
    }

    @Test func titleBarChooserGatesPointerCursorAndHoverOnChooserAvailability() {
        let mark = TitleBarMarkController().button
        let title = TitleBarTitleView(trailingView: mark)
        #expect(!title.showsPointingHandCursor)
        #expect(title.chromeControlState == .disabled)

        title.mouseEntered(with: NSEvent())
        #expect(!title.isHovered)
        #expect(title.hoverPlate.targetColor.alpha == 0)

        title.chooser = { NSMenu() }
        #expect(title.showsPointingHandCursor)
        #expect(title.chromeControlState == .idle)

        title.mouseEntered(with: NSEvent())
        #expect(title.isHovered)
        #expect(title.chromeControlState == .hovered)
        #expect(title.hoverPlate.targetColor.alpha > 0)

        title.chooser = nil
        #expect(!title.showsPointingHandCursor)
        #expect(!title.isHovered)
        #expect(title.hoverPlate.targetColor.alpha == 0)
    }

    @Test func hoverPlateAdaptsAcrossLightDarkHighContrastAndReduceMotion() throws {
        let layer = CALayer()
        let plate = ChromeHoverPlate(layer: layer)
        let light = try #require(NSAppearance(named: .aqua))
        let dark = try #require(NSAppearance(named: .darkAqua))
        let highContrastLight = try #require(NSAppearance(named: .accessibilityHighContrastAqua))
        let highContrastDark = try #require(NSAppearance(named: .accessibilityHighContrastDarkAqua))

        plate.apply(state: .hovered, appearance: light, animated: true, reduceMotion: false)
        #expect(plate.lastAnimationDuration == NativeChromeStyle.hoverTransitionDuration)
        let lightHover = try #require(NSColor(cgColor: plate.targetColor)?.usingColorSpace(.sRGB))

        plate.apply(state: .pressed, appearance: light, animated: true, reduceMotion: false)
        #expect(plate.lastAnimationDuration == NativeChromeStyle.pressTransitionDuration)
        let lightPressed = try #require(NSColor(cgColor: plate.targetColor)?.usingColorSpace(.sRGB))
        #expect(lightPressed.alphaComponent > lightHover.alphaComponent)

        plate.refreshAppearance(dark)
        #expect(plate.lastAnimationDuration == 0)
        let darkPressed = try #require(NSColor(cgColor: plate.targetColor)?.usingColorSpace(.sRGB))
        // Light mode hover fill is dark translucent ink; dark mode fill is light translucent ink.
        #expect(lightHover.redComponent < 0.5)
        #expect(darkPressed.redComponent > 0.5)
        #expect(darkPressed.alphaComponent > 0)

        // High-contrast appearances resolve cleanly with non-zero contrast fills.
        plate.refreshAppearance(highContrastLight)
        let hcLight = try #require(NSColor(cgColor: plate.targetColor)?.usingColorSpace(.sRGB))
        #expect(hcLight.redComponent < 0.5 && hcLight.alphaComponent > 0)
        plate.refreshAppearance(highContrastDark)
        let hcDark = try #require(NSColor(cgColor: plate.targetColor)?.usingColorSpace(.sRGB))
        #expect(hcDark.redComponent > 0.5 && hcDark.alphaComponent > 0)

        plate.apply(state: .idle, appearance: dark, animated: true, reduceMotion: true)
        #expect(plate.lastAnimationDuration == 0)
        #expect(plate.targetColor.alpha == 0)
    }

    @Test func chromeButtonTitleAndFontMutationsResyncAttributedTitle() {
        let button = ChromeButton(frame: NSRect(x: 0, y: 0, width: 100, height: 24))
        button.title = "Copy Link"
        #expect(button.attributedTitle.string == "Copy Link")
        button.title = "Copied"
        #expect(button.attributedTitle.string == "Copied")
        let customFont = NSFont.systemFont(ofSize: 11, weight: .medium)
        button.font = customFont
        let appliedFont = button.attributedTitle.attribute(.font, at: 0, effectiveRange: nil) as? NSFont
        #expect(appliedFont == customFont)
    }

    @Test func findBarPushButtonProminenceAlignmentAndExternalLinksHonorSharedChrome() throws {
        let findBar = FindBar()
        #expect(findBar.previousButton.hoverPlate.cornerRadius == NativeChromeStyle.cornerRadius)
        #expect(findBar.nextButton.hoverPlate.cornerRadius == NativeChromeStyle.cornerRadius)
        #expect(findBar.doneButton.hoverPlate.cornerRadius == NativeChromeStyle.smallControlCornerRadius)
        #expect(findBar.previousButton.showsPointingHandCursor)
        #expect(findBar.doneButton.showsPointingHandCursor)

        let push = FixedWidthPushButton(title: "Refresh", target: nil, action: nil)
        push.frame = NSRect(origin: .zero, size: push.intrinsicContentSize)
        push.layoutSubtreeIfNeeded()
        #expect(push.showsPointingHandCursor)
        #expect(!push.isProminent)
        #expect(push.hoverPlate.fillStyle == .standard)
        // Hover plate lives strictly in its alignment-rect subview, never on NSButton.layer.
        #expect(push.hoverPlate.layer === push.hoverPlateView.layer)
        #expect(push.hoverPlate.layer !== push.layer)
        #expect(push.hoverPlateView.frame == push.alignmentRect(forFrame: push.bounds))

        // Setting Return keyEquivalent marks a push button prominent and switches fillStyle.
        push.keyEquivalent = "\r"
        #expect(push.isProminent)
        #expect(push.hoverPlate.fillStyle == .prominentOverlay)
        push.keyEquivalent = ""
        #expect(!push.isProminent)
        #expect(push.hoverPlate.fillStyle == .standard)

        push.mouseEntered(with: NSEvent())
        #expect(push.isHovered)
        #expect(push.hoverPlate.targetColor.alpha > 0)
        push.isEnabled = false
        #expect(!push.isHovered)
        #expect(!push.showsPointingHandCursor)
        #expect(push.hoverPlate.targetColor.alpha == 0)

        let link = ExternalLinkButton(
            title: "Docs", destination: URL(string: "https://metabrowser.dev/docs/")!, font: SettingsTypography.bodyNSFont)
        link.reduceMotionOverride = false
        #expect(link.showsPointingHandCursor)
        link.highlight(true)
        #expect(link.layer?.animation(forKey: "externalLinkOpacity") != nil)
        link.highlight(false)
        #expect(link.layer?.animation(forKey: "externalLinkOpacity") != nil)
        link.isEnabled = false
        #expect(!link.showsPointingHandCursor)
        link.setHovered(true)
        #expect(!link.isHovered)
        let disabledUnderline = link.attributedTitle.attribute(.underlineStyle, at: 0, effectiveRange: nil) as? Int ?? 0
        #expect(disabledUnderline == 0)

        let pointer = PointerCursorView()
        #expect(pointer.showsPointingHandCursor)
        pointer.isCursorEnabled = false
        #expect(!pointer.showsPointingHandCursor)
        #expect(pointer.hitTest(.zero) == nil)
    }

    /// Strips `//` line comments and nested `/* ... */` block comments while preserving
    /// string literals (such as `"https://..."`) so URLs inside strings never truncate code.
    private static func stripSwiftComments(_ source: String) -> String {
        let chars = Array(source)
        var out = ""
        out.reserveCapacity(chars.count)
        var i = 0
        var blockCommentDepth = 0
        var inLineComment = false
        var stringHashes: Int?
        var stringIsMultiline = false

        while i < chars.count {
            let c = chars[i]
            let next: Character? = i + 1 < chars.count ? chars[i + 1] : nil

            if inLineComment {
                if c == "\n" {
                    inLineComment = false
                    out.append(c)
                }
                i += 1
                continue
            }

            if blockCommentDepth > 0 {
                if c == "/", next == "*" {
                    blockCommentDepth += 1
                    i += 2
                } else if c == "*", next == "/" {
                    blockCommentDepth -= 1
                    i += 2
                } else {
                    if c == "\n" { out.append(c) }
                    i += 1
                }
                continue
            }

            if let hashes = stringHashes {
                out.append(c)
                if c == "\\", hashes == 0, i + 1 < chars.count {
                    out.append(chars[i + 1])
                    i += 2
                    continue
                }
                if c == "\"" {
                    let quoteCount = stringIsMultiline ? 3 : 1
                    if i + quoteCount <= chars.count,
                        (0..<quoteCount).allSatisfy({ chars[i + $0] == "\"" })
                    {
                        let afterQuotes = i + quoteCount
                        if afterQuotes + hashes <= chars.count,
                            (0..<hashes).allSatisfy({ chars[afterQuotes + $0] == "#" })
                        {
                            for k in 1..<(quoteCount + hashes) { out.append(chars[i + k]) }
                            i += quoteCount + hashes
                            stringHashes = nil
                            stringIsMultiline = false
                            continue
                        }
                    }
                }
                i += 1
                continue
            }

            if c == "/", next == "/" {
                inLineComment = true
                i += 2
                continue
            }
            if c == "/", next == "*" {
                blockCommentDepth = 1
                i += 2
                continue
            }
            if c == "#" || c == "\"" {
                var hashCount = 0
                var scan = i
                while scan < chars.count, chars[scan] == "#" {
                    hashCount += 1
                    scan += 1
                }
                if scan < chars.count, chars[scan] == "\"" {
                    let multiline = scan + 2 < chars.count && chars[scan + 1] == "\"" && chars[scan + 2] == "\""
                    let quoteCount = multiline ? 3 : 1
                    for k in i..<(scan + quoteCount) { out.append(chars[k]) }
                    i = scan + quoteCount
                    stringHashes = hashCount
                    stringIsMultiline = multiline
                    continue
                }
            }

            out.append(c)
            i += 1
        }
        return out
    }

    @Test func swiftCommentStripperPreservesURLStringLiteralsAndStripsLineAndNestedBlockComments() {
        let sample = """
            let url = "https://metabrowser.dev/docs/" // trailing comment
            let raw = #"https://example.com /* not a comment */"#
            /* outer /* nested */ comment */ let after = Button("x") {}
            """
        let stripped = Self.stripSwiftComments(sample)
        #expect(stripped.contains("\"https://metabrowser.dev/docs/\""))
        #expect(!stripped.contains("trailing comment"))
        #expect(stripped.contains("/* not a comment */"))
        #expect(!stripped.contains("outer"))
        #expect(stripped.contains("Button(\"x\")"))
    }

    /// Consistency by construction: every SwiftUI button goes through `NativePushButton` /
    /// `CopyActionButton`, every external link goes through `ExternalLink`, every AppKit
    /// button goes through `ChromeButton` / `ChromePushButton` / `ExternalLinkButton`,
    /// no source calls `NSCursor.push()`/`pop()`, and title-bar views contain no ad-hoc
    /// `NSBezierPath` hover-box drawing.
    @Test func nativeControlsEnforceConsistencyByConstructionAcrossSources() throws {
        let packageRoot = URL(filePath: #filePath)
            .deletingLastPathComponent()
            .deletingLastPathComponent()
            .deletingLastPathComponent()
        let appSources = packageRoot.appending(path: "Sources/Metabrowser")
        let viewSources = packageRoot.appending(path: "Sources/ShellViews")

        func swiftFiles(in directory: URL) -> [URL] {
            FileManager.default.enumerator(at: directory, includingPropertiesForKeys: nil)?
                .compactMap { $0 as? URL }
                .filter { $0.pathExtension == "swift" } ?? []
        }

        func codeLines(of file: URL) -> String {
            guard let source = try? String(contentsOf: file, encoding: .utf8) else { return "" }
            return Self.stripSwiftComments(source)
        }

        let allAppFiles = swiftFiles(in: appSources)
        let allViewFiles = swiftFiles(in: viewSources)
        #expect(!allAppFiles.isEmpty, "expected Swift sources under Sources/Metabrowser")
        #expect(!allViewFiles.isEmpty, "expected Swift sources under Sources/ShellViews")
        let allUIFiles = allAppFiles + allViewFiles

        let bareLinkPattern = try Regex(#"\bLink\s*\("#)
        let bareSwiftUIButtonPattern = try Regex(#"\bButton\s*[\(\{]"#)
        let bareNSButtonInitPattern = try Regex(#"\bNSButton\s*\("#)
        let directNSButtonSubclassPattern = try Regex(#"\bclass\s+\w+\s*:\s*NSButton\b"#)
        let cursorPushPopPattern = try Regex(#"NSCursor\.(\w+\.)?(push|pop)\s*\("#)
        let adHocHoverBezierPattern = try Regex(#"NSBezierPath\s*\(\s*roundedRect:"#)

        let linkOffenders = allUIFiles.filter { file in
            file.lastPathComponent != "ExternalLink.swift"
                && codeLines(of: file).contains(bareLinkPattern)
        }
        #expect(
            linkOffenders.isEmpty,
            "Use ExternalLink instead of bare Link in \(linkOffenders.map(\.lastPathComponent))")

        let buttonOffenders = allUIFiles.filter { file in
            codeLines(of: file).contains(bareSwiftUIButtonPattern)
        }
        #expect(
            buttonOffenders.isEmpty,
            "Use NativePushButton instead of bare SwiftUI Button in \(buttonOffenders.map(\.lastPathComponent))")

        let nsButtonOffenders = allUIFiles.filter { file in
            !["ChromeButton.swift", "ExternalLink.swift"].contains(file.lastPathComponent)
                && codeLines(of: file).contains(bareNSButtonInitPattern)
        }
        #expect(
            nsButtonOffenders.isEmpty,
            "Use ChromeButton or ChromePushButton instead of bare NSButton in \(nsButtonOffenders.map(\.lastPathComponent))")

        let nsButtonSubclassOffenders = allUIFiles.filter { file in
            !["ChromeButton.swift", "ExternalLink.swift"].contains(file.lastPathComponent)
                && codeLines(of: file).contains(directNSButtonSubclassPattern)
        }
        #expect(
            nsButtonSubclassOffenders.isEmpty,
            "Subclass ChromeButton or ChromePushButton instead of NSButton in \(nsButtonSubclassOffenders.map(\.lastPathComponent))")

        let cursorLeakOffenders = allUIFiles.filter { file in
            codeLines(of: file).contains(cursorPushPopPattern)
        }
        #expect(
            cursorLeakOffenders.isEmpty,
            "Use resetCursorRects()/cursorUpdate instead of NSCursor.push/pop in \(cursorLeakOffenders.map(\.lastPathComponent))")

        let titleBarFiles = allAppFiles.filter {
            ["NavigationTitleBar.swift", "TitleBarMark.swift", "TitleAccessory.swift"].contains($0.lastPathComponent)
        }
        let adHocHoverOffenders = titleBarFiles.filter { file in
            codeLines(of: file).contains(adHocHoverBezierPattern)
        }
        #expect(
            adHocHoverOffenders.isEmpty,
            "Route title-bar hover fills through ChromeButton/ChromeHoverPlateController in \(adHocHoverOffenders.map(\.lastPathComponent))")

        let titleBarFocusTheftPattern = try Regex(#"\bmakeFirstResponder\s*\("#)
        let focusTheftOffenders = titleBarFiles.filter { file in
            codeLines(of: file).contains(titleBarFocusTheftPattern)
        }
        #expect(
            focusTheftOffenders.isEmpty,
            "Title-bar controls must never steal keyboard focus via makeFirstResponder in \(focusTheftOffenders.map(\.lastPathComponent))")
    }
}
