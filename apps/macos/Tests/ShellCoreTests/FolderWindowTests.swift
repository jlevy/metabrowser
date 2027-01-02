import AppKit
import Foundation
import Testing
import WebKit
@testable import Metabrowser
@testable import ShellCore

/// Every folder opens in a window of its own, and no folder window takes a tab
/// (mb-4ek7), in real windows on screen. An earlier build could open a folder as a tab of
/// the front window, and did whenever its Settings or System Settings said so.
///
/// Most sessions have no runtime and wait without starting a server. The diagnostic
/// recovery case runs a stand-in that passes Setup and exits before serving.
/// `NoFolderTabsSourceTests` checks that no source adds a tab or names a group for
/// windows to tab into.
@Suite(.serialized) struct FolderWindowTests {
    nonisolated static let setup = RuntimeSetup(
        runtime: Runtime(executable: "/opt/metab/bin/metab", version: MetabRequirement.minimum, source: .chosen),
        tools: ToolPaths())

    /// The open folders, wired as `AppDelegate` wires them: a page that needs a window of
    /// its own goes to `FolderWindows.place`.
    final class Harness {
        let directory: URL
        let store: SessionStore
        private(set) var sessions: [String: FolderSession] = [:]
        private(set) var windows: FolderWindows!
        private let gate = LaunchGate()

        init(_ name: String = #function) throws {
            directory = try temporaryDirectory(name)
            store = SessionStore(directory: directory.appending(path: "support", directoryHint: .isDirectory))
            windows = FolderWindows(
                store: store, openSessions: { [unowned self] in Array(sessions.values) },
                session: { [unowned self] in sessions[$0] })
        }

        /// A folder below the harness's directory, which exists, by its canonical path.
        func folder(_ name: String) throws -> URL {
            let url = directory.appending(path: name, directoryHint: .isDirectory)
            try FileManager.default.createDirectory(at: url, withIntermediateDirectories: true)
            return URL(filePath: FileChecks.canonicalPath(url.path(percentEncoded: false)), directoryHint: .isDirectory)
        }

        /// The open session of `root`, or a new one, as `AppDelegate.session(for:)` makes it.
        func session(_ root: URL) -> FolderSession {
            session(.folder(root))
        }

        func session(_ root: SessionRoot, cloning: Bool = false, restoredCached: Bool = false) -> FolderSession {
            let key = root.key
            if let open = sessions[key] { return open }
            let session = FolderSession(
                root: root, lane: root.lane(cloning: cloning), restoredCached: restoredCached,
                setup: FolderWindowTests.setup, gate: gate, accepted: { nil })
            session.onPlaceWindow = { [unowned self] in windows.place($0) }
            session.onAllPagesClosed = { [unowned self] closed in
                sessions[closed.path] = nil
                windows.folderClosed(closed)
            }
            sessions[key] = session
            windows.folderOpened(session)
            return session
        }

        /// Every folder window of the harness's, of any session.
        var allWindows: [NSWindow] { sessions.values.flatMap(\.windows).compactMap(\.window) }

        func closeAll() async {
            for session in Array(sessions.values) {
                for controller in session.windows { controller.window?.close() }
                for page in session.pages { page.close() }
                await session.shutDown()
            }
            try? FileManager.default.removeItem(at: directory)
        }
    }

