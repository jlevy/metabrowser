import AppKit
import Foundation
import Testing
import WebKit
@testable import ShellCore
@testable import ShellViews

/// `PageReveal` against real WebKit navigations: the object `load` returns is the one
/// WebKit names in `didCommit` and `didFailProvisionalNavigation`, which is what lets a
/// window tell its own load's callbacks from a superseded one's. Each test holds the
/// load's response decision, so the commit or failure arrives after the window has moved
/// on, as one already on its way does. Runs in a process of its own, with the other
/// WebKit suites; see `ignoreSIGPIPELikeTheApp`. A test fails at once if WebKit's network
/// process ends under its loads (`NetworkProcessLost`).
@Suite struct PageRevealWebKitTests {
    init() { ignoreSIGPIPELikeTheApp() }

    /// The window's part of the navigation delegate: it asks `PageReveal` about each
    /// commit and provisional failure, and records the answer.
    private final class Window: NSObject, WKNavigationDelegate {
        var reveal = PageReveal<WKNavigation>()
        /// Every response decision, held until the test answers it. WebKit raises if one
        /// is released unanswered, so `answerAll` answers each.
        private(set) var heldResponses: [(WKNavigationResponsePolicy) -> Void] = []
        private(set) var commits: [(navigation: WKNavigation?, revealed: Bool)] = []
        private(set) var failures: [(navigation: WKNavigation?, reported: Bool)] = []
        /// Whether WebKit's network process ended under a load (`isNetworkProcessLoss`).
        private(set) var networkProcessEnded = false

        /// `eventually`, which fails the test once WebKit's network process ended under
        /// this page's loads.
        func eventually(_ condition: () -> Bool) async throws -> Bool {
            try await ShellCoreTests.eventually(unlessLost: { networkProcessEnded }, condition)
        }

        func webView(
            _ webView: WKWebView, decidePolicyFor response: WKNavigationResponse,
            decisionHandler: @escaping @MainActor (WKNavigationResponsePolicy) -> Void
        ) {
            heldResponses.append(decisionHandler)
        }

        func webView(_ webView: WKWebView, didCommit navigation: WKNavigation!) {
            commits.append((navigation, reveal.commit(navigation) == .awaitReady))
        }

        func webView(
            _ webView: WKWebView, didFailProvisionalNavigation navigation: WKNavigation!, withError error: any Error
        ) {
            if isNetworkProcessLoss(error) { networkProcessEnded = true }
            let cancelled = (error as NSError).code == NSURLErrorCancelled
            failures.append((navigation, reveal.reports(failureOf: navigation, cancelled: cancelled)))
        }

        func answerAll(_ policy: WKNavigationResponsePolicy) {
            let held = heldResponses
            heldResponses = []
            held.forEach { $0(policy) }
        }
    }

    private func page() throws -> (webView: WKWebView, window: Window, server: LocalHTTPServer, url: URL) {
        let server = try LocalHTTPServer(body: Data("<p>page</p>".utf8), contentType: "text/html; charset=utf-8")
        let url = server.start()
        let configuration = WKWebViewConfiguration()
        configuration.websiteDataStore = .nonPersistent()  // tests leave no cookies behind
        let webView = WKWebView(frame: .zero, configuration: configuration)
        let window = Window()
        webView.navigationDelegate = window
        return (webView, window, server, url)
    }

    /// Ends a page however its test ended. A test that stopped early can leave response
    /// decisions held, and WebKit raises over one released unanswered.
    private func finish(_ window: Window, _ server: LocalHTTPServer) {
        window.answerAll(.cancel)
        server.stop()
    }

    /// The load's commit arrives after the server failed (`superseded`), or, as a
    /// control, while it still runs.
    @Test(arguments: [false, true])
    func aLoadsCommitRevealsThePageOnlyIfNothingSupersededIt(superseded: Bool) async throws {
        let (webView, window, server, url) = try page()
        defer { finish(window, server) }
        let load = webView.load(URLRequest(url: url))
        window.reveal.submitted(load)
        #expect(try await window.eventually { window.heldResponses.count == 1 })
        if superseded { window.reveal.supersede() }  // showFailure, before the commit arrives
        window.answerAll(.allow)
        #expect(try await window.eventually { window.commits.count == 1 })
        #expect(window.commits.first?.navigation === load)
        #expect(window.commits.first?.revealed == !superseded)
        withExtendedLifetime(webView) {}
    }

