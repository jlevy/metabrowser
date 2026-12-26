import WebKit

/// The configurations every folder window's web views are built from.
public enum WebConfiguration {
    /// The `window.webkit.messageHandlers` name posted by the Cloud Status popover's
    /// "Open full logs" button (`src/metabrowser/static/health-status.js`).
    public static let openEventLogHandlerName = "metabrowserOpenEventLog"

    /// A window's page: persistent cookies and local storage in the default store, since
    /// Metabrowser keeps its preferences in host-only cookies that every folder's server
    /// shares across ports, element full screen, the rules in `restrict(_:)`, and, given
    /// them, the page's own Print button (`PagePrintRequests`), its links marked to open
    /// in a web pane (`WebViewRequests`), its links marked to open a file in its default
    /// app (`OpenFileRequests`), its navigation-history bridge (`NavigationHistoryRequests`),
    /// and its Cloud Status "Open full logs" bridge (`EventLogRequests`), with the host
    /// descriptor that names the actions those handlers answer (`HostDescriptor`).
    public static func make(
        pagePrints: PagePrintRequests? = nil, webViews: WebViewRequests? = nil, openFiles: OpenFileRequests? = nil,
        navigationHistory: NavigationHistoryRequests? = nil, openEventLog: EventLogRequests? = nil
    ) -> WKWebViewConfiguration {
        let configuration = WKWebViewConfiguration()
        configuration.websiteDataStore = .default()
        configuration.preferences.isElementFullscreenEnabled = true
        restrict(configuration)
        pagePrints?.install(in: configuration)
        webViews?.install(in: configuration)
        openFiles?.install(in: configuration)
        navigationHistory?.install(in: configuration)
        openEventLog?.install(in: configuration)
        let actions = [openFiles == nil ? nil : OpenFileRequests.action,
                       navigationHistory == nil ? nil : NavigationHistoryRequests.action].compactMap { $0 }
        HostDescriptor.install(actions: actions, in: configuration)
        return configuration
    }

    /// A web pane uses a temporary store for an ordinary preview and `WebDataStore.shared`
    /// for a known site. Both have element full screen and the rules in `restrict(_:)`.
    public static func makeWebPane(preview: Bool = false) -> WKWebViewConfiguration {
        let configuration = WKWebViewConfiguration()
        configuration.websiteDataStore = preview ? .nonPersistent() : WebDataStore.shared
        configuration.preferences.isElementFullscreenEnabled = true
        restrict(configuration)
        return configuration
    }

    /// A web pane's web view, on `makeWebPane()`: a plain `WKWebView`, so a file dropped on
    /// it reaches the site, as a screenshot dropped on a GitHub comment box should, where a
    /// folder's page, a `DropAwareWebView`, opens a dropped file in Metabrowser. Its zoom is
    /// its own: it starts at 100%, never at the pages' remembered zoom, and is never saved.
    public static func makeWebPaneView(isInspectable: Bool, preview: Bool = false) -> WKWebView {
        let webView = WKWebView(frame: .zero, configuration: makeWebPane(preview: preview))
        webView.isInspectable = isInspectable
        webView.allowsBackForwardNavigationGestures = true
        return webView
    }

    /// What a page may not do by itself. Applied again to the configuration WebKit hands
    /// to `createWebViewWith`, so a window a page opens follows the same rules.
    ///
    /// - `javaScriptCanOpenWindowsAutomatically` off: `window.open` needs a user gesture.
    ///   macOS defaults it to on (`WKPreferences.h`), and the navigation policy allows the
    ///   server's own origin, so a previewed HTML file could otherwise open window after
    ///   window of the folder without a click.
    public static func restrict(_ configuration: WKWebViewConfiguration) {
        configuration.preferences.javaScriptCanOpenWindowsAutomatically = false
    }
}

/// Bridges the Cloud Status popover's "Open full logs" button
/// (`window.webkit.messageHandlers.metabrowserOpenEventLog.postMessage({})` in
/// `src/metabrowser/static/health-status.js`) to the native macOS Event Log window.
public final class EventLogRequests: NSObject, WKScriptMessageHandler {
    public static let handlerName = WebConfiguration.openEventLogHandlerName

