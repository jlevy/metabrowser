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

private final class NavigationClickTarget: NSObject {
    var fired = 0
    var onFire: (() -> Void)?
    @objc func fire(_ sender: Any?) {
        fired += 1
        onFire?()
    }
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

    @Test func swipeIndicatorIsNonHitTestingMirrorsForRTLAndRespondsToWindowAppearance() async throws {
        await runAppKitEventLoop()
        let host = NSWindow(
            contentRect: NSRect(x: 0, y: 0, width: 640, height: 480),
            styleMask: .borderless, backing: .buffered, defer: false)
        host.isReleasedWhenClosed = false
        defer { host.close() }
        let content = try #require(host.contentView)

        let indicator = SwipeIndicatorView()
        let webFrame = NSRect(x: 0, y: 0, width: 640, height: 480)
        let state = SwipeIndicatorState(direction: .back, progress: 1.0, armed: true, isVisible: true)

        host.appearance = NSAppearance(named: .aqua)
        content.addSubview(indicator)
        indicator.userInterfaceLayoutDirection = .leftToRight
        indicator.update(SwipeIndicatorState(direction: .back, progress: 0.2, armed: false, isVisible: true), in: webFrame)
        #expect(indicator.currentPalette.tint.alpha >= 0.15 && indicator.currentPalette.tint.red < 0.2)

        indicator.update(state, in: webFrame)
        #expect(!indicator.isHidden)
        #expect(indicator.frame.minX == SwipeIndicatorLayout.edgeInset)
        #expect(indicator.layer?.cornerRadius == SwipeIndicatorLayout.cornerRadius)
        #expect(indicator.layer?.cornerCurve == .continuous)
        #expect(indicator.hitTest(NSPoint(x: 10, y: 10)) == nil)
        let lightArmed = indicator.currentPalette

        // Changing host window appearance triggers `viewDidChangeEffectiveAppearance()` automatically
        // without calling `update()` again.
        host.appearance = NSAppearance(named: .darkAqua)
        #expect(indicator.currentPalette.shadowOpacity > lightArmed.shadowOpacity)

        // System color notification and detach/reattach keep observer lifecycle clean.
        NotificationCenter.default.post(name: NSColor.systemColorsDidChangeNotification, object: nil)
        indicator.removeFromSuperview()
        host.appearance = NSAppearance(named: .aqua)
        content.addSubview(indicator)
        #expect(indicator.currentPalette == lightArmed)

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

        // Back and Forward keep standard neutral ChromeButton ink (never flashing accent blue).
        #expect(bar.back.contentTintColor == .secondaryLabelColor)
        #expect(bar.forward.contentTintColor == .secondaryLabelColor)
        bar.resetTransientUI()
        #expect(bar.back.contentTintColor == .secondaryLabelColor)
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
        #expect(!bar.ownsFocus(in: host), "focused NSTextView must keep standard macOS Command-Left/Right text editing")

        // Title-bar navigation arrows refuse first responder so they can never hold focus.
        #expect(!bar.back.acceptsFirstResponder)
        #expect(!bar.back.becomeFirstResponder())
        _ = host.makeFirstResponder(bar.back)
        #expect(host.firstResponder !== bar.back)
        #expect(host.firstResponder === host)

        // Non-text window focus (such as the window itself or a non-text button) keeps
        // Command-Left/Right navigation active.
        #expect(host.makeFirstResponder(nil))
        #expect(bar.ownsFocus(in: host))
        let doneButton = ChromePushButton(title: "Done", target: nil, action: nil)
        content.addSubview(doneButton)
        #expect(host.makeFirstResponder(doneButton))
        #expect(bar.ownsFocus(in: host))
    }