    /// Passing Setup's version probe does not prove a runtime can serve. If an
    /// app-owned diagnostic browse fails, its exact original file or folder remains
    /// reachable through an explicit Finder action, without changing ordinary pages.
    @Test(arguments: [false, true])
    func aRuntimeThatPassesSetupButCannotServeOffersDiagnosticFinderRecovery(forFile: Bool) async throws {
        await runAppKitEventLoop()
        // This fixture can use an external volume. Other fixtures exercise macOS
        // home-folder and executable trust, which depend on the mount and its permissions.
        let scratch = ProcessInfo.processInfo.environment["METABROWSER_TEST_TMPDIR"].map {
            URL(filePath: $0, directoryHint: .isDirectory)
        } ?? FileManager.default.temporaryDirectory
        let directory = try temporaryDirectory(under: scratch)
        defer { try? FileManager.default.removeItem(at: directory) }
        let executable = directory.appending(path: "metab")
        try """
            #!/bin/sh
            for argument do
              if [ "$argument" = --version ]; then
                printf 'metab \(MetabRequirement.minimum)\\n'
                exit 0
              fi
            done
            echo 'This accepted runtime cannot serve a folder' >&2
            exit 1
            """.write(to: executable, atomically: true, encoding: .utf8)
        try FileManager.default.setAttributes([.posixPermissions: 0o700], ofItemAtPath: executable.path)
        let path = executable.path(percentEncoded: false)
        #expect(await RuntimeDiscovery.validate(path, .live(saved: nil), source: .chosen)
            == .valid(version: MetabRequirement.minimum))
        let setup = RuntimeSetup(
            runtime: Runtime(executable: path, version: MetabRequirement.minimum, source: .chosen), tools: ToolPaths())
        let folder = directory.appending(path: "diagnostic logs", directoryHint: .isDirectory)
        try FileManager.default.createDirectory(at: folder, withIntermediateDirectories: true)
        let location = forFile ? folder.appending(path: "original server.log") : folder
        if forFile { try "Original server output\n".write(to: location, atomically: true, encoding: .utf8) }
        let session = FolderSession(
            root: .folder(folder), setup: setup, gate: LaunchGate(), accepted: { setup },
            logDirectory: directory.appending(path: "app logs", directoryHint: .isDirectory))
        let revealed = Recorder<URL>()
        let page = session.makePage(
            page: forFile ? .view(of: location.lastPathComponent) : nil,
            finderRecovery: location, revealInFinder: { revealed.append($0) })
        defer {
            for page in Array(session.pages) { page.close() }
        }
        #expect(page.finderRecovery == nil, "in-app browsing is the primary attempt")
        await session.startServer()
        #expect(!session.isServing)
        #expect(try String(contentsOf: session.logURL, encoding: .utf8).contains("This accepted runtime cannot serve a folder"))
        #expect(revealed.all.isEmpty, "a failed in-app attempt never opens Finder on its own")
        let recovery = try #require(page.finderRecovery)
        #expect(recovery.location == location)
        recovery.reveal()
        #expect(revealed.all == [location], "recover the original diagnostic, not the failed browser's own log")
        #expect(session.makePage().finderRecovery == nil, "ordinary failures keep their existing actions")
        page.showStarting()
        #expect(page.finderRecovery == nil, "Retry returns to in-app browsing")
        await session.shutDown()
    }

    /// Fullscreen is a native window action, independent of Window > Zoom. AppKit
    /// disabled it when the folder window did not opt into fullscreen, while zoom worked.
    @Test func aFolderWindowOffersFullScreenAndZoomsBackToItsPreviousFrame() async throws {
        await runAppKitEventLoop()
        let harness = try Harness()
        let session = harness.session(try harness.folder("zoom"))
        harness.windows.place(session.makeWindow())
        let window = try #require(session.windows.first?.window)
        let fullScreen = MainMenu.item("Enter Full Screen", #selector(NSWindow.toggleFullScreen(_:)))
        #expect(window.validateMenuItem(fullScreen), "AppKit must allow the native fullscreen action")

        let initial = window.frame
        window.performZoom(nil)
        #expect(await eventually { window.isZoomed && window.frame != initial })
        #expect(!window.styleMask.contains(.fullScreen), "Window > Zoom stays in the current Space")
        window.performZoom(nil)
        #expect(await eventually { window.frame == initial })
        await harness.closeAll()
    }

    /// Fullscreen moves the title view into an AppKit companion window without a title
    /// bar. Laying out a long folder name there must still leave room for the mark.
    @Test func theFolderTitleFitsBesideTheMarkInAnUntitledHost() async throws {
        await runAppKitEventLoop()
        let host = NSWindow(
            contentRect: NSRect(x: 0, y: 0, width: 320, height: 60),
            styleMask: .borderless, backing: .buffered, defer: false)
        host.isReleasedWhenClosed = false
        defer { host.close() }
        let chrome = try #require(host.contentView)
        let mark = TitleBarMarkController().view
        mark.setFrameOrigin(NSPoint(x: chrome.bounds.maxX - mark.frame.width, y: 0))
        chrome.addSubview(mark)

        let title = TitleBarTitleView(trailingView: mark)
        let folder = URL(filePath: "/" + String(repeating: "long-folder-name-", count: 10))
        title.show(WindowTitle(FolderIdentity.localFolder(folder)), representing: folder)
        chrome.addSubview(title)

        #expect(title.frame.width > 0 && title.frame.maxX < mark.frame.minX)
    }

    @Test func theNavigationTitleBarFitsBesideTheMarkInAnUntitledHostAndRespectsHostFocus() async throws {
        await runAppKitEventLoop()
        let companion = NSWindow(
            contentRect: NSRect(x: 0, y: 0, width: 480, height: 60),
            styleMask: .borderless, backing: .buffered, defer: false)
        companion.isReleasedWhenClosed = false
        defer { companion.close() }
        let chrome = try #require(companion.contentView)
        let mark = TitleBarMarkController().view
        mark.setFrameOrigin(NSPoint(x: chrome.bounds.maxX - mark.frame.width, y: 0))
        chrome.addSubview(mark)

        let navigation = NavigationTitleBar(trailingView: mark)
        let folder = URL(filePath: "/" + String(repeating: "long-folder-name-", count: 10))
        navigation.chooser.show(WindowTitle(FolderIdentity.localFolder(folder)), representing: folder)
        chrome.addSubview(navigation)
        navigation.refit()

        #expect(navigation.frame.width > 0 && navigation.frame.maxX < mark.frame.minX)

        // In fullscreen, Find focuses an NSSearchField inside the folder window while
        // NavigationTitleBar lives in AppKit's companion window (`companion.firstResponder === companion`).
        let folderWindow = NSWindow(
            contentRect: NSRect(x: 0, y: 0, width: 480, height: 320),
            styleMask: [.titled, .closable, .resizable], backing: .buffered, defer: false)
        folderWindow.isReleasedWhenClosed = false
        defer { folderWindow.close() }
        let search = NSSearchField(frame: NSRect(x: 10, y: 10, width: 200, height: 24))
        folderWindow.contentView?.addSubview(search)
        folderWindow.orderFront(nil)
        #expect(folderWindow.makeFirstResponder(search))
        #expect(!navigation.ownsFocus(in: folderWindow))
    }

    /// No window is in a tab group with another, and each refuses to join one.
    private func expectAlone(_ windows: [NSWindow], sourceLocation: SourceLocation = #_sourceLocation) {
        for window in windows {
            #expect(window.tabbingMode == .disallowed, sourceLocation: sourceLocation)
            #expect((window.tabbedWindows?.count ?? 1) == 1, sourceLocation: sourceLocation)
            #expect((window.tabGroup?.windows.count ?? 1) == 1, sourceLocation: sourceLocation)
            #expect(window.tabGroup?.isTabBarVisible != true, sourceLocation: sourceLocation)
        }
    }

    /// The app turns AppKit's automatic tabbing off before it builds its menus, so the
    /// Window menu has no tab items and System Settings' "Prefer tabs" puts no new window
    /// in a tab.
    @Test func theAppRefusesAutomaticTabbing() async {
        await runAppKitEventLoop()
        let before = NSWindow.allowsAutomaticWindowTabbing
        defer { NSWindow.allowsAutomaticWindowTabbing = before }
        NSWindow.allowsAutomaticWindowTabbing = true
        BrowserWindowController.refuseTabs()
        #expect(!NSWindow.allowsAutomaticWindowTabbing)
    }

    @Test func titleBarControlsShareTheVisibleTitleBarCenterAtBothWidths() async throws {
        await runAppKitEventLoop()
        let harness = try Harness()
        let session = harness.session(try harness.folder("title-bar-layout"))
        let controller = session.makeWindow()
        let window = try #require(controller.window)
        defer { window.close(); try? FileManager.default.removeItem(at: harness.directory) }
        let navigation = try #require(
            window.titlebarAccessoryViewControllers.compactMap { $0 as? TitleAccessoryController }.first
        ).navigation
        let markController = try #require(
            window.titlebarAccessoryViewControllers.compactMap { $0 as? TitleBarMarkController }.first)
        let mark = markController.button
        let address = navigation.openInBrowser.addressLabel
        #expect(!address.isEditable && !address.isSelectable)
        #expect(address.font?.pointSize == 13)
        #expect(navigation.openInBrowser.target === controller.page)
        #expect(navigation.openInBrowser.action == #selector(FolderPage.openInDefaultBrowser(_:)))
        let path = "/tree/branch/main/notes/title-bar.txt"
        let url = try #require(URL(string: "http://127.0.0.1:8457" + path))
        navigation.update(FolderNavigationState(url: url, back: true, forward: true))
        #expect(navigation.copy.isEnabled && navigation.openInBrowser.isEnabled)

        for width in [window.minSize.width, 1_000] {
            var frame = window.frame
            frame.size.width = width
            window.setFrame(frame, display: false)
            window.contentView?.superview?.layoutSubtreeIfNeeded()
            navigation.refit()
            navigation.layoutSubtreeIfNeeded()
            mark.layoutSubtreeIfNeeded()

            let center = (window.frame.height + window.contentLayoutRect.maxY) / 2
            let tolerance = 1 / window.backingScaleFactor
            for view in [navigation.chooser, navigation.back, navigation.forward, navigation.copy,
                         navigation.openInBrowser, address, navigation.openInBrowser.arrowView, mark,
                         mark.hoverPlateController.plateView] {
                #expect(abs(view.convert(view.bounds, to: nil).midY - center) <= tolerance)
            }
            let markPlateWindowRect = mark.hoverPlateController.plateView.convert(
                mark.hoverPlateController.plateView.bounds, to: nil)
            for sibling in [navigation.chooser, navigation.back, navigation.forward, navigation.copy,
                            navigation.openInBrowser] as [NSView] {
                let siblingRect = sibling.convert(sibling.bounds, to: nil)
                #expect(abs(markPlateWindowRect.height - siblingRect.height) <= tolerance)
                #expect(abs(markPlateWindowRect.minY - siblingRect.minY) <= tolerance)
                #expect(abs(markPlateWindowRect.maxY - siblingRect.maxY) <= tolerance)
            }
            let arrowSpacing = max(navigation.back.frame.minX, navigation.forward.frame.minX)
                - min(navigation.back.frame.maxX, navigation.forward.frame.maxX)
            #expect(arrowSpacing == 5)
            let pairSpacing = max(navigation.copy.frame.minX, navigation.openInBrowser.frame.minX)
                - min(navigation.copy.frame.maxX, navigation.openInBrowser.frame.maxX)
            #expect(pairSpacing >= 0 && pairSpacing <= 1)
            #expect(address.frame.width >= 65)
            let urlArrowGap = navigation.openInBrowser.arrowView.frame.minX - address.frame.maxX
            #expect(urlArrowGap >= 0 && urlArrowGap <= 1)
            #expect(navigation.openInBrowser.frame.width <= NavigationTitleBar.maxURLButtonWidth)
            let compact = width == window.minSize.width
            #expect(address.stringValue == (compact ? path : url.absoluteString))
            #expect(navigation.openInBrowser.accessibilityHelp() == url.absoluteString)
            if !compact {
                #expect(abs(navigation.openInBrowser.frame.maxX - navigation.bounds.maxX) <= tolerance)
                #expect(navigation.copy.frame.minX > navigation.forward.frame.maxX + 20)
                let dragPoint = NSPoint(
                    x: (navigation.forward.frame.maxX + navigation.copy.frame.minX) / 2,
                    y: navigation.bounds.midY)
                #expect(navigation.hitTest(navigation.convert(dragPoint, to: navigation.superview)) == nil)
            }
        }
        navigation.update(FolderNavigationState(url: nil, back: false, forward: false))
        #expect(!navigation.copy.isEnabled && !navigation.openInBrowser.isEnabled)
        await harness.closeAll()
    }

    /// mb-3v6v: `NavigationTitleBar` previously stretched `TitleBarTitleView` across the
    /// entire reserved chooser slot (`mouseDownCanMoveWindow == false`), making empty space
    /// between a short repository name and the Back arrow non-draggable. Sizing the chooser
    /// tightly to its visible title + chevron keeps that gap natively draggable while Back
    /// and Forward remain stationary across repository name lengths and long names truncate
    /// with a tail ellipsis.
    @Test func titleBarSpaceRightOfChooserIsDraggableAndArrowsStayStationaryAcrossRepoLengths() async throws {
        await runAppKitEventLoop()
        let harness = try Harness()
        let session = harness.session(try harness.folder("fdu"))
        let controller = session.makeWindow()
        let window = try #require(controller.window)
        defer { window.close(); try? FileManager.default.removeItem(at: harness.directory) }
        var frame = window.frame
        frame.size.width = 1_000
        window.setFrame(frame, display: false)
        window.contentView?.superview?.layoutSubtreeIfNeeded()

        let titleAccessory = try #require(
            window.titlebarAccessoryViewControllers.compactMap { $0 as? TitleAccessoryController }.first)
        let navigation = titleAccessory.navigation

        func nonDraggableSubviewsCovering(_ localPoint: NSPoint) -> [NSView] {
            navigation.subviews.filter { view in
                !view.isHidden && !view.mouseDownCanMoveWindow && view.frame.contains(localPoint)
            }
        }

        func showRepo(_ name: String) {
            let identity = FolderIdentity(
                shortName: name, fullName: "~/wrk/\(name)", kind: .git, kindLabel: "Local Git checkout",
                title: "\(name) • Metabrowser")
            titleAccessory.show(WindowTitle(identity), representing: nil)
            navigation.layoutSubtreeIfNeeded()
        }

        showRepo("fdu")
        let shortBack = navigation.back.frame
        let shortForward = navigation.forward.frame
        let shortChooser = navigation.chooser.frame
        #expect(shortChooser.maxX < shortBack.minX - 20, "short chooser must leave draggable title-bar gap before Back")
        let gapPoint = NSPoint(x: (shortChooser.maxX + shortBack.minX) / 2, y: navigation.bounds.midY)
        #expect(nonDraggableSubviewsCovering(gapPoint).isEmpty, "space right of chooser must not lie inside a non-draggable view")
        #expect(navigation.hitTest(navigation.convert(gapPoint, to: navigation.superview)) == nil)

        showRepo("metabrowser")
        #expect(navigation.back.frame == shortBack, "Back arrow must stay stationary as repo name length changes")
        #expect(navigation.forward.frame == shortForward, "Forward arrow must stay stationary as repo name length changes")
        #expect(navigation.chooser.frame.width > shortChooser.width)
        #expect(navigation.chooser.frame.maxX < shortBack.minX - 10)
        let mediumGapPoint = NSPoint(x: (navigation.chooser.frame.maxX + shortBack.minX) / 2, y: navigation.bounds.midY)
        #expect(nonDraggableSubviewsCovering(mediumGapPoint).isEmpty)
        #expect(navigation.hitTest(navigation.convert(mediumGapPoint, to: navigation.superview)) == nil)

        let extraLong = "extraordinarily-long-repository-name-that-must-truncate-with-ellipsis"
        showRepo(extraLong)
        #expect(navigation.back.frame == shortBack, "Back arrow must stay stationary for extra-long repo names")
        #expect(navigation.forward.frame == shortForward, "Forward arrow must stay stationary for extra-long repo names")
        #expect(navigation.chooser.frame.width <= NavigationTitleBar.maxChooserSlotWidth)
        #expect(navigation.chooser.frame.maxX < navigation.back.frame.minX)
        let label = try #require(navigation.chooser.subviews.compactMap { $0 as? NSTextField }.first)
        #expect(label.lineBreakMode == .byTruncatingTail)
        #expect(label.frame.width < label.intrinsicContentSize.width, "extra-long repo name must truncate with an ellipsis")

        // Also check at minimum window width (where the linear chooser slot formula is non-cap).
        frame.size.width = window.minSize.width
        window.setFrame(frame, display: false)
        window.contentView?.superview?.layoutSubtreeIfNeeded()
        navigation.refit()
        navigation.layoutSubtreeIfNeeded()
        let narrowBack = navigation.back.frame
        #expect(navigation.chooser.frame.maxX < narrowBack.minX)
        showRepo("fdu")
        #expect(navigation.back.frame == narrowBack)
        #expect(navigation.chooser.frame.maxX < narrowBack.minX - 20)
        let narrowGap = NSPoint(x: (navigation.chooser.frame.maxX + narrowBack.minX) / 2, y: navigation.bounds.midY)
        #expect(nonDraggableSubviewsCovering(narrowGap).isEmpty)

        await harness.closeAll()
    }

    @Test func closingDuringNavigationDetachesThePage() async throws {
        await runAppKitEventLoop()
        ignoreSIGPIPELikeTheApp()
        let server = try LocalHTTPServer(body: Data("<h1>Page</h1>".utf8), contentType: "text/html")
        let origin = server.start()
        defer { server.stop() }
        let harness = try Harness()
        let session = harness.session(try harness.folder("closing-navigation"))
        let controller = session.makeWindow()
        let window = try #require(controller.window)
        defer { try? FileManager.default.removeItem(at: harness.directory) }
        window.orderFront(nil)
        let page = controller.page
        page.attach(ServerEndpoint(origin: origin, entryURL: origin), authorization: .none)
        try #require(await eventually(within: .seconds(5)) { page.navigationState.url != nil })
        let view = page.webView
        _ = try await view.evaluateJavaScript("history.pushState(null, '', '/view/a'); true")
        try #require(await eventually { page.navigationState.back })
        view.goBack()
        window.close()
        await harness.closeAll()
        #expect(view.navigationDelegate == nil)
        #expect(view.uiDelegate == nil)
    }

    @Test func nativeTitleBarTracksTheCommittedPagesFontPreference() async throws {
        await runAppKitEventLoop()
        ignoreSIGPIPELikeTheApp()
        let server = try LocalHTTPServer(body: Data("<h1>Fonts</h1>".utf8), contentType: "text/html")
        let origin = server.start()
        defer { server.stop() }

        let harness = try Harness()
        let session = harness.session(try harness.folder("title-bar-font"))
        let controller = session.makeWindow()
        let window = try #require(controller.window)
        defer { window.close(); try? FileManager.default.removeItem(at: harness.directory) }
        let bar = try #require(
            window.titlebarAccessoryViewControllers.compactMap { $0 as? TitleAccessoryController }.first
        ).navigation

        let page = controller.page
        page.attach(ServerEndpoint(origin: origin, entryURL: origin), authorization: .none)
        try #require(await eventually(within: .seconds(5)) { page.navigationState.url != nil })
        #expect(!bar.usesSystemFont)

        _ = try await page.webView.evaluateJavaScript("""
            window.webkit.messageHandlers.metabrowserNavigation.postMessage({
                kind: "interface-font", url: location.href, font: "system"
            })
            true
            """)
        try #require(await eventually(within: .seconds(5)) { bar.usesSystemFont })
        #expect(bar.chooser.usesSystemFont)

        _ = try await page.webView.evaluateJavaScript("""
            window.webkit.messageHandlers.metabrowserNavigation.postMessage({
                kind: "interface-font", url: location.href + "stale", font: "kpress"
            })
            window.webkit.messageHandlers.metabrowserNavigation.postMessage({
                kind: "interface-font", url: location.href, font: "unrecognized"
            })
            true
            """)
        #expect(bar.usesSystemFont)

        _ = try await page.webView.evaluateJavaScript("""
            window.webkit.messageHandlers.metabrowserNavigation.postMessage({
                kind: "interface-font", url: location.href, font: "kpress"
            })
            true
            """)
        #expect(await eventually(within: .seconds(5)) { !bar.usesSystemFont })
        #expect(!bar.chooser.usesSystemFont)
        await harness.closeAll()
    }

    /// Two folders open as two windows, and Merge All Windows and Show Tab Bar leave each
    /// alone, even with AppKit's automatic tabbing on: each window disallows tabbing itself.
    @Test func twoFoldersAreTwoWindowsThatMergeAllWindowsLeavesAlone() async throws {
        await runAppKitEventLoop()
        let before = NSWindow.allowsAutomaticWindowTabbing
        defer { NSWindow.allowsAutomaticWindowTabbing = before }
        NSWindow.allowsAutomaticWindowTabbing = true
        let harness = try Harness()
        let a = harness.session(try harness.folder("a"))
        let b = harness.session(try harness.folder("b"))
        harness.windows.place(a.makeWindow())
        harness.windows.place(b.makeWindow())
        let first = try #require(a.windows.first?.window)
        let second = try #require(b.windows.first?.window)
        #expect(first !== second)
        #expect(first.isVisible && second.isVisible)
        expectAlone([first, second])

        second.mergeAllWindows(nil)
        first.toggleTabBar(nil)
        expectAlone([first, second])
        #expect(first.isVisible && second.isVisible)
        await harness.closeAll()
    }

    @Test func committedLabelsArriveAfterRevealAndRemainOnTheBackItem() async throws {
        await runAppKitEventLoop()
        ignoreSIGPIPELikeTheApp()
        let html = Data("""
            <div id="preview-pane"></div>
            <script>
            window.MetabrowserPageLabels = {
                replay() {
                    window.webkit.messageHandlers.metabrowserNavigation.postMessage({
                        kind: "label", url: location.href, title: "Fix navigation"
                    });
                }
            };
            window.MetabrowserPageLabels.replay();
            </script>
            """.utf8)
        let server = try LocalHTTPServer(body: html, contentType: "text/html")
        let origin = server.start()
        defer { server.stop() }
        let harness = try Harness()
        let session = harness.session(try harness.folder("history-cover"))
        let controller = session.makeWindow()
        let window = try #require(controller.window)
        defer { window.close(); try? FileManager.default.removeItem(at: harness.directory) }
        window.orderFront(nil)
        let page = controller.page
        let url = origin.appending(path: "commit/abc123")
        page.attach(ServerEndpoint(origin: origin, entryURL: url), authorization: .none)
        let view = page.webView
        try #require(await eventually(within: .seconds(5)) {
            view.backForwardList.currentItem != nil && !view.isLoading
        })
        let item = try #require(view.backForwardList.currentItem)
        #expect(page.historyLabel(for: item) == nil)
        #expect(page.navigationState.url == nil)
        _ = try await view.evaluateJavaScript("dispatchEvent(new Event('metabrowser:first-view-settled'))")
        try #require(await eventually { page.historyLabel(for: item)?.title == "Fix navigation" })
        #expect(page.navigationState.url == url)
        _ = try await view.evaluateJavaScript("history.pushState(null, '', '/view/notes.md'); true")
        try #require(await eventually { page.historyItems(.back).first === item })
        #expect(page.historyLabel(for: item)?.title == "Fix navigation")
        await harness.closeAll()
    }

    @Test func clickingBackAndForwardKeepsWebFocusAndRespectsNativeTextInputs() async throws {
        await runAppKitEventLoop()
        ignoreSIGPIPELikeTheApp()
        let html = Data("<!doctype html><body><div id='preview-pane'>Page</div></body>".utf8)
        let server = try LocalHTTPServer(body: html, contentType: "text/html")
        let origin = server.start()
        defer { server.stop() }
        let harness = try Harness()
        let session = harness.session(try harness.folder("nav-focus"))
        let controller = session.makeWindow()
        let window = try #require(controller.window)
        defer { window.close(); try? FileManager.default.removeItem(at: harness.directory) }
        window.orderFront(nil)
        let navigation = try #require(
            window.titlebarAccessoryViewControllers.compactMap { $0 as? TitleAccessoryController }.first
        ).navigation
        let page = controller.page
        let view = page.webView
        let page1 = origin.appending(path: "page-1")
        page.attach(ServerEndpoint(origin: origin, entryURL: page1), authorization: .none)
        try #require(await eventually(within: .seconds(5)) {
            view.backForwardList.currentItem != nil && !view.isLoading
        })
        _ = try await view.evaluateJavaScript("dispatchEvent(new Event('metabrowser:first-view-settled'))")
        try #require(await eventually { page.navigationState.url == page1 })
        _ = try await view.evaluateJavaScript("""
            history.pushState(null, '', '/page-2');
            history.pushState(null, '', '/page-3');
            true
            """)
        try #require(await eventually {
            view.url?.path == "/page-3" && page.navigationState.back && !page.navigationState.forward
        })
        // AppKit may never grant a background test runner a key window, so enable the bar
        // explicitly as a key window would.
        navigation.update(page.navigationState, interactive: true)
        #expect(navigation.back.isEnabled && !navigation.forward.isEnabled)
        window.makeFirstResponder(view)
        #expect(window.firstResponder === view)
        #expect(page.webContentHasFocus)

        // Clicking Back in a real BrowserWindowController never steals first responder from webView
        // and never shows a focus ring.
        final class ClickSpy: NSObject {
            var count = 0
            @objc func step(_ sender: Any?) { count += 1 }
        }
        let spy = ClickSpy()
        let back = navigation.back
        let originalTarget = back.target
        let originalAction = back.action
        let originalIsHostKey = back.isHostWindowKey
        defer {
            back.target = originalTarget
            back.action = originalAction
            back.isHostWindowKey = originalIsHostKey
            back.nextTrackingEvent = nil
        }
        back.target = spy
        back.action = #selector(ClickSpy.step(_:))
        back.isHostWindowKey = { true }
        let backCenter = back.convert(NSPoint(x: back.bounds.midX, y: back.bounds.midY), to: nil)
        let backDown = try #require(NSEvent.mouseEvent(
            with: .leftMouseDown, location: backCenter, modifierFlags: [], timestamp: 0,
            windowNumber: window.windowNumber, context: nil, eventNumber: 1, clickCount: 1, pressure: 1))
        let backUp = try #require(NSEvent.mouseEvent(
            with: .leftMouseUp, location: backCenter, modifierFlags: [], timestamp: 0.01,
            windowNumber: window.windowNumber, context: nil, eventNumber: 2, clickCount: 1, pressure: 0))
        back.nextTrackingEvent = { _ in backUp }
        back.mouseDown(with: backDown)
        #expect(spy.count == 1)
        #expect(window.firstResponder === view)
        #expect(page.webContentHasFocus)
        #expect(back.focusRingType == .none)
        #expect(back.refusesFirstResponder)

        // Non-text native chrome (window itself) owns focus for ⌘←/⌘→ navigation, while a
        // native text field (Find bar search box) keeps standard text-editing shortcuts.
        window.makeFirstResponder(nil)
        #expect(!page.webContentHasFocus)
        #expect(navigation.ownsFocus(in: window))

        let search = NSSearchField(frame: NSRect(x: 10, y: 10, width: 200, height: 24))
        window.contentView?.addSubview(search)
        defer { search.removeFromSuperview() }
        #expect(window.makeFirstResponder(search))
        #expect(window.firstResponder is NSTextView)
        #expect(!navigation.ownsFocus(in: window))

        await harness.closeAll()
    }

    @Test func restoredPagesFollowTheRootAfterAPortIsReusedAndHistoryCleared() async throws {
        await runAppKitEventLoop()
        let harness = try Harness()
        let directory = harness.store.url.deletingLastPathComponent()
        let hints = StickyPortStore(directory: directory)
        let count = StickyPortStore.stickySlotCount
        var saved: [SavedPage] = []
        var ports: [Int] = []
        for index in 0...count {
            let root = SessionRoot.folder(try harness.folder("root-\(index)"))
            let port = hints.preferredBasePort(for: root, lane: .folders)
            hints.onBoundPort(for: root, lane: .folders)(port)
            ports.append(port)
            let address = try #require(PageAddress(reference: "/view/file-\(index).md"))
            saved.append(SavedPage(root: root.key, page: address))
        }
        #expect(Set(ports).count == count)
        #expect(ports.first == ports.last)
        try harness.store.save(SavedSession(
            windows: [SavedWindow(pages: [saved[count]], selected: 0, frame: nil)],
            background: Array(saved.prefix(count))))
        hints.clear()
        let relaunched = StickyPortStore(directory: directory, inherited: [RecentTargets.recordVariable: "0"])
        harness.windows.restore(using: { (root: SessionRoot) in
            let port = relaunched.preferredBasePort(for: root, lane: .folders)
            relaunched.onBoundPort(for: root, lane: .folders)(port)
            return harness.session(root)
        })
        for page in saved {
            let session = try #require(harness.sessions[page.root])
            #expect(session.pages.first?.currentPage == page.page)
            #expect(session.windows.count == (page.root == saved[count].root ? 1 : 0))
        }
        #expect(!FileManager.default.fileExists(atPath: directory.appending(path: StickyPortStore.fileName).path))
        await harness.closeAll()
    }

    @Test func nativeHistoryKeepsDuplicateAddressesSeparateAndResetsOnNewOrigin() async throws {
        await runAppKitEventLoop()
        ignoreSIGPIPELikeTheApp()
        let html = Data("<h1>Navigation test</h1>".utf8)
        let before = try LocalHTTPServer(body: html, contentType: "text/html; charset=utf-8")
        let after = try LocalHTTPServer(body: html, contentType: "text/html; charset=utf-8")
        let originalOrigin = before.start()
        let newOrigin = after.start()
        defer { before.stop(); after.stop() }

        let harness = try Harness()
        let session = harness.session(try harness.folder("native-navigation"))
        let controller = session.makeWindow()
        let window = try #require(controller.window)
        defer { window.close(); try? FileManager.default.removeItem(at: harness.directory) }
        window.orderFront(nil)
        let page = controller.page
        let route = "/view/a%20b.md?tab=checks#L13"
        let originalAddress = try #require(URL(string: route, relativeTo: originalOrigin)?.absoluteURL)
        page.attach(ServerEndpoint(origin: originalOrigin, entryURL: originalAddress), authorization: .none)
        #expect(await eventually(within: .seconds(5)) { page.navigationState.url == originalAddress })
        #expect(!page.navigationState.back)
        let oldView = page.webView
        _ = try await oldView.evaluateJavaScript("""
            history.replaceState({ visit: 1 }, "", location.href);
            history.pushState({ visit: 2 }, "", location.href);
            history.pushState({ visit: 3 }, "", location.href);
            0;
            """)
        #expect(await eventually(within: .seconds(5)) { page.historyItems(.back).count == 2 })
        let items = page.historyItems(.back)
        let nearest = try #require(items.first)
        let oldest = try #require(items.last)
        #expect(nearest !== oldest)
        #expect(nearest.url == originalAddress)
        #expect(oldest.url == originalAddress)
        #expect(page.navigationState.back)
        let originalItem = try #require(oldView.backForwardList.currentItem)
        window.orderOut(nil)
        #expect(!page.historyAvailable)
        page.traverseHistory(to: oldest, direction: .back, from: originalItem, in: oldView)
        window.orderFront(nil)
        let unchanged = try await oldView.evaluateJavaScript("history.state.visit")
        #expect(unchanged as? Int == 3)
        #expect(oldView.backForwardList.currentItem === originalItem)

        // AppKit may never grant this test process a key window. Verify the same
        // guarded selection the action uses, then exercise its exact WebKit jump.
        #expect(page.historyTarget(oldest, direction: .back, from: nearest, in: oldView) == nil)
        #expect(page.historyTarget(oldest, direction: .forward, from: originalItem, in: oldView) == nil)

        let target = try #require(page.historyTarget(oldest, direction: .back, from: originalItem, in: oldView))
        #expect(target === oldest)
        oldView.go(to: target)
        #expect(await eventually(within: .seconds(5)) { oldView.backForwardList.currentItem === oldest })
        let restored = try await oldView.evaluateJavaScript("history.state.visit")
        #expect(restored as? Int == 1)
        #expect(page.historyItems(.forward).count == 2)

        page.showStarting()
        #expect(page.navigationState.url == nil)
        let newAddress = try #require(URL(string: route, relativeTo: newOrigin)?.absoluteURL)
        page.attach(ServerEndpoint(origin: newOrigin, entryURL: newOrigin), authorization: .none)
        #expect(await eventually(within: .seconds(5)) { page.navigationState.url == newAddress })
        #expect(page.webView !== oldView)
        #expect(!page.navigationState.back)
        #expect(!page.navigationState.forward)

        // A submitted load has a provisional URL while Back still belongs to the committed page.
        let view = page.webView
        let committed = try #require(view.backForwardList.currentItem)
        _ = try await view.evaluateJavaScript("history.pushState({}, '', location.href); 0;")
        #expect(await eventually(within: .seconds(5)) { page.historyItems(.back).first === committed })
        let pending = try #require(URL(string: "/view/pending.md", relativeTo: newOrigin)?.absoluteURL)
        view.load(URLRequest(url: pending))
        #expect(view.url == pending)
        #expect(page.navigationState.url == nil)
        #expect(page.navigationState.back)
        #expect(page.historyItems(.back).first === committed)
    }

    /// mb-zz85: Stepping Back/Forward across 4+ SPA routes (including interior steps where
    /// `canGoBack == true && canGoForward == true` never flips) must keep the title-bar URL
    /// populated across both `moveInHistory` (with zero transient empty-URL drop) and direct
    /// `webView.goBack()`/`goForward()` / `history.back()` calls, while preserving the
    /// provisional cross-document `view.load(pending) -> url == nil` invariant.
    @Test func spaHistoryNavigationKeepsTitleBarURLAcrossInteriorStepsAndDirectWebKitCalls() async throws {
        await runAppKitEventLoop()
        ignoreSIGPIPELikeTheApp()
        let html = Data("<!doctype html><body><div id='preview-pane'>SPA</div></body>".utf8)
        let server = try LocalHTTPServer(body: html, contentType: "text/html; charset=utf-8")
        let origin = server.start()
        defer { server.stop() }

        let harness = try Harness()
        let session = harness.session(try harness.folder("spa-url-stability"))
        let controller = session.makeWindow()
        let window = try #require(controller.window)
        defer { window.close(); try? FileManager.default.removeItem(at: harness.directory) }
        var frame = window.frame
        frame.size.width = 1_000
        window.setFrame(frame, display: false)
        window.contentView?.superview?.layoutSubtreeIfNeeded()
        window.orderFront(nil)

        let navigation = try #require(
            window.titlebarAccessoryViewControllers.compactMap { $0 as? TitleAccessoryController }.first
        ).navigation
        navigation.refit()
        navigation.layoutSubtreeIfNeeded()

        let page = controller.page
        let view = page.webView
        let urlA = try #require(URL(string: "/view/a.md", relativeTo: origin)?.absoluteURL)
        let urlB = try #require(URL(string: "/view/b.md", relativeTo: origin)?.absoluteURL)
        let urlC = try #require(URL(string: "/view/c.md", relativeTo: origin)?.absoluteURL)
        let urlD = try #require(URL(string: "/view/d.md", relativeTo: origin)?.absoluteURL)

        page.attach(ServerEndpoint(origin: origin, entryURL: urlA), authorization: .none)
        try #require(await eventually(within: .seconds(5)) {
            view.backForwardList.currentItem != nil && !view.isLoading
        })
        _ = try await view.evaluateJavaScript("dispatchEvent(new Event('metabrowser:first-view-settled'))")
        try #require(await eventually(within: .seconds(5)) {
            page.navigationState.url == urlA && navigation.openInBrowser.displayText == urlA.absoluteString
        })

        // Push B, C, D so history stack is A -> B -> C -> D.
        _ = try await view.evaluateJavaScript("""
            history.pushState({ step: 'b' }, '', '/view/b.md');
            history.pushState({ step: 'c' }, '', '/view/c.md');
            history.pushState({ step: 'd' }, '', '/view/d.md');
            true;
            """)
        try #require(await eventually(within: .seconds(5)) {
            page.navigationState.url == urlD
                && page.navigationState.back && !page.navigationState.forward
                && navigation.openInBrowser.displayText == urlD.absoluteString
        })

        // 1) Step Back D -> C -> B and Forward B -> C via FolderPage's history step path:
        // URL and title-bar text must never drop to nil / "" even synchronously mid-step.
        func stepViaPage(_ direction: HistoryDirection, expecting expected: URL) async throws {
            if page.historyAvailable {
                page.moveInHistory(direction)
            } else {
                page.performHistoryStep(direction)
            }
            #expect(page.navigationState.url != nil, "in-flight \(direction) step must not flash nil URL")
            #expect(!navigation.openInBrowser.displayText.isEmpty, "in-flight \(direction) step must not collapse URL button")
            #expect(await eventually(within: .seconds(5)) {
                view.backForwardList.currentItem?.url == expected
                    && page.navigationState.url == expected
                    && navigation.openInBrowser.displayText == expected.absoluteString
            })
        }

        try await stepViaPage(.back, expecting: urlC)
        #expect(page.navigationState.back && page.navigationState.forward)
        // Interior step C -> B: canGoBack stays true and canGoForward stays true.
        try await stepViaPage(.back, expecting: urlB)
        #expect(page.navigationState.back && page.navigationState.forward)
        // Interior step B -> C: canGoBack stays true and canGoForward stays true.
        try await stepViaPage(.forward, expecting: urlC)
        #expect(page.navigationState.back && page.navigationState.forward)
        try await stepViaPage(.forward, expecting: urlD)

        // 2) Step Back D -> C -> B and Forward B -> C via direct WKWebView calls (no pending target):
        // `.defaultClient` popstate settlement must recover committedURL even on interior steps.
        view.goBack()
        #expect(await eventually(within: .seconds(5)) {
            page.navigationState.url == urlC && navigation.openInBrowser.displayText == urlC.absoluteString
        })
        #expect(page.navigationState.back && page.navigationState.forward)

        view.goBack()
        #expect(await eventually(within: .seconds(5)) {
            page.navigationState.url == urlB && navigation.openInBrowser.displayText == urlB.absoluteString
        })
        #expect(page.navigationState.back && page.navigationState.forward)

        view.goForward()
        #expect(await eventually(within: .seconds(5)) {
            page.navigationState.url == urlC && navigation.openInBrowser.displayText == urlC.absoluteString
        })
        #expect(page.navigationState.back && page.navigationState.forward)

        // 3) Cross-document provisional `view.load(pending)` must STILL yield `url == nil`.
        let pending = try #require(URL(string: "/view/pending-cross-doc.md", relativeTo: origin)?.absoluteURL)
        view.load(URLRequest(url: pending))
        #expect(view.url == pending)
        #expect(page.navigationState.url == nil)
        await harness.closeAll()
    }

    /// Rapid Back -> Back and interior Back -> Forward reversals must keep the title-bar
    /// URL settled cleanly and never leave a stale `pendingHistory` target that could leak
    /// into a subsequent provisional `view.load(...)`.
    @Test func rapidBackBackAndInteriorBackForwardReversalKeepPendingHistoryClean() async throws {
        await runAppKitEventLoop()
        ignoreSIGPIPELikeTheApp()
        let html = Data("<!doctype html><body><div id='preview-pane'>SPA</div></body>".utf8)
        let server = try LocalHTTPServer(body: html, contentType: "text/html; charset=utf-8")
        let origin = server.start()
        defer { server.stop() }

        let harness = try Harness()
        let session = harness.session(try harness.folder("spa-rapid-reversal"))
        let controller = session.makeWindow()
        let window = try #require(controller.window)
        defer { window.close(); try? FileManager.default.removeItem(at: harness.directory) }
        var frame = window.frame
        frame.size.width = 1_000
        window.setFrame(frame, display: false)
        window.contentView?.superview?.layoutSubtreeIfNeeded()
        window.orderFront(nil)

        let navigation = try #require(
            window.titlebarAccessoryViewControllers.compactMap { $0 as? TitleAccessoryController }.first
        ).navigation
        navigation.refit()
        navigation.layoutSubtreeIfNeeded()

        let page = controller.page
        let view = page.webView
        let urlA = try #require(URL(string: "/view/a.md", relativeTo: origin)?.absoluteURL)
        let urlB = try #require(URL(string: "/view/b.md", relativeTo: origin)?.absoluteURL)
        let urlC = try #require(URL(string: "/view/c.md", relativeTo: origin)?.absoluteURL)
        let urlD = try #require(URL(string: "/view/d.md", relativeTo: origin)?.absoluteURL)

        page.attach(ServerEndpoint(origin: origin, entryURL: urlA), authorization: .none)
        try #require(await eventually(within: .seconds(5)) {
            view.backForwardList.currentItem != nil && !view.isLoading
        })
        _ = try await view.evaluateJavaScript("dispatchEvent(new Event('metabrowser:first-view-settled'))")
        try #require(await eventually(within: .seconds(5)) { page.navigationState.url == urlA })

        _ = try await view.evaluateJavaScript("""
            history.pushState({ step: 'b' }, '', '/view/b.md');
            history.pushState({ step: 'c' }, '', '/view/c.md');
            history.pushState({ step: 'd' }, '', '/view/d.md');
            true;
            """)
        try #require(await eventually(within: .seconds(5)) {
            page.navigationState.url == urlD && page.navigationState.back && !page.navigationState.forward
        })

        // Rapid Back -> Back without waiting for intermediate settlement.
        page.performHistoryStep(.back)
        page.performHistoryStep(.back)
        #expect(await eventually(within: .seconds(5)) {
            let currentURL = view.backForwardList.currentItem?.url
            return (currentURL == urlB || currentURL == urlC)
                && page.navigationState.url == currentURL
                && navigation.openInBrowser.displayText == currentURL?.absoluteString
        })

        // Position cleanly at interior entry C (canGoBack == true && canGoForward == true).
        if view.backForwardList.currentItem?.url == urlB {
            page.performHistoryStep(.forward)
            try #require(await eventually(within: .seconds(5)) {
                view.backForwardList.currentItem?.url == urlC && page.navigationState.url == urlC
            })
        }
        #expect(page.navigationState.back && page.navigationState.forward)

        // Rapid interior Back -> Forward reversal (may settle on C or D depending on WebKit coalescing).
        page.performHistoryStep(.back)
        page.performHistoryStep(.forward)
        #expect(await eventually(within: .seconds(5)) {
            let currentURL = view.backForwardList.currentItem?.url
            return (currentURL == urlC || currentURL == urlD)
                && page.navigationState.url == currentURL
                && navigation.openInBrowser.displayText == currentURL?.absoluteString
        })

        // Synthetic untrusted PopStateEvent from page JS must be ignored cleanly.
        _ = try await view.evaluateJavaScript("window.dispatchEvent(new PopStateEvent('popstate')); true;")

        // Subsequent provisional `view.load(...)` (including toward a previously targeted URL)
        // must still report `navigationState.url == nil` (no stale `pendingHistory` leak).
        let pending = try #require(URL(string: "/view/pending-after-reversal.md", relativeTo: origin)?.absoluteURL)
        view.load(URLRequest(url: pending))
        #expect(view.url == pending)
        #expect(page.navigationState.url == nil)
        await harness.closeAll()
    }

    /// mb-zz85: Rapid window resizing/snapping, end-live-resize, screen changes, and
    /// fullscreen companion window resizes must keep `NavigationTitleBar` refitted so
    /// `openInBrowser` never clips off the trailing edge or overlaps the trailing mark.
    @Test func navigationTitleBarRefitsOnWindowResizeLiveResizeScreenAndFullScreenEvents() async throws {
        await runAppKitEventLoop()
        let harness = try Harness()
        let session = harness.session(try harness.folder("titlebar-snap-refit"))
        let controller = session.makeWindow()
        let window = try #require(controller.window)
        defer { window.close(); try? FileManager.default.removeItem(at: harness.directory) }
        let navigation = try #require(
            window.titlebarAccessoryViewControllers.compactMap { $0 as? TitleAccessoryController }.first
        ).navigation
        let mark = try #require(
            window.titlebarAccessoryViewControllers.compactMap { $0 as? TitleBarMarkController }.first
        ).button

        let longURL = try #require(
            URL(string: "http://127.0.0.1:8457/tree/branch/main/docs/architecture/title-bar-url-stability.md"))
        navigation.update(FolderNavigationState(url: longURL, back: true, forward: true))

        func assertFitted(at width: CGFloat, sourceLocation: SourceLocation = #_sourceLocation) {
            var frame = window.frame
            frame.size.width = width
            window.setFrame(frame, display: false)
            NotificationCenter.default.post(name: NSWindow.didResizeNotification, object: window)
            NotificationCenter.default.post(name: NSWindow.didEndLiveResizeNotification, object: window)
            NotificationCenter.default.post(name: NSWindow.didChangeScreenNotification, object: window)
            controller.windowDidEndLiveResize(Notification(name: NSWindow.didEndLiveResizeNotification, object: window))
            controller.windowDidChangeScreen(Notification(name: NSWindow.didChangeScreenNotification, object: window))
            controller.windowDidEnterFullScreen(Notification(name: NSWindow.didEnterFullScreenNotification, object: window))
            controller.windowDidExitFullScreen(Notification(name: NSWindow.didExitFullScreenNotification, object: window))
            window.contentView?.superview?.layoutSubtreeIfNeeded()
            navigation.layoutSubtreeIfNeeded()
            mark.layoutSubtreeIfNeeded()

            let openInWindow = navigation.openInBrowser.convert(navigation.openInBrowser.bounds, to: nil)
            let markInWindow = mark.convert(mark.bounds, to: nil)
            #expect(navigation.openInBrowser.frame.maxX <= navigation.bounds.maxX + 0.5, sourceLocation: sourceLocation)
            #expect(openInWindow.maxX <= markInWindow.minX + 0.5, sourceLocation: sourceLocation)
            #expect(openInWindow.maxX <= window.frame.width, sourceLocation: sourceLocation)
            #expect(!navigation.openInBrowser.displayText.isEmpty, sourceLocation: sourceLocation)
        }

        // Simulate snapping wide -> half -> minimum -> wide again (e.g., ⇧⌘← / ⇧⌘→ tiling).
        assertFitted(at: 1_200)
        assertFitted(at: 640)
        assertFitted(at: window.minSize.width)
        assertFitted(at: 1_100)
        #expect(navigation.openInBrowser.displayText == longURL.absoluteString)

        // Companion borderless host (as in fullscreen) refits via its own window's notifications
        // without needing BrowserWindowController's delegate callbacks.
        let companion = NSWindow(
            contentRect: NSRect(x: 0, y: 0, width: 900, height: 40),
            styleMask: .borderless, backing: .buffered, defer: false)
        companion.isReleasedWhenClosed = false
        defer { companion.close() }
        let chrome = try #require(companion.contentView)
        let companionMark = TitleBarMarkController().view
        companionMark.setFrameOrigin(NSPoint(x: chrome.bounds.maxX - companionMark.frame.width, y: 0))
        chrome.addSubview(companionMark)
        let companionBar = NavigationTitleBar(trailingView: companionMark)
        companionBar.update(FolderNavigationState(url: longURL, back: true, forward: true))
        chrome.addSubview(companionBar)
        companionBar.layoutSubtreeIfNeeded()
        let wideBarWidth = companionBar.frame.width

        companion.setContentSize(NSSize(width: 520, height: 40))
        companionMark.setFrameOrigin(NSPoint(x: chrome.bounds.maxX - companionMark.frame.width, y: 0))
        NotificationCenter.default.post(name: NSWindow.didResizeNotification, object: companion)
        companionBar.layoutSubtreeIfNeeded()
        #expect(companionBar.frame.width < wideBarWidth)
        #expect(companionBar.frame.maxX <= companionMark.frame.minX)
        #expect(companionBar.openInBrowser.frame.maxX <= companionBar.bounds.maxX + 0.5)

        await harness.closeAll()
    }

    /// A Command-click on a link to the folder's server, and `target=_blank`, open another
    /// window of the same folder, which shares its server.
    @Test func aPagesNewWindowIsAnotherWindowOfItsFolder() async throws {
        await runAppKitEventLoop()
        let harness = try Harness()
        let a = harness.session(try harness.folder("a"))
        harness.windows.place(a.makeWindow())
        a.openWindow(at: try #require(URL(string: "http://127.0.0.1:8650/view/notes.md")))
        _ = a.openChildWindow(configuration: WKWebViewConfiguration())
        #expect(harness.sessions.count == 1)
        let windows = a.windows.compactMap(\.window)
        #expect(windows.count == 3)
        #expect(Set(windows.map(ObjectIdentifier.init)).count == 3)
        #expect(windows.allSatisfy { $0.isVisible })
        expectAlone(windows)
        await harness.closeAll()
    }

    /// A folder in the background, opened again, gets a window of its own, not the window
    /// that switched away from it.
    @Test func aFolderInTheBackgroundOpensInAWindowOfItsOwn() async throws {
        await runAppKitEventLoop()
        let harness = try Harness()
        let a = harness.session(try harness.folder("a"))
        let b = harness.session(try harness.folder("b"))
        harness.windows.place(a.makeWindow())
        let window = try #require(a.windows.first)
        #expect(harness.windows.switchWindow(window, to: b))
        #expect(a.isInBackground)
        #expect(window.page.session === b)

        a.showFrontWindow()
        let reopened = try #require(a.windows.first?.window)
        #expect(reopened !== window.window)
        #expect(reopened.isVisible)
        #expect(!a.isInBackground)
        expectAlone(harness.allWindows)
        await harness.closeAll()
    }

    /// An earlier build's window of two folder tabs reopens as two windows: the tab it
    /// showed loads, at the saved frame and in front, and the other waits to be brought
    /// forward. The session saved then has a window, with one page, for each, under the
    /// file's same keys.
    @Test func anEarlierBuildsWindowOfTabsReopensAsAWindowPerTab() async throws {
        await runAppKitEventLoop()
        let harness = try Harness()
        let a = SessionRoot.folder(try harness.folder("a")).key
        let b = SessionRoot.folder(try harness.folder("b")).key
        // As an earlier build wrote it: one window, its two tabs in tab-bar order, the second shown.
        let earlier = #"{"windows":[{"tabs":[{"root":"\#(a)"},{"root":"\#(b)"}],"selected":1,"frame":"100 100 640 480 0 0 1024 768 "}],"background":[]}"#
        try FileManager.default.createDirectory(
            at: harness.store.url.deletingLastPathComponent(), withIntermediateDirectories: true)
        try Data(earlier.utf8).write(to: harness.store.url)

        harness.windows.restore { harness.session($0) }
        let sessionA = try #require(harness.sessions[a])
        let sessionB = try #require(harness.sessions[b])
        #expect(sessionA.windows.count == 1 && sessionB.windows.count == 1)
        let windowA = try #require(sessionA.windows.first)
        let windowB = try #require(sessionB.windows.first)
        #expect(windowA.window !== windowB.window)
        #expect(windowA.window?.isVisible == true && windowB.window?.isVisible == true)
        expectAlone(harness.allWindows)
        #expect(windowA.page.isDiscarded)
        #expect(!windowB.page.isDiscarded)
        #expect(windowB.window?.frame.size == CGSize(width: 640, height: 480))

        let snapshot = harness.windows.snapshot()
        #expect(snapshot.windows.count == 2)
        #expect(snapshot.windows.allSatisfy { $0.pages.count == 1 && $0.selected == 0 })
        #expect(Set(snapshot.windows.flatMap { $0.pages.map(\.root) }) == [a, b])
        try harness.store.save(snapshot)
        let written = try String(contentsOf: harness.store.url, encoding: .utf8)
        #expect(written.contains(#""tabs""#), "the file keeps the key an earlier build reads")
        await harness.closeAll()
    }

    /// Cached repository mirror windows restore asynchronously after one batch cache lookup,
    /// while evicted mirrors are skipped cleanly and unready cold clones are never persisted.
    @Test func cachedMirrorRestoreBatchesCacheLookupAndSkipsEvictedMirrors() async throws {
        await runAppKitEventLoop()
        let harness = try Harness()
        let localURL = try harness.folder("local")
        let cachedRepo = URL(string: "https://github.com/octo/cached")!
        let evictedRepo = URL(string: "https://github.com/octo/evicted")!
        let prPage = try #require(PageAddress(reference: "/pull/19?tab=files"))
        let saved = SavedSession(windows: [
            SavedWindow(pages: [SavedPage(root: cachedRepo.absoluteString, page: prPage)], selected: 0, frame: nil),
            SavedWindow(pages: [SavedPage(root: evictedRepo.absoluteString, page: nil)], selected: 0, frame: nil),
            SavedWindow(pages: [SavedPage(root: SessionRoot.folder(localURL).key, page: nil)], selected: 0, frame: nil),
        ])
        try harness.store.save(saved)

        let lookupCalls = Recorder<[URL]>()
        let completed = Recorder<Bool>()
        harness.windows.restore(
            using: { root in
                harness.session(root, cloning: false, restoredCached: !root.isLocal)
            },
            lookUpRepositories: { urls in
                lookupCalls.append(urls)
                return [cachedRepo]
            },
            onComplete: {
                completed.append(true)
            })

        #expect(await eventually { completed.count == 1 })
        #expect(lookupCalls.all == [[cachedRepo, evictedRepo]], "exactly one batch cache check")
        #expect(!harness.windows.isRestoring)
        let cachedSession = try #require(harness.sessions[cachedRepo.absoluteString])
        #expect(cachedSession.windows.count == 1)
        #expect(cachedSession.pages.first?.currentPage == prPage)
        #expect(harness.sessions[evictedRepo.absoluteString] == nil)
        #expect(harness.sessions[SessionRoot.folder(localURL).key] != nil)

        // An unready cold clone must not be persisted in session.json, while the cached
        // mirror and local folder are persisted with their current pages.
        let unreadyClone = harness.session(
            .repository(URL(string: "https://github.com/octo/cloning")!), cloning: true, restoredCached: false)
        harness.windows.place(unreadyClone.makeWindow())
        let snapshot = harness.windows.snapshot()
        let savedRoots = Set(snapshot.windows.flatMap { $0.pages.map(\.root) })
        #expect(savedRoots == [cachedRepo.absoluteString, SessionRoot.folder(localURL).key])
        let savedMirrorPage = snapshot.windows.flatMap(\.pages).first { $0.root == cachedRepo.absoluteString }
        #expect(savedMirrorPage?.page == prPage)
        await harness.closeAll()
    }

    /// Opening a folder (e.g. via `open -a`) while async launch restore awaits its batch
    /// cache lookup neither duplicates that root's window nor raises restored windows in
    /// front of the user's opened window.
    @Test func asyncRestoreSkipsAlreadyOpenedRootAndOrdersRestoredWindowsBehindIt() async throws {
        await runAppKitEventLoop()
        let harness = try Harness()
        let localURL = try harness.folder("opened-during-restore")
        let cachedRepo = URL(string: "https://github.com/octo/cached-during-restore")!
        let saved = SavedSession(windows: [
            SavedWindow(pages: [SavedPage(root: cachedRepo.absoluteString, page: nil)], selected: 0, frame: nil),
            SavedWindow(pages: [SavedPage(root: SessionRoot.folder(localURL).key, page: nil)], selected: 0, frame: nil),
        ])
        try harness.store.save(saved)

        let lookupStarted = Recorder<Bool>()
        let completed = Recorder<Bool>()
        var releaseLookup: CheckedContinuation<Set<URL>, Never>?
        harness.windows.restore(
            using: { root in
                harness.session(root, cloning: false, restoredCached: !root.isLocal)
            },
            lookUpRepositories: { _ in
                lookupStarted.append(true)
                return await withCheckedContinuation { continuation in
                    releaseLookup = continuation
                }
            },
            onComplete: {
                completed.append(true)
            })

        #expect(await eventually { lookupStarted.count == 1 && releaseLookup != nil })
        #expect(harness.windows.isRestoring)

        // User opens `localURL` before the async cache lookup finishes.
        let openedSession = harness.session(localURL)
        let openedController = openedSession.makeWindow()
        harness.windows.place(openedController)
        let openedWindow = try #require(openedController.window)
        #expect(openedSession.windows.count == 1)

        // Complete the async restore.
        releaseLookup?.resume(returning: [cachedRepo])
        #expect(await eventually { completed.count == 1 })
        #expect(!harness.windows.isRestoring)

        #expect(openedSession.windows.count == 1, "restore must not create a duplicate window for an already-opened root")
        let restoredSession = try #require(harness.sessions[cachedRepo.absoluteString])
        #expect(restoredSession.windows.count == 1)
        let restoredWindow = try #require(restoredSession.windows.first?.window)
        #expect(restoredWindow.isVisible)
        let ordered = NSApp.orderedWindows
        if let openedIndex = ordered.firstIndex(where: { $0 === openedWindow }),
           let restoredIndex = ordered.firstIndex(where: { $0 === restoredWindow })
        {
            #expect(openedIndex < restoredIndex, "restored windows must stay behind the already-opened window")
        }
        await harness.closeAll()
    }

    @Test func anInitiallyUsablePathAndLeavingLowDataModeReleaseDeferredWork() {
        let available = Recorder<Bool>()
        let monitor = SystemReachability(onTransition: { _ in }, onRecheckFailures: {})
        monitor.onAvailable = { available.append(true) }
        monitor.handlePathUpdate(NetworkSnapshot(isSatisfied: true))
        monitor.handlePathUpdate(NetworkSnapshot(isSatisfied: false))
        monitor.handlePathUpdate(NetworkSnapshot(isSatisfied: true, isConstrained: true))
        #expect(available.count == 1)
        monitor.handlePathUpdate(NetworkSnapshot(isSatisfied: true))
        #expect(available.count == 2)
    }

    @Test func systemReachabilityFeedsTransitionsAndDebouncedRecheck() async {
        let transitions = Recorder<ConnectivityTransition>()
        let rechecks = Recorder<Bool>()
        let monitor = SystemReachability(
            initial: NetworkSnapshot(isSatisfied: false, isConstrained: false, isExpensive: false, interfaceSignature: ""),
            recheckDelay: .zero,
            onTransition: { transitions.append($0) },
            onRecheckFailures: { rechecks.append(true) })

        monitor.handlePathUpdate(
            NetworkSnapshot(isSatisfied: true, isConstrained: false, isExpensive: false, interfaceSignature: "wifi:en0"))
        #expect(transitions.count == 1)
        #expect(transitions.all.first?.payload.hint == .online)
        #expect(transitions.all.first?.shouldRecheckFailures == true)
        #expect(await eventually { rechecks.count == 1 })

        monitor.handleWake()
        #expect(transitions.count == 2)
        #expect(transitions.all.last?.payload.reason == "wake")
        #expect(await eventually { rechecks.count == 2 })

        monitor.stop()
    }
}
