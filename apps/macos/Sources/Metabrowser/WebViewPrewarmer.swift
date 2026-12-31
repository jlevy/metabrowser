import ShellViews
import WebKit

/// Pre-launches a single blank `DropAwareWebView` during app startup so WebKit's XPC
/// `WebContent`, `Networking`, and `GPU` helper processes are already warm by the time the
/// first folder server becomes ready.
final class WebViewPrewarmer {
    static let shared = WebViewPrewarmer()

    private var warmed: DropAwareWebView?

    private init() {}

    /// Spawns one blank web view if none is currently staged.
    func warm(makeWebView: () -> DropAwareWebView) {
        guard warmed == nil else { return }
        let view = makeWebView()
        view.loadHTMLString("", baseURL: nil)
        warmed = view
    }

    /// Consumes and returns the staged warm web view for the first `FolderPage`, or `nil`
    /// if none is waiting.
    func take() -> DropAwareWebView? {
        defer { warmed = nil }
        return warmed
    }

    /// Releases any unused warm web view cleanly before application termination.
    func tearDown() {
        warmed?.stopLoading()
        warmed = nil
    }
}