    @Test func clickingTitleBarArrowsKeepsWebViewFocusAndCommandArrowsWorking() async throws {
        await runAppKitEventLoop()
        var received: [NavigationHistoryRequests.Direction] = []
        let requests = NavigationHistoryRequests { _, _, request in
            if case .commandArrow(let direction) = request {
                received.append(direction)
            }
        }
        let configuration = WebConfiguration.make(navigationHistory: requests)
        configuration.websiteDataStore = .nonPersistent()
        let frame = NSRect(x: 0, y: 0, width: 640, height: 400)
        let webView = DropAwareWebView(frame: NSRect(x: 0, y: 0, width: 640, height: 360), configuration: configuration)
        let window = NSWindow(contentRect: frame, styleMask: [.titled], backing: .buffered, defer: false)
        window.isReleasedWhenClosed = false
        defer { window.close() }
        let content = try #require(window.contentView)
        let mark = TitleBarMarkController().button
        mark.frame = NSRect(x: 640 - mark.frame.width, y: 364, width: mark.frame.width, height: 32)
        let bar = NavigationTitleBar(trailingView: mark)
        bar.frame = NSRect(x: 0, y: 364, width: 590, height: 32)
        bar.update(FolderNavigationState(url: origin, back: true, forward: true))
        content.addSubview(webView)
        content.addSubview(bar)
        content.addSubview(mark)
        bar.layoutSubtreeIfNeeded()
        window.makeKeyAndOrderFront(nil)
        window.makeFirstResponder(webView)

        let watcher = SwipeProbeWatcher()
        webView.navigationDelegate = watcher
        webView.loadHTMLString("<!doctype html><body><p>Page content</p></body>", baseURL: origin)
        #expect(await eventually { watcher.loaded })
        #expect(window.firstResponder === webView)

        // Click Back, Forward, Mark, and Chooser in the title bar: none may steal first responder from webView.
        bar.chooser.chooser = { NSMenu() }
        bar.layoutSubtreeIfNeeded()
        for arrow in [bar.back, bar.forward] {
            arrow.isHostWindowKey = { true }
            let center = arrow.convert(NSPoint(x: arrow.bounds.midX, y: arrow.bounds.midY), to: nil)
            let down = try #require(NSEvent.mouseEvent(
                with: .leftMouseDown, location: center, modifierFlags: [], timestamp: 0,
                windowNumber: window.windowNumber, context: nil, eventNumber: 1, clickCount: 1, pressure: 1))
            let up = try #require(NSEvent.mouseEvent(
                with: .leftMouseUp, location: center, modifierFlags: [], timestamp: 0.01,
                windowNumber: window.windowNumber, context: nil, eventNumber: 2, clickCount: 1, pressure: 0))
            arrow.nextTrackingEvent = { _ in up }
            arrow.mouseDown(with: down)
            #expect(window.firstResponder === webView)
        }
        var markMenusOpened = 0
        mark.presentMenu = { _, _, _ in markMenusOpened += 1 }
        let markCenter = mark.convert(
            NSPoint(x: mark.placement.highlight.midX, y: mark.placement.highlight.midY), to: nil)
        let markDown = try #require(NSEvent.mouseEvent(
            with: .leftMouseDown, location: markCenter, modifierFlags: [], timestamp: 0,
            windowNumber: window.windowNumber, context: nil, eventNumber: 3, clickCount: 1, pressure: 1))
        let markUp = try #require(NSEvent.mouseEvent(
            with: .leftMouseUp, location: markCenter, modifierFlags: [], timestamp: 0.01,
            windowNumber: window.windowNumber, context: nil, eventNumber: 4, clickCount: 1, pressure: 0))
        mark.mouseDown(with: markDown)
        mark.mouseUp(with: markUp)
        #expect(markMenusOpened == 1)
        #expect(window.firstResponder === webView)

        var chooserMenusOpened = 0
        bar.chooser.presentChooser = { _, _, _ in chooserMenusOpened += 1 }
        let chooserCenter = bar.chooser.convert(
            NSPoint(x: bar.chooser.bounds.midX, y: bar.chooser.bounds.midY), to: nil)
        let chooserDown = try #require(NSEvent.mouseEvent(
            with: .leftMouseDown, location: chooserCenter, modifierFlags: [], timestamp: 0,
            windowNumber: window.windowNumber, context: nil, eventNumber: 5, clickCount: 1, pressure: 1))
        let chooserUp = try #require(NSEvent.mouseEvent(
            with: .leftMouseUp, location: chooserCenter, modifierFlags: [], timestamp: 0.01,
            windowNumber: window.windowNumber, context: nil, eventNumber: 6, clickCount: 1, pressure: 0))
        bar.chooser.mouseDown(with: chooserDown)
        bar.chooser.mouseUp(with: chooserUp)
        #expect(chooserMenusOpened == 1)
        #expect(window.firstResponder === webView)

        // Immediately after clicking title-bar buttons (with default body focus), ⌘← and ⌘→
        // continue routing cleanly to history navigation.
        for (keyCode, scalar): (UInt16, UnicodeScalar) in [
            (NavigationKeyEquivalent.leftArrowKeyCode, UnicodeScalar(NSLeftArrowFunctionKey)!),
            (NavigationKeyEquivalent.rightArrowKeyCode, UnicodeScalar(NSRightArrowFunctionKey)!),
        ] {
            let chars = String(scalar)
            let event = try #require(NSEvent.keyEvent(
                with: .keyDown, location: .zero, modifierFlags: [.command, .numericPad, .function],
                timestamp: 0, windowNumber: window.windowNumber, context: nil, characters: chars,
                charactersIgnoringModifiers: chars, isARepeat: false, keyCode: keyCode))
            _ = window.performKeyEquivalent(with: event)
        }
        #expect(await eventually { received == [.back, .forward] })
    }

    @Test func navigationTitleBarTooltipsAndHoverStatesCoverEnabledAndDisabledControls() async throws {
        await runAppKitEventLoop()
        let host = NSWindow(
            contentRect: NSRect(x: 0, y: 0, width: 720, height: 120),
            styleMask: [.titled], backing: .buffered, defer: false)
        host.isReleasedWhenClosed = false
        host.orderFront(nil)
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
        #expect(bar.back.contentTintColor == .secondaryLabelColor)
        #expect(bar.forward.contentTintColor == .secondaryLabelColor)
        #expect(bar.copy.contentTintColor == .secondaryLabelColor)
        #expect(bar.openInBrowser.addressLabel.textColor == .secondaryLabelColor)
        #expect(bar.openInBrowser.arrowView.contentTintColor == .secondaryLabelColor)

        bar.back.mouseEntered(with: NSEvent())
        #expect(bar.back.isHovered)
        #expect(bar.back.contentTintColor == .labelColor)
        #expect(bar.back.hoverPlate.targetColor.alpha > 0)
        bar.back.mouseExited(with: NSEvent())
        #expect(!bar.back.isHovered)
        #expect(bar.back.contentTintColor == .secondaryLabelColor)
        #expect(bar.back.hoverPlate.targetColor.alpha == 0)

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

    @Test func horizontalScrollProbeHandlesBodyOverflowPropagationMagnificationRTLAndShadowDOM() async throws {
        await runAppKitEventLoop()
        let configuration = WebConfiguration.make()
        configuration.websiteDataStore = .nonPersistent()
        let frame = NSRect(x: 0, y: 0, width: 600, height: 400)
        let webView = DropAwareWebView(frame: frame, configuration: configuration)
        webView.allowsMagnification = true
        let window = NSWindow(contentRect: frame, styleMask: [.titled], backing: .buffered, defer: false)
        window.isReleasedWhenClosed = false
        window.contentView = webView
        window.orderFront(nil)
        defer { window.close() }

        let watcher = SwipeProbeWatcher()
        webView.navigationDelegate = watcher
        let html = """
            <!doctype html>
            <body style="margin:0;height:100vh;overflow:hidden">
              <div id="offscreen" style="position:absolute;left:500px;top:0;width:400px;height:40px">Wide off-viewport child</div>
              <div id="plain" style="position:absolute;left:0;top:0;width:200px;height:80px">Plain</div>
              <div id="rtl-scroller" dir="rtl" style="position:absolute;left:0;top:100px;width:200px;height:80px;overflow-x:auto">
                <div style="width:600px;height:60px">RTL wide</div>
              </div>
              <div id="shadow-host" style="position:absolute;left:0;top:200px;width:200px;height:80px"></div>
              <script>
                const host = document.getElementById('shadow-host');
                const root = host.attachShadow({ mode: 'open' });
                root.innerHTML = '<div id="inner" style="width:200px;height:80px;overflow-x:auto"><div style="width:800px;height:60px">Shadow wide</div></div>';
                root.getElementById('inner').scrollLeft = 100;
              </script>
            </body>
            """
        webView.loadHTMLString(html, baseURL: origin)
        #expect(await eventually { watcher.loaded })

        func viewPoint(cssX: CGFloat, cssY: CGFloat) -> CGPoint {
            let y = webView.isFlipped ? cssY : webView.bounds.height - cssY
            return CGPoint(x: cssX, y: y)
        }

        // B4: body { overflow: hidden } propagates to viewport even when an off-viewport child overflows.
        let plain = await HorizontalScrollProbe.probe(at: viewPoint(cssX: 40, cssY: 40), in: webView)
        #expect(plain == .none)

        // B8: RTL scroller at right edge (scrollLeft == 0) can scroll left only; scrolled left can scroll both ways.
        let rtlRightEdge = await HorizontalScrollProbe.probe(at: viewPoint(cssX: 40, cssY: 140), in: webView)
        #expect(rtlRightEdge.canScrollLeft && !rtlRightEdge.canScrollRight && !rtlRightEdge.blocksOverscroll)
        _ = try await webView.evaluateJavaScript("document.getElementById('rtl-scroller').scrollLeft = -100; true")
        let rtlMid = await HorizontalScrollProbe.probe(at: viewPoint(cssX: 40, cssY: 140), in: webView)
        #expect(rtlMid.canScrollLeft && rtlMid.canScrollRight && !rtlMid.blocksOverscroll)

        // B8: Open Shadow DOM horizontal scroller scrolled midway reports both directions scrollable.
        let shadow = await HorizontalScrollProbe.probe(at: viewPoint(cssX: 40, cssY: 240), in: webView)
        #expect(shadow.canScrollLeft && shadow.canScrollRight && !shadow.blocksOverscroll)

        // A4: Pinch-magnified web view fails safe to .blocked so horizontal panning never leaves the page.
        webView.magnification = 2.0
        let magnified = await HorizontalScrollProbe.probe(at: viewPoint(cssX: 40, cssY: 40), in: webView)
        #expect(magnified == .blocked)
    }

    @Test func swipeIndicatorClearsOnStatusOverlayAndNewProbeDispatchesSynchronously() async throws {
        await runAppKitEventLoop()
        let configuration = WebConfiguration.make()
        configuration.websiteDataStore = .nonPersistent()
        let webView = DropAwareWebView(frame: NSRect(x: 0, y: 0, width: 600, height: 400), configuration: configuration)
        let status = NSView(frame: .zero)
        let container = WebContainerView(webView: webView, statusView: status)
        container.frame = NSRect(x: 0, y: 0, width: 600, height: 400)
        container.showsStatus = false
        container.layoutSubtreeIfNeeded()

        var indicatorStates: [SwipeIndicatorState?] = []
        webView.swipeHooks = SwipeNavigationHooks(
            availability: {
                SwipeNavigation.Availability(
                    isSwipeTrackingEnabled: true, historyAvailable: true, canGoBack: true, canGoForward: true)
            },
            probeBoundary: { _, completion in
                completion(.none)
            },
            onIndicatorChange: { state in
                indicatorStates.append(state)
                container.setSwipeIndicator(state)
            },
            onCommit: { _ in })

        // A13: Switching showsStatus to true cancels any active swipe and hides the indicator.
        container.setSwipeIndicator(SwipeIndicatorState(direction: .back, progress: 0.6, armed: true, isVisible: true))
        #expect(!container.swipeIndicator.isHidden)
        container.showsStatus = true
        #expect(container.swipeIndicator.isHidden)
        #expect(indicatorStates.last == Optional<SwipeIndicatorState>.none)

        // A2 & B3: Starting a new `.began` gesture while an indicator is visible clears it
        // immediately and dispatches `probeBoundary` synchronously before `scrollWheel` returns.
        container.showsStatus = false
        var probeDispatchedSynchronously = false
        var probeCalls = 0
        webView.swipeHooks = SwipeNavigationHooks(
            availability: {
                SwipeNavigation.Availability(
                    isSwipeTrackingEnabled: true, historyAvailable: true, canGoBack: true, canGoForward: true)
            },
            probeBoundary: { _, completion in
                probeCalls += 1
                probeDispatchedSynchronously = true
                completion(.none)
            },
            onIndicatorChange: { state in
                indicatorStates.append(state)
                container.setSwipeIndicator(state)
            },
            onCommit: { _ in })

        container.setSwipeIndicator(SwipeIndicatorState(direction: .back, progress: 0.5, armed: true, isVisible: true))
        #expect(!container.swipeIndicator.isHidden)
        // CoreGraphics scroll phase constants: kCGScrollPhaseMayBegin = 128, kCGScrollPhaseBegan = 1.
        let cgMayBegin = try #require(CGEvent(
            scrollWheelEvent2Source: nil, units: .pixel, wheelCount: 2, wheel1: 0, wheel2: 0, wheel3: 0))
        cgMayBegin.setIntegerValueField(.scrollWheelEventIsContinuous, value: 1)
        cgMayBegin.setIntegerValueField(.scrollWheelEventScrollPhase, value: 128)
        let mayBegin = try #require(NSEvent(cgEvent: cgMayBegin))
        #expect(mayBegin.phase == .mayBegin)
        webView.scrollWheel(with: mayBegin)
        #expect(probeDispatchedSynchronously)
        #expect(container.swipeIndicator.isHidden, "new gesture must clear any retracting indicator immediately")
        #expect(probeCalls == 1)

        // A1: `.began` reuses the already-resolved `.mayBegin` probe without dispatching a second probe.
        let cgBegan = try #require(CGEvent(
            scrollWheelEvent2Source: nil, units: .pixel, wheelCount: 2, wheel1: 0, wheel2: 0, wheel3: 0))
        cgBegan.setIntegerValueField(.scrollWheelEventIsContinuous, value: 1)
        cgBegan.setIntegerValueField(.scrollWheelEventScrollPhase, value: 1)
        let began = try #require(NSEvent(cgEvent: cgBegan))
        #expect(began.phase == .began)
        webView.scrollWheel(with: began)
        #expect(probeCalls == 1, "resolved .mayBegin probe must not be discarded on .began")
    }

    @Test func navigationTitleBarArrowsClearHighlightWithoutAccentFlashAndMeasureURLWithoutFalseTruncation() async throws {
        await runAppKitEventLoop()
        let host = NSWindow(
            contentRect: NSRect(x: 0, y: 0, width: 720, height: 120),
            styleMask: [.titled], backing: .buffered, defer: false)
        host.isReleasedWhenClosed = false
        host.orderFront(nil)
        defer { host.close() }
        let content = try #require(host.contentView)
        let mark = TitleBarMarkController().view
        mark.setFrameOrigin(NSPoint(x: content.bounds.maxX - mark.frame.width, y: 0))
        content.addSubview(mark)

        let bar = NavigationTitleBar(trailingView: mark)
        content.addSubview(bar)
        bar.refit()
        bar.layoutSubtreeIfNeeded()

        // URL change resets copy feedback cleanly.
        bar.update(FolderNavigationState(url: origin, back: true, forward: true))
        bar.showCopied()
        bar.update(FolderNavigationState(url: URL(string: "http://127.0.0.1:8419/view/a.md")!, back: true, forward: true))
        #expect(bar.copy.toolTip == NavigationTitleBar.copyToolTip, "URL change must reset copy feedback")

        // Clicking NavigationArrow fires the action, never tints accent blue, and always clears
        // `isHighlighted` on mouse-up (including when the click reaches a history boundary and
        // disables the button).
        let target = NavigationClickTarget()
        var tintDuringAction: NSColor?
        target.onFire = { tintDuringAction = bar.back.contentTintColor }
        bar.back.target = target
        bar.back.action = #selector(NavigationClickTarget.fire(_:))
        var openedHistory = false
        var stateDuringHistoryOpen: (highlighted: Bool, hovered: Bool)?
        bar.back.openHistory = {
            openedHistory = true
            stateDuringHistoryOpen = (bar.back.isHighlighted, bar.back.isHovered)
        }
        bar.back.isHostWindowKey = { true }
        bar.layoutSubtreeIfNeeded()
        let clickPoint = bar.back.convert(NSPoint(x: bar.back.bounds.midX, y: bar.back.bounds.midY), to: nil)
        let downEvent = try #require(NSEvent.mouseEvent(
            with: .leftMouseDown, location: clickPoint, modifierFlags: [], timestamp: ProcessInfo.processInfo.systemUptime,
            windowNumber: host.windowNumber, context: nil, eventNumber: 1, clickCount: 1, pressure: 1))
        let upEvent = try #require(NSEvent.mouseEvent(
            with: .leftMouseUp, location: clickPoint, modifierFlags: [], timestamp: ProcessInfo.processInfo.systemUptime + 0.01,
            windowNumber: host.windowNumber, context: nil, eventNumber: 2, clickCount: 1, pressure: 0))
        bar.back.nextTrackingEvent = { _ in upEvent }
        withExtendedLifetime(target) {
            bar.back.mouseDown(with: downEvent)
        }
        #expect(!openedHistory)
        #expect(target.fired == 1)
        #expect(tintDuringAction != .controlAccentColor)
        #expect(bar.back.contentTintColor != .controlAccentColor)
        #expect(!bar.back.isHighlighted, "mouse-up must always clear isHighlighted")

        // Reaching a history boundary disables the button mid-click; highlight and tint stay clean.
        target.onFire = {
            bar.update(FolderNavigationState(url: self.origin, back: false, forward: true))
        }
        withExtendedLifetime(target) {
            bar.back.mouseDown(with: downEvent)
        }
        #expect(target.fired == 2)
        #expect(!bar.back.isEnabled)
        #expect(!bar.back.isHighlighted)
        #expect(bar.back.contentTintColor == .tertiaryLabelColor)

        // Pressing and holding clears both highlight and hover BEFORE `openHistory` runs.
        bar.update(FolderNavigationState(url: origin, back: true, forward: true))
        bar.back.mouseEntered(with: NSEvent())
        #expect(bar.back.isHovered)
        bar.back.nextTrackingEvent = { _ in nil }
        bar.back.mouseDown(with: downEvent)
        #expect(openedHistory)
        #expect(stateDuringHistoryOpen?.highlighted == false)
        #expect(stateDuringHistoryOpen?.hovered == false)
        #expect(!bar.back.isHighlighted)
        #expect(bar.back.contentTintColor != .controlAccentColor)
        bar.back.nextTrackingEvent = nil
        bar.resetTransientUI()

        // B5: Short local URLs measure with NSTextFieldCell padding so none falsely truncate when fitsFull is true.
        for path in ["/", "/view/", "/view/a.md", "/pulls"] {
            let url = URL(string: "http://127.0.0.1:8457\(path)")!
            bar.update(FolderNavigationState(url: url, back: true, forward: true))
            bar.layoutSubtreeIfNeeded()
            #expect(bar.openInBrowser.toolTip == NavigationTitleBar.openInBrowserToolTip)
            let cell = try #require(bar.openInBrowser.addressLabel.cell)
            let expansion = cell.expansionFrame(
                withFrame: bar.openInBrowser.addressLabel.bounds, in: bar.openInBrowser.addressLabel)
            #expect(expansion.isEmpty, "URL \(url) falsely truncated inside NavigationURLButton")
        }

        // Truncated URLs align toward the trailing arrow and stay paired with `copy` in both LTR and RTL.
        bar.update(
            FolderNavigationState(
                url: URL(string: "http://127.0.0.1:8457/tree/branch/main/docs/very-long-file-name-for-truncation.md")!,
                back: true, forward: true))
        bar.userInterfaceLayoutDirection = .leftToRight
        bar.openInBrowser.userInterfaceLayoutDirection = .leftToRight
        bar.needsLayout = true
        bar.openInBrowser.needsLayout = true
        bar.layoutSubtreeIfNeeded()
        #expect(bar.copy.frame.maxX == bar.openInBrowser.frame.minX)
        #expect(bar.openInBrowser.addressLabel.alignment == .right)
        #expect(bar.openInBrowser.arrowView.frame.minX == bar.openInBrowser.addressLabel.frame.maxX)

        bar.userInterfaceLayoutDirection = .rightToLeft
        bar.openInBrowser.userInterfaceLayoutDirection = .rightToLeft
        bar.needsLayout = true
        bar.openInBrowser.needsLayout = true
        bar.layoutSubtreeIfNeeded()
        #expect(bar.copy.frame.minX == bar.openInBrowser.frame.maxX)
        #expect(bar.openInBrowser.addressLabel.alignment == .left)
        #expect(bar.openInBrowser.addressLabel.frame.minX == bar.openInBrowser.arrowView.frame.maxX)
        bar.userInterfaceLayoutDirection = .leftToRight
        bar.openInBrowser.userInterfaceLayoutDirection = .leftToRight
        bar.needsLayout = true
        bar.openInBrowser.needsLayout = true

        // A7: Narrow window falling back to compactPath hugs the compact path tightly without an empty gap.
        host.setContentSize(NSSize(width: 440, height: 120))
        mark.setFrameOrigin(NSPoint(x: content.bounds.maxX - mark.frame.width, y: 0))
        bar.refit()
        bar.update(FolderNavigationState(url: URL(string: "http://127.0.0.1:8457/view/")!, back: true, forward: true))
        bar.layoutSubtreeIfNeeded()
        #expect(bar.openInBrowser.displayText == "/view/")
        #expect(bar.openInBrowser.frame.width <= bar.openInBrowser.preferredWidth(for: "/view/") + 1)

        // A6: Releasing highlight outside button bounds clears hover state cleanly.
        bar.copy.mouseEntered(with: NSEvent())
        #expect(bar.copy.isHovered)
        bar.copy.highlight(true)
        bar.copy.highlight(false)
        #expect(!bar.copy.isHovered)
        bar.openInBrowser.mouseEntered(with: NSEvent())
        #expect(bar.openInBrowser.isHovered)
        bar.openInBrowser.highlight(true)
        bar.openInBrowser.highlight(false)
        #expect(!bar.openInBrowser.isHovered)
    }

    @Test func commandArrowOriginPolicyRejectsNonAppOrigins() async throws {
        await runAppKitEventLoop()
        let appOrigin = URL(string: "http://127.0.0.1:8419/")!
        let foreignOrigin = URL(string: "https://example.com/")!
        var policy = NavigationPolicy()
        policy.origin = appOrigin

        var allowedResults: [Bool] = []
        let requests = NavigationHistoryRequests { _, frame, request in
            if case .commandArrow = request {
                allowedResults.append(NavigationHistoryRequests.allows(frame, under: policy))
            }
        }
        let configuration = WebConfiguration.make(navigationHistory: requests)
        configuration.websiteDataStore = .nonPersistent()
        let frame = NSRect(x: 0, y: 0, width: 400, height: 300)
        let webView = DropAwareWebView(frame: frame, configuration: configuration)
        let window = NSWindow(contentRect: frame, styleMask: [.titled], backing: .buffered, defer: false)
        window.isReleasedWhenClosed = false
        window.contentView = webView
        window.makeKeyAndOrderFront(nil)
        window.makeFirstResponder(webView)
        defer { window.close() }

        let watcher = SwipeProbeWatcher()
        webView.navigationDelegate = watcher
        webView.loadHTMLString("<!doctype html><body><div id='d' tabindex='0'>Foreign</div></body>", baseURL: foreignOrigin)
        #expect(await eventually { watcher.loaded })
        _ = try await webView.evaluateJavaScript("document.getElementById('d').focus(); true")

        let chars = String(UnicodeScalar(NSLeftArrowFunctionKey)!)
        let event = try #require(NSEvent.keyEvent(
            with: .keyDown, location: .zero, modifierFlags: [.command, .numericPad, .function], timestamp: 0,
            windowNumber: window.windowNumber, context: nil, characters: chars,
            charactersIgnoringModifiers: chars, isARepeat: false, keyCode: NavigationKeyEquivalent.leftArrowKeyCode))
        _ = webView.performKeyEquivalent(with: event)
        #expect(await eventually { allowedResults == [false] })
    }
}
