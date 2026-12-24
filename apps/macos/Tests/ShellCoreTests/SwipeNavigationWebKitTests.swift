import AppKit
import Foundation
import Testing
import WebKit
@testable import Metabrowser
@testable import ShellCore
@testable import ShellViews

private final class SwipeProbeWatcher: NSObject, WKNavigationDelegate {
    var loaded = false
    func webView(_ webView: WKWebView, didFinish navigation: WKNavigation!) { loaded = true }
}

/// Real `WKWebView` and AppKit checks for native folder-page swipe navigation,
/// `HorizontalScrollProbe`, `SwipeIndicatorView`, `WebPane` isolation, and `⌘←`/`⌘→`
/// handling inside vs outside editable DOM fields.
@Suite(.serialized) struct SwipeNavigationWebKitTests {
    init() { ignoreSIGPIPELikeTheApp() }

    private let origin = URL(string: "http://127.0.0.1:8419/view/")!

    @Test func folderPageDisablesWebKitSwipeWhileWebPaneKeepsItEnabled() throws {
        let harness = try FolderWindowTests.Harness()
        defer { try? FileManager.default.removeItem(at: harness.directory) }
        let session = harness.session(try harness.folder("swipe-toggle"))
        let page = session.makePage(revealInFinder: { _ in })
        defer { page.close() }

        #expect(!page.webView.allowsBackForwardNavigationGestures)
        let webPane = WebConfiguration.makeWebPaneView(isInspectable: false)
        #expect(webPane.allowsBackForwardNavigationGestures)
    }

    @Test func horizontalScrollProbeDetectsBoundariesAndOverscrollOptOut() async throws {
        await runAppKitEventLoop()
        let configuration = WebConfiguration.make()
        configuration.websiteDataStore = .nonPersistent()
        let frame = NSRect(x: 0, y: 0, width: 600, height: 400)
        let webView = DropAwareWebView(frame: frame, configuration: configuration)
        let window = NSWindow(contentRect: frame, styleMask: [.titled], backing: .buffered, defer: false)
        window.isReleasedWhenClosed = false
        window.contentView = webView
        window.orderFront(nil)
        defer { window.close() }

        let watcher = SwipeProbeWatcher()
        webView.navigationDelegate = watcher
        let html = """
            <!doctype html>
            <body style="margin:0;overflow-x:hidden">
              <div id="plain" style="position:absolute;left:0;top:0;width:200px;height:120px">Plain</div>
              <div id="scroller" style="position:absolute;left:0;top:140px;width:200px;height:100px;overflow-x:auto">
                <div style="width:800px;height:80px">Wide table / diff</div>
              </div>
              <div id="contained" style="position:absolute;left:250px;top:0;width:200px;height:120px;overscroll-behavior-x:contain">
                Modal / Palette
              </div>
            </body>
            """
        webView.loadHTMLString(html, baseURL: origin)
        #expect(await eventually { watcher.loaded })

        func viewPoint(cssX: CGFloat, cssY: CGFloat) -> CGPoint {
            let zoom = CGFloat(webView.pageZoom)
            let x = cssX * zoom
            let y = webView.isFlipped ? cssY * zoom : webView.bounds.height - cssY * zoom
            return CGPoint(x: x, y: y)
        }

        // Plain non-scrollable area: clear in both directions.
        let plain = await HorizontalScrollProbe.probe(at: viewPoint(cssX: 40, cssY: 40), in: webView)
        #expect(plain == .none)

        // Wide scroller at left edge (scrollLeft == 0): can scroll right only.
        let atLeft = await HorizontalScrollProbe.probe(at: viewPoint(cssX: 40, cssY: 180), in: webView)
        #expect(!atLeft.canScrollLeft && atLeft.canScrollRight && !atLeft.blocksOverscroll)

        // Wide scroller scrolled mid-way: can scroll both ways.
        _ = try await webView.evaluateJavaScript("document.getElementById('scroller').scrollLeft = 200; true")
        let midway = await HorizontalScrollProbe.probe(at: viewPoint(cssX: 40, cssY: 180), in: webView)
        #expect(midway.canScrollLeft && midway.canScrollRight && !midway.blocksOverscroll)

        // Wide scroller at right edge: can scroll left only.
        _ = try await webView.evaluateJavaScript("(() => { const el = document.getElementById('scroller'); el.scrollLeft = el.scrollWidth; return true; })()")
        let atRight = await HorizontalScrollProbe.probe(at: viewPoint(cssX: 40, cssY: 180), in: webView)
        #expect(atRight.canScrollLeft && !atRight.canScrollRight && !atRight.blocksOverscroll)

        // Container with overscroll-behavior-x: contain opts out of swipe.
        let contained = await HorizontalScrollProbe.probe(at: viewPoint(cssX: 300, cssY: 40), in: webView)
        #expect(contained.blocksOverscroll)

        // Fractional zoom still resolves the right CSS coordinates.
        webView.pageZoom = 1.5
        let zoomedContained = await HorizontalScrollProbe.probe(at: viewPoint(cssX: 300, cssY: 40), in: webView)
        #expect(zoomedContained.blocksOverscroll)
    }

