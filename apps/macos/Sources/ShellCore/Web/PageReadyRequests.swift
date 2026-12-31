import WebKit

/// Signals when a folder page's initial SPA view has rendered and settled
/// (`metabrowser:first-view-settled`), or immediately on `DOMContentLoaded` for non-SPA
/// same-origin pages that have no `#preview-pane` shell.
///
/// Installed at `.atDocumentStart` in `.defaultClient` (`world`) so the listener is always
/// attached before `static/app.js` runs, and origin-gated via `allows(_:under:)` so opaque
/// sandboxed `/raw` documents, subframes, and external origins cannot trigger reveal.
public final class PageReadyRequests: NSObject, WKScriptMessageHandler {
    public static let handlerName = "metabrowserPageReady"
    public static var world: WKContentWorld { .defaultClient }

    /// Maximum wait after `didCommit` before revealing the web view even if a page fails
    /// to emit `metabrowser:first-view-settled` (for example, a broken script or slow
    /// third-party plugin), ensuring a window never wedges behind the status view.
    public static let fallbackTimeout: Duration = .milliseconds(2500)

    private static let scriptSource = """
        (() => {
            let sent = false;
            const notify = () => {
                if (sent) return;
                sent = true;
                window.webkit.messageHandlers.\(handlerName).postMessage({ url: location.href });
            };
            window.addEventListener("metabrowser:first-view-settled", notify, { once: true });
            const checkNonSPA = () => {
                if (!document.getElementById("preview-pane")) notify();
            };
            if (document.readyState === "loading") {
                document.addEventListener("DOMContentLoaded", checkNonSPA, { once: true });
            } else {
                checkNonSPA();
            }
        })();
        """

    private let onReady: (WKWebView, WKFrameInfo) -> Void

    public init(onReady: @escaping (WKWebView, WKFrameInfo) -> Void) {
        self.onReady = onReady
    }

    public func install(in configuration: WKWebViewConfiguration) {
        let controller = configuration.userContentController
        controller.addUserScript(WKUserScript(
            source: Self.scriptSource,
            injectionTime: .atDocumentStart,
            forMainFrameOnly: true,
            in: Self.world))
        controller.add(self, contentWorld: Self.world, name: Self.handlerName)
    }

    public func userContentController(_ controller: WKUserContentController, didReceive message: WKScriptMessage) {
        guard let webView = message.webView else { return }
        onReady(webView, message.frameInfo)
    }

    /// Only the main frame of a page served by the folder's own loopback server may signal
    /// ready-time reveal, refusing opaque sandboxed `/raw` documents, subframes, and
    /// external origins.
    public static func allows(_ frame: WKFrameInfo, under policy: NavigationPolicy) -> Bool {
        let origin = frame.securityOrigin
        return policy.isAppDocument(
            scheme: origin.protocol, host: origin.host, port: origin.port, isMainFrame: frame.isMainFrame)
    }
}