    /// The load fails provisionally (its response refused) after the server failed, or,
    /// as a control, while it still runs.
    @Test(arguments: [false, true])
    func aLoadsProvisionalFailureIsReportedOnlyIfNothingSupersededIt(superseded: Bool) async throws {
        let (webView, window, server, url) = try page()
        defer { finish(window, server) }
        let load = webView.load(URLRequest(url: url))
        window.reveal.submitted(load)
        #expect(try await window.eventually { window.heldResponses.count == 1 })
        if superseded { window.reveal.supersede() }
        window.answerAll(.cancel)
        #expect(try await window.eventually { window.failures.count == 1 })
        #expect(window.failures.first?.navigation === load)
        #expect(window.failures.first?.reported == !superseded)
        #expect(window.commits.isEmpty)
        withExtendedLifetime(webView) {}
    }

    /// The server restarts and a replacement load starts while the old one waits: only
    /// the replacement reveals the page, and the old one's end changes nothing. Here WebKit
    /// ends the old one with a provisional failure that is not a cancel (WebKitErrorDomain
    /// 102 on macOS 26), which the Boolean took for the window's own: it showed a page
    /// error and never revealed the replacement's page.
    @Test func onlyTheReplacementLoadRevealsThePage() async throws {
        let (webView, window, server, url) = try page()
        defer { finish(window, server) }
        let old = webView.load(URLRequest(url: url))
        window.reveal.submitted(old)
        #expect(try await window.eventually { window.heldResponses.count == 1 })
        window.reveal.supersede()  // showStarting
        let new = webView.load(URLRequest(url: try #require(URL(string: url.absoluteString + "?after-restart"))))
        window.reveal.submitted(new)
        #expect(try await window.eventually { window.heldResponses.count == 2 })
        window.answerAll(.allow)
        #expect(try await window.eventually { window.commits.contains { $0.navigation === new } })
        #expect(window.commits.filter { $0.revealed }.map { $0.navigation } == [new])
        #expect(!window.failures.contains { $0.reported })
        withExtendedLifetime(webView) {}
    }

    /// What a window remembers of a load on its way, when Command-R loads its page again
    /// (review A5 on #433). While the load waits, `webView.url` names the page it is loading
    /// and the current history item the page committed before it, so the window remembers
    /// the page in flight before it stops the load; this records what `url` names after the
    /// stop, which is why the remembering comes first.
    @Test func aLoadOnItsWayIsTheURLUntilItStops() async throws {
        let (webView, window, server, url) = try page()
        defer { finish(window, server) }
        webView.load(URLRequest(url: url))
        #expect(try await window.eventually { window.heldResponses.count == 1 })
        window.answerAll(.allow)
        #expect(try await window.eventually { window.commits.count == 1 })
        let committed = try #require(webView.url)
        let next = try #require(URL(string: url.absoluteString + "?next"))
        webView.load(URLRequest(url: next))
        #expect(webView.url == next, "the load's page, as soon as it is submitted")
        #expect(try await window.eventually { window.heldResponses.count == 1 })
        #expect(webView.url == next, "the load's page, while its response waits")
        #expect(webView.backForwardList.currentItem?.url == committed)
        webView.stopLoading()
        window.answerAll(.cancel)
        #expect(try await window.eventually { webView.url == committed }, "after the stop, the committed page again")
        withExtendedLifetime(webView) {}
    }

    /// `PageReadyRequests` bridges `metabrowser:first-view-settled` from page JS to the app's
    /// `.defaultClient` world on SPA shells (`#preview-pane`), emits immediately on
    /// `DOMContentLoaded` for non-SPA pages, refuses sandboxed opaque origins via `allows`,
    /// and `WebContainerView.prepareWebViewForReveal()` unhides `webView` behind the opaque
    /// `statusView` (`!webView.isHiddenOrHasHiddenAncestor`) while `showsStatus` stays true.
    @Test func readyTimeRevealBridgesFirstViewSettledAndRefusesSandboxedOrigins() async throws {
        let html = """
            <!doctype html>
            <html><body>
            <div id="preview-pane"></div>
            <script>
            setTimeout(() => {
                window.dispatchEvent(new Event("metabrowser:first-view-settled"));
            }, 25);
            </script>
            </body></html>
            """
        let server = try LocalHTTPServer(body: Data(html.utf8), contentType: "text/html; charset=utf-8")
        defer { server.stop() }
        let url = server.start()
        let port = try #require(url.port)
        let policy = NavigationPolicy(origin: URL(string: "http://127.0.0.1:\(port)"))

        let readySignals = Recorder<Bool>()
        let pageReady = PageReadyRequests { _, frame in
            readySignals.append(PageReadyRequests.allows(frame, under: policy))
        }
        let configuration = WebConfiguration.make(pageReady: pageReady)
        configuration.websiteDataStore = .nonPersistent()
        let webView = DropAwareWebView(frame: NSRect(x: 0, y: 0, width: 640, height: 480), configuration: configuration)
        let statusView = NSView(frame: NSRect(x: 0, y: 0, width: 640, height: 480))
        let container = WebContainerView(webView: webView, statusView: statusView)
        container.frame = NSRect(x: 0, y: 0, width: 640, height: 480)
        container.layoutSubtreeIfNeeded()
        #expect(container.showsStatus)
        #expect(webView.isHidden)

        let delegate = Window()
        webView.navigationDelegate = delegate
        let nav = webView.load(URLRequest(url: url))
        delegate.reveal.submitted(nav)
        #expect(try await delegate.eventually { delegate.heldResponses.count == 1 })
        delegate.answerAll(.allow)
        #expect(try await delegate.eventually { delegate.commits.count == 1 })
        #expect(delegate.reveal.isAwaitingReady)

        // Reveal behind opaque statusView so WebKit keeps the view unhidden while painting.
        container.prepareWebViewForReveal()
        #expect(container.showsStatus)
        #expect(!webView.isHidden)
        #expect(!webView.isHiddenOrHasHiddenAncestor)
        #expect(!statusView.isHidden)

        #expect(try await delegate.eventually { readySignals.count == 1 })
        #expect(readySignals.all == [true])
        let didReveal = delegate.reveal.revealsOnReady()
        #expect(didReveal)
        #expect(!delegate.reveal.isAwaitingReady)
        container.showsStatus = false
        #expect(!container.showsStatus)
        #expect(!webView.isHidden)
        #expect(statusView.isHidden)

        // Non-SPA page (no #preview-pane) emits ready immediately on DOMContentLoaded.
        let plainServer = try LocalHTTPServer(body: Data("<p>plain</p>".utf8), contentType: "text/html; charset=utf-8")
        defer { plainServer.stop() }
        let plainURL = plainServer.start()
        let plainPort = try #require(plainURL.port)
        let plainPolicy = NavigationPolicy(origin: URL(string: "http://127.0.0.1:\(plainPort)"))
        let plainReady = Recorder<Bool>()
        let plainConfig = WebConfiguration.make(pageReady: PageReadyRequests { _, frame in
            plainReady.append(PageReadyRequests.allows(frame, under: plainPolicy))
        })
        plainConfig.websiteDataStore = .nonPersistent()
        let plainView = WKWebView(frame: .zero, configuration: plainConfig)
        plainView.load(URLRequest(url: plainURL))
        #expect(await eventually { plainReady.count == 1 })
        #expect(plainReady.all == [true])

        // Sandboxed opaque-origin document is refused by PageReadyRequests.allows.
        let sandboxServer = try LocalHTTPServer(
            body: Data("<p>sandboxed</p>".utf8),
            contentType: "text/html; charset=utf-8",
            headers: ["Content-Security-Policy: sandbox allow-scripts"])
        defer { sandboxServer.stop() }
        let sandboxURL = sandboxServer.start()
        let sandboxPort = try #require(sandboxURL.port)
        let sandboxPolicy = NavigationPolicy(origin: URL(string: "http://127.0.0.1:\(sandboxPort)"))
        let sandboxReady = Recorder<Bool>()
        let sandboxConfig = WebConfiguration.make(pageReady: PageReadyRequests { _, frame in
            sandboxReady.append(PageReadyRequests.allows(frame, under: sandboxPolicy))
        })
        sandboxConfig.websiteDataStore = .nonPersistent()
        let sandboxView = WKWebView(frame: .zero, configuration: sandboxConfig)
        sandboxView.load(URLRequest(url: sandboxURL))
        #expect(await eventually { sandboxReady.count == 1 })
        #expect(sandboxReady.all == [false])
        withExtendedLifetime((webView, plainView, sandboxView)) {}
    }
}
