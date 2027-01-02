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

    @Test func hoverPlateAdaptsDynamicallyAcrossLightAndDarkAppearancesAndReduceMotion() throws {
        let layer = CALayer()
        let plate = ChromeHoverPlate(layer: layer)
        let light = try #require(NSAppearance(named: .aqua))
        let dark = try #require(NSAppearance(named: .darkAqua))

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

        plate.apply(state: .idle, appearance: dark, animated: true, reduceMotion: true)
        #expect(plate.lastAnimationDuration == 0)
        #expect(plate.targetColor.alpha == 0)
    }

    @Test func findBarWebPanePushButtonsAndExternalLinksHonorEnablementAndSharedChrome() throws {
        let findBar = FindBar()
        #expect(findBar.previousButton.hoverPlate.cornerRadius == NativeChromeStyle.cornerRadius)
        #expect(findBar.nextButton.hoverPlate.cornerRadius == NativeChromeStyle.cornerRadius)
        #expect(findBar.doneButton.hoverPlate.cornerRadius == NativeChromeStyle.smallControlCornerRadius)
        #expect(findBar.previousButton.showsPointingHandCursor)
        #expect(findBar.doneButton.showsPointingHandCursor)

        let push = FixedWidthPushButton(title: "Refresh", target: nil, action: nil)
        #expect(push.showsPointingHandCursor)
        push.mouseEntered(with: NSEvent())
        #expect(push.isHovered)
        #expect(push.hoverPlate.targetColor.alpha > 0)
        push.isEnabled = false
        #expect(!push.isHovered)
        #expect(!push.showsPointingHandCursor)
        #expect(push.hoverPlate.targetColor.alpha == 0)

        let link = ExternalLinkButton(
            title: "Docs", destination: URL(string: "https://metabrowser.dev/docs/")!, font: SettingsTypography.bodyNSFont)
        #expect(link.showsPointingHandCursor)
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
            return source
                .split(separator: "\n", omittingEmptySubsequences: false)
                .map { line in
                    if let commentRange = line.range(of: "//") {
                        return String(line[..<commentRange.lowerBound])
                    }
                    return String(line)
                }
                .joined(separator: "\n")
        }

        let allAppFiles = swiftFiles(in: appSources)
        let allViewFiles = swiftFiles(in: viewSources)
        let allUIFiles = allAppFiles + allViewFiles

        let bareLinkPattern = try Regex(#"\bLink\s*\("#)
        let bareSwiftUIButtonPattern = try Regex(#"\bButton\s*\("#)
        let bareNSButtonInitPattern = try Regex(#"\bNSButton\s*\("#)
        let cursorPushPopPattern = try Regex(#"NSCursor\.(pointingHand\.)?(push|pop)\s*\("#)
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
    }
}
