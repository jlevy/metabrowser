import Foundation
import Testing
import WebKit
@testable import ShellCore

/// Counts the windows a page asks for.
private final class WindowRequests: NSObject, WKUIDelegate, WKNavigationDelegate {
    var count = 0
    var loaded = false

    func webView(
        _ webView: WKWebView, createWebViewWith configuration: WKWebViewConfiguration,
        for action: WKNavigationAction, windowFeatures: WKWindowFeatures
    ) -> WKWebView? {
        count += 1
        return nil
    }

    func webView(_ webView: WKWebView, didFinish navigation: WKNavigation!) { loaded = true }
}

/// The popup rule in a real `WKWebView`: the navigation policy's tests cannot see it,
/// since WebKit decides before it asks the app (review finding B2 on #341). Runs in a
/// process of its own; see `ignoreSIGPIPELikeTheApp`.
@Suite struct WebConfigurationTests {
    init() { ignoreSIGPIPELikeTheApp() }

    /// A page of the folder's own server that opens two more of its pages as it loads.
    private let selfOpeningPage = """
        <script>
        window.open('/view/one');
        setTimeout(() => window.open('/view/two'), 0);
        </script>
        <button id="open" onclick="window.open('/view/three')">Open</button>
        """
    private let origin = URL(string: "http://127.0.0.1:8411/view/")!

    private func load(_ configuration: WKWebViewConfiguration) async -> (WKWebView, WindowRequests) {
        let webView = WKWebView(frame: .zero, configuration: configuration)
        let requests = WindowRequests()
        webView.uiDelegate = requests
        webView.navigationDelegate = requests
        webView.loadHTMLString(selfOpeningPage, baseURL: origin)
        #expect(await eventually { requests.loaded })
        try? await Task.sleep(for: .milliseconds(200))  // the timer's window.open
        return (webView, requests)
    }

    private static func ephemeral(_ configuration: WKWebViewConfiguration) -> WKWebViewConfiguration {
        configuration.websiteDataStore = .nonPersistent()  // tests leave no cookies behind
        return configuration
    }

    @Test func aPageCannotOpenWindowsByItself() async {
        let (webView, requests) = await load(Self.ephemeral(WebConfiguration.make()))
        #expect(requests.count == 0)
        withExtendedLifetime(webView) {}
    }

    /// The control: WebKit's own default lets the same page open both windows, so the
    /// test above sees the setting and not a page that never ran.
    @Test func macOSWouldLetItWithoutTheRule() async {
        let (webView, requests) = await load(Self.ephemeral(WKWebViewConfiguration()))
        #expect(requests.count == 2)
        withExtendedLifetime(webView) {}
    }

    /// Script the app evaluates runs with a user gesture, as a click does, so a page's
    /// own button still opens its window.
    @Test func aUserActivatedWindowStillOpens() async throws {
        let (webView, requests) = await load(Self.ephemeral(WebConfiguration.make()))
        _ = try await webView.evaluateJavaScript("document.getElementById('open').click()")
        #expect(await eventually { requests.count == 1 })
    }

    @Test func aChildWindowsConfigurationIsRestrictedToo() {
        let configuration = WKWebViewConfiguration()
        #expect(configuration.preferences.javaScriptCanOpenWindowsAutomatically)  // the macOS default
        WebConfiguration.restrict(configuration)
        #expect(!configuration.preferences.javaScriptCanOpenWindowsAutomatically)
    }

    @Test func inactiveSchedulingPolicyUsesThrottleForPagesAndWebPanes() {
        #expect(WebConfiguration.make().preferences.inactiveSchedulingPolicy == .throttle)
        #expect(WebConfiguration.makeWebPane(preview: false).preferences.inactiveSchedulingPolicy == .throttle)
        #expect(WebConfiguration.makeWebPane(preview: true).preferences.inactiveSchedulingPolicy == .throttle)
    }

    @Test func openEventLogMessageBridgeDeliversOnlyForAppOriginMainFrame() async throws {
        #expect(WebConfiguration.openEventLogHandlerName == "metabrowserOpenEventLog")
        #expect(EventLogRequests.handlerName == "metabrowserOpenEventLog")

        let server = try LocalHTTPServer(
            body: Data(#"<button id="logs" onclick="window.webkit.messageHandlers.metabrowserOpenEventLog.postMessage({})">Logs</button>"#.utf8),
            contentType: "text/html; charset=utf-8")
        defer { server.stop() }
        let url = server.start()
        let port = try #require(url.port)
        let policy = NavigationPolicy(origin: URL(string: "http://127.0.0.1:\(port)"))

        let received = Recorder<Bool>()
        let allowed = Recorder<Bool>()
        let eventLogs = EventLogRequests { _, frame in
            received.append(frame.isMainFrame)
            if EventLogRequests.allows(frame, under: policy) { allowed.append(true) }
        }
        let configuration = Self.ephemeral(WebConfiguration.make(openEventLog: eventLogs))
        let webView = WKWebView(frame: .zero, configuration: configuration)
        let requests = WindowRequests()
        webView.navigationDelegate = requests
        webView.load(URLRequest(url: url))
        #expect(await eventually { requests.loaded })

        _ = try await webView.evaluateJavaScript("document.getElementById('logs').click(); 0")
        #expect(await eventually { received.count == 1 })
        #expect(allowed.count == 1)

        // Sandboxed opaque origin must be refused by EventLogRequests.allows.
        let sandboxedServer = try LocalHTTPServer(
            body: Data(#"<script>window.webkit.messageHandlers.metabrowserOpenEventLog.postMessage({});</script>"#.utf8),
            contentType: "text/html; charset=utf-8",
            headers: ["Content-Security-Policy: sandbox allow-scripts"])
        defer { sandboxedServer.stop() }
        let sandboxURL = sandboxedServer.start()
        let sandboxPort = try #require(sandboxURL.port)
        let sandboxPolicy = NavigationPolicy(origin: URL(string: "http://127.0.0.1:\(sandboxPort)"))
        let sandboxReceived = Recorder<Bool>()
        let sandboxAllowed = Recorder<Bool>()
        let sandboxEventLogs = EventLogRequests { _, frame in
            sandboxReceived.append(frame.isMainFrame)
            if EventLogRequests.allows(frame, under: sandboxPolicy) { sandboxAllowed.append(true) }
        }
        let sandboxConfig = Self.ephemeral(WebConfiguration.make(openEventLog: sandboxEventLogs))
        let sandboxView = WKWebView(frame: .zero, configuration: sandboxConfig)
        let sandboxWatcher = WindowRequests()
        sandboxView.navigationDelegate = sandboxWatcher
        sandboxView.load(URLRequest(url: sandboxURL))
        #expect(await eventually { sandboxReceived.count == 1 })
        #expect(sandboxAllowed.count == 0)
        withExtendedLifetime((webView, sandboxView)) {}
    }
}