    @Test func commandArrowsNavigateOutsideInputsAndKeepCaretMotionInsideInputs() async throws {
        await runAppKitEventLoop()
        var received: [NavigationHistoryRequests.Direction] = []
        let requests = NavigationHistoryRequests { _, _, request in
            if case .commandArrow(let direction) = request {
                received.append(direction)
            }
        }
        let configuration = WebConfiguration.make(navigationHistory: requests)
        configuration.websiteDataStore = .nonPersistent()
        let frame = NSRect(x: 0, y: 0, width: 600, height: 400)
        let webView = DropAwareWebView(frame: frame, configuration: configuration)
        let window = NSWindow(contentRect: frame, styleMask: [.titled], backing: .buffered, defer: false)
        window.isReleasedWhenClosed = false
        window.contentView = webView
        window.makeKeyAndOrderFront(nil)
        window.makeFirstResponder(webView)
        defer { window.close() }

        let watcher = SwipeProbeWatcher()
        webView.navigationDelegate = watcher
        let html = """
            <!doctype html>
            <body>
              <div id="doc" tabindex="0">Readable page</div>
              <input id="field" type="text" value="hello world">
              <textarea id="area">line one</textarea>
              <div id="editable" contenteditable="true">editable prose</div>
            </body>
            """
        webView.loadHTMLString(html, baseURL: origin)
        #expect(await eventually { watcher.loaded })

        func sendCommandArrow(keyCode: UInt16, extraModifiers: NSEvent.ModifierFlags = []) throws {
            let scalar: UnicodeScalar = keyCode == NavigationKeyEquivalent.leftArrowKeyCode
                ? UnicodeScalar(NSLeftArrowFunctionKey)!
                : UnicodeScalar(NSRightArrowFunctionKey)!
            let chars = String(scalar)
            let flags = NSEvent.ModifierFlags([.command, .numericPad, .function]).union(extraModifiers)
            let event = try #require(NSEvent.keyEvent(
                with: .keyDown, location: .zero, modifierFlags: flags, timestamp: 0,
                windowNumber: window.windowNumber, context: nil, characters: chars,
                charactersIgnoringModifiers: chars, isARepeat: false, keyCode: keyCode))
            _ = webView.performKeyEquivalent(with: event)
        }

        // Non-editable document focus: ⌘← and ⌘→ fire commandArrow messages.
        _ = try await webView.evaluateJavaScript("document.getElementById('doc').focus(); true")
        try sendCommandArrow(keyCode: NavigationKeyEquivalent.leftArrowKeyCode)
        #expect(await eventually { received == [.back] })
        try sendCommandArrow(keyCode: NavigationKeyEquivalent.rightArrowKeyCode)
        #expect(await eventually { received == [.back, .forward] })

        // ⌘⇧← must not trigger navigation.
        try sendCommandArrow(keyCode: NavigationKeyEquivalent.leftArrowKeyCode, extraModifiers: .shift)
        try await Task.sleep(for: .milliseconds(80))
        #expect(received == [.back, .forward])

        // Focused <input>: ⌘← moves caret to start and does NOT navigate.
        _ = try await webView.evaluateJavaScript("""
            (() => {
                const input = document.getElementById('field');
                input.focus();
                input.setSelectionRange(input.value.length, input.value.length);
                return input.selectionStart;
            })()
            """)
        try sendCommandArrow(keyCode: NavigationKeyEquivalent.leftArrowKeyCode)
        try await Task.sleep(for: .milliseconds(80))
        #expect(received == [.back, .forward])
        let caretAfterLeft = try await webView.evaluateJavaScript("document.getElementById('field').selectionStart") as? Int
        #expect(caretAfterLeft == 0)

        // Focused <textarea>: does NOT navigate.
        _ = try await webView.evaluateJavaScript("document.getElementById('area').focus(); true")
        try sendCommandArrow(keyCode: NavigationKeyEquivalent.leftArrowKeyCode)
        try await Task.sleep(for: .milliseconds(80))
        #expect(received == [.back, .forward])

        // Focused contentEditable: does NOT navigate.
        _ = try await webView.evaluateJavaScript("document.getElementById('editable').focus(); true")
        try sendCommandArrow(keyCode: NavigationKeyEquivalent.leftArrowKeyCode)
        try await Task.sleep(for: .milliseconds(80))
        #expect(received == [.back, .forward])
    }

    @Test func swipeIndicatorIsNonHitTestingAndMirrorsForRTL() {
        let indicator = SwipeIndicatorView()
        let webFrame = NSRect(x: 0, y: 0, width: 640, height: 480)
        let state = SwipeIndicatorState(direction: .back, progress: 1.0, armed: true, isVisible: true)

        indicator.userInterfaceLayoutDirection = .leftToRight
        indicator.update(state, in: webFrame)
        #expect(!indicator.isHidden)
        #expect(indicator.frame.minX == SwipeIndicatorLayout.edgeInset)
        #expect(indicator.layer?.cornerRadius == SwipeIndicatorLayout.cornerRadius)
        #expect(indicator.layer?.cornerCurve == .continuous)
        #expect(indicator.hitTest(NSPoint(x: 10, y: 10)) == nil)

        indicator.userInterfaceLayoutDirection = .rightToLeft
        indicator.relayout(in: webFrame)
        #expect(indicator.frame.maxX == webFrame.maxX - SwipeIndicatorLayout.edgeInset)

        indicator.update(nil, in: webFrame)
        #expect(indicator.isHidden && indicator.alphaValue == 0)
    }

    @Test func navigationTitleBarRefitsSafelyInUntitledHostWindow() async throws {
        await runAppKitEventLoop()
        let host = NSWindow(
            contentRect: NSRect(x: 0, y: 0, width: 600, height: 40),
            styleMask: .borderless, backing: .buffered, defer: false)
        host.isReleasedWhenClosed = false
        defer { host.close() }
        let content = try #require(host.contentView)
        let mark = TitleBarMarkController().view
        mark.setFrameOrigin(NSPoint(x: content.bounds.maxX - mark.frame.width, y: 0))
        content.addSubview(mark)

        let bar = NavigationTitleBar(trailingView: mark)
        bar.update(FolderNavigationState(url: origin, back: true, forward: true))
        content.addSubview(bar)
        bar.refit()
        #expect(bar.frame.height == 32)
        #expect(bar.frame.width > 0 && bar.frame.maxX < mark.frame.minX)

        // Pulse highlights and tints briefly, and clears cleanly via resetTransientUI.
        bar.pulse(.back)
        #expect(bar.back.isPulsing)
        #expect(bar.back.contentTintColor == .controlAccentColor)
        bar.resetTransientUI()
        #expect(!bar.back.isPulsing)
        #expect(bar.back.contentTintColor == nil)
    }

    @Test func nativeFindBarFieldEditorDoesNotCountAsNavigationBarFocus() async throws {
        await runAppKitEventLoop()
        let host = NSWindow(
            contentRect: NSRect(x: 0, y: 0, width: 600, height: 200),
            styleMask: [.titled], backing: .buffered, defer: false)
        host.isReleasedWhenClosed = false
        host.makeKeyAndOrderFront(nil)
        defer { host.close() }
        let content = try #require(host.contentView)
        let mark = TitleBarMarkController().view
        let bar = NavigationTitleBar(trailingView: mark)
        let field = NSTextField(frame: NSRect(x: 20, y: 20, width: 200, height: 24))
        field.stringValue = "search text"
        content.addSubview(bar)
        content.addSubview(field)

        host.makeFirstResponder(field)
        #expect(host.firstResponder is NSTextView)
        #expect(!bar.ownsFocus, "focused NSTextView must keep standard macOS Command-Left/Right text editing")

        host.makeFirstResponder(bar.back)
        #expect(bar.ownsFocus)
    }

    @Test func navigationTitleBarTooltipsAndHoverStatesCoverEnabledAndDisabledControls() async throws {
        await runAppKitEventLoop()
        let host = NSWindow(
            contentRect: NSRect(x: 0, y: 0, width: 720, height: 120),
            styleMask: [.titled], backing: .buffered, defer: false)
        host.isReleasedWhenClosed = false
        defer { host.close() }
        let content = try #require(host.contentView)
        let mark = TitleBarMarkController().view
        mark.setFrameOrigin(NSPoint(x: content.bounds.maxX - mark.frame.width, y: 0))
        content.addSubview(mark)

        let bar = NavigationTitleBar(trailingView: mark)
        content.addSubview(bar)
        bar.refit()
        bar.layoutSubtreeIfNeeded()

        // While disabled, arrows and URL buttons still expose native AppKit tooltips via the bar.
        #expect(!bar.back.isEnabled && !bar.forward.isEnabled)
        #expect(bar.back.hitTest(NSPoint(x: bar.back.bounds.midX, y: bar.back.bounds.midY)) == nil)
        #expect(bar.disabledToolTipText(at: NSPoint(x: bar.back.frame.midX, y: bar.back.frame.midY)) == "Back (⌘← or ⌘[)")
        #expect(bar.disabledToolTipText(at: NSPoint(x: bar.forward.frame.midX, y: bar.forward.frame.midY)) == "Forward (⌘→ or ⌘])")
        #expect(bar.disabledToolTipText(at: NSPoint(x: bar.copy.frame.midX, y: bar.copy.frame.midY)) == "Copy local URL")
        #expect(bar.disabledToolTipText(at: NSPoint(x: bar.openInBrowser.frame.midX, y: bar.openInBrowser.frame.midY)) == "Open in default browser")

        // Enabled controls expose full tooltips (including Command-Arrow + hold-for-history) and hover tinting.
        bar.update(FolderNavigationState(url: origin, back: true, forward: true))
        bar.layoutSubtreeIfNeeded()
        #expect(bar.back.toolTip == "Back (⌘← or ⌘[) · Hold for history")
        #expect(bar.forward.toolTip == "Forward (⌘→ or ⌘]) · Hold for history")
        #expect(bar.copy.toolTip == "Copy local URL")
        #expect(bar.openInBrowser.toolTip == "Open in default browser")
        #expect(bar.copy.contentTintColor == .secondaryLabelColor)
        #expect(bar.openInBrowser.addressLabel.textColor == .secondaryLabelColor)
        #expect(bar.openInBrowser.arrowView.contentTintColor == .secondaryLabelColor)

        bar.copy.mouseEntered(with: NSEvent())
        #expect(bar.copy.isHovered)
        #expect(bar.copy.contentTintColor == .labelColor)
        bar.copy.mouseExited(with: NSEvent())
        #expect(!bar.copy.isHovered)
        #expect(bar.copy.contentTintColor == .secondaryLabelColor)

        // Hovering the unified URL + arrow button strengthens both URL text and arrow ink together,
        // and clicking anywhere over its label or arrow hits the single button.
        bar.openInBrowser.mouseEntered(with: NSEvent())
        #expect(bar.openInBrowser.isHovered)
        #expect(bar.openInBrowser.addressLabel.textColor == .labelColor)
        #expect(bar.openInBrowser.arrowView.contentTintColor == .labelColor)
        #expect(bar.openInBrowser.hitTest(NSPoint(x: bar.openInBrowser.frame.minX + 12, y: bar.openInBrowser.frame.midY)) === bar.openInBrowser)
        #expect(bar.openInBrowser.hitTest(NSPoint(x: bar.openInBrowser.frame.maxX - 8, y: bar.openInBrowser.frame.midY)) === bar.openInBrowser)
        bar.openInBrowser.mouseExited(with: NSEvent())
        #expect(!bar.openInBrowser.isHovered)
        #expect(bar.openInBrowser.addressLabel.textColor == .secondaryLabelColor)
        #expect(bar.openInBrowser.arrowView.contentTintColor == .secondaryLabelColor)

        // Clicking Copy temporarily flips its tooltip to "Copied" alongside the checkmark.
        bar.showCopied()
        #expect(bar.copy.toolTip == "Copied")
        bar.resetTransientUI()
        #expect(bar.copy.toolTip == "Copy local URL")
    }
}