    private let onRequest: (WKWebView, WKFrameInfo) -> Void

    public init(onRequest: @escaping (WKWebView, WKFrameInfo) -> Void) {
        self.onRequest = onRequest
    }

    public func install(in configuration: WKWebViewConfiguration) {
        configuration.userContentController.add(self, name: Self.handlerName)
    }

    public func userContentController(_ controller: WKUserContentController, didReceive message: WKScriptMessage) {
        guard let webView = message.webView else { return }
        onRequest(webView, message.frameInfo)
    }

    /// Only the main frame of a page served by the folder's own loopback server may ask to
    /// open the native Event Log window, refusing opaque sandboxed `/raw` documents,
    /// subframes, and external origins.
    public static func allows(_ frame: WKFrameInfo, under policy: NavigationPolicy) -> Bool {
        let origin = frame.securityOrigin
        return policy.isAppDocument(
            scheme: origin.protocol, host: origin.host, port: origin.port, isMainFrame: frame.isMainFrame)
    }
}

/// Non-retaining `WKScriptMessageHandler` forwarding proxy so registering an instance
/// handler on `WKUserContentController` never creates a retain cycle.
public final class WeakScriptMessageHandler: NSObject, WKScriptMessageHandler {
    public private(set) weak var target: (any WKScriptMessageHandler)?

    public init(_ target: any WKScriptMessageHandler) {
        self.target = target
    }

    public func userContentController(_ controller: WKUserContentController, didReceive message: WKScriptMessage) {
        target?.userContentController(controller, didReceive: message)
    }
}

/// Where every web pane keeps what its sites store: their sign-in cookies, local storage,
/// and cache, as one browser profile does.
///
/// One persistent `WKWebsiteDataStore`, named by `identifier`, serves the pane in every
/// window, for every site (`WebSite.known`), so signing in to a site once holds in
/// all of them, and WebKit keeps it on disk, under
/// `~/Library/WebKit/<bundle identifier>/WebsiteDataStore/`, so it holds after a relaunch.
/// Each build variant has its own bundle identifier and so its own store. WebKit keeps each
/// site's cookies and storage apart within it, by site, as in a browser.
///
/// It is a store of its own, not the default one the folders' pages use, so a page a
/// folder's server serves never shares a cookie jar with a site, and clearing it
/// (Metabrowser > Clear Website Data…) signs you out of a site, or of all of them, without
/// touching Metabrowser's own preferences or any page's local storage.
public enum WebDataStore {
    /// Fixed for the life of the app: a new identifier is a new, empty store, which would
    /// sign everyone out and leave the old one on disk. It is the identifier the GitHub
    /// popover's store had before the store served every site (mb-730z), so that sign-in
    /// holds.
    public static let identifier = UUID(uuidString: "5DE648DD-D5B9-4F54-8403-7DAF088E158C")!

    /// The one store, made once and kept, so every pane's web view holds the same instance.
    public static let shared = WKWebsiteDataStore(forIdentifier: identifier)

    /// The sites that have stored something in `store`, by the name WebKit gives each
    /// record, its registrable domain, such as `github.com`, sorted.
    public static func sites(in store: WKWebsiteDataStore = shared) async -> [String] {
        let records = await store.dataRecords(ofTypes: WKWebsiteDataStore.allWebsiteDataTypes())
        return Set(records.map(\.displayName)).sorted()
    }

    /// Removes what `clearing` names from `store`: the sites' data by `sites()`'s names, or
    /// everything, which signs you out of each.
    public static func clear(_ clearing: WebDataClearing, in store: WKWebsiteDataStore = shared) async {
        let types = WKWebsiteDataStore.allWebsiteDataTypes()
        switch clearing {
        case .cancelled:
            return
        case .all:
            await store.removeData(ofTypes: types, modifiedSince: .distantPast)
        case .sites(let sites):
            let records = await store.dataRecords(ofTypes: types).filter { sites.contains($0.displayName) }
            await store.removeData(ofTypes: types, for: records)
        }
    }
}
