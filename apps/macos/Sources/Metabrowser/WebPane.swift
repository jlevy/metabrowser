import AppKit
import ShellCore
import ShellViews
import WebKit

/// What shows a web pane: a popover over a folder's page today (`WebPopover`), and, as the
/// pane holds nothing of its host's, a window's own content later.
@MainActor protocol WebPaneHost: AnyObject {
    /// Closes the host, as Escape, Command-W, and Open in Browser do.
    func closePane(_ sender: Any?)
    /// Holds the host open while the pane shows an app-modal panel, or lets it close again.
    func holdPaneOpen(_ held: Bool)
}

/// A web view of a site's page (`WebSite`), below a one-line header of Back, Forward, the
/// page's location, Copy Link, and Open in Browser (mb-730z, first built for View on GitHub
/// in mb-4wqh).
///
/// The web view for a known site uses `WebDataStore`, so sign-in holds across windows
/// and relaunches. An ordinary external preview uses a temporary data store and its native
/// Open in Browser button for navigation outside its origin (`WebViewPolicy`). Opening it
/// on another site's page starts a new web view, with no history. A file dropped on it goes
/// to the site, and its zoom is its own (`WebConfiguration.makeWebPaneView`).
///
/// Its host (`WebPaneHost`) says when it shows and hides it. A hidden pane keeps its web
/// view for `WebPaneState.keptAfterClosing`, so showing it again on the same page soon after
/// shows it at once, as it was left, and then lets it go with its WebContent process, unless
/// the page holds text the user has not sent; `discard()` lets it go at once.
///
/// File panels and known sites' JavaScript dialogs (`WebViewUI`) show as app-modal panels,
/// while the host holds itself open behind them. Ordinary previews suppress JavaScript dialogs.
///
/// While the pane has the keyboard, the main menu's actions reach this controller, in its
/// host's responder chain, before the window behind it: Back, Forward, Reload Page, zoom,
/// and Open in Default Browser act on the pane, and Print and Find are off rather than
/// acting on the page hidden behind it.
final class WebPane: NSViewController, NSMenuItemValidation {
    /// The header's height: one row of small controls, as in a toolbar's accessory bar.
    static let headerHeight: CGFloat = 30

    private let isInspectable: Bool
    private(set) var webView: WKWebView?
    weak var host: (any WebPaneHost)?
    /// Between the host's showing the pane and its hiding it.
    private var isShown = false
    private lazy var ui = WebViewUI(
        policy: { [weak self] in self?.policy },
        present: { [weak self] request, answer in
            guard let self else { return answer(.dismissed) }
            present(request, answer: answer)
        },
        openExternally: { NSWorkspace.shared.open($0) })
    private var state = WebPaneState()
    /// Reloads after the web content process dies, as a folder's page does.
    private var recoveries = RecoveryBudget.webContent
    private var observations: [NSKeyValueObservation] = []
    /// Lets the web view go once the pane has stayed hidden for `keptAfterClosing`.
    private var release: Task<Void, Never>?
    private let page = NSView()
    private let back = WebPane.button(symbol: "chevron.backward", label: "Back")
    private let forward = WebPane.button(symbol: "chevron.forward", label: "Forward")
    private let location = NSTextField.selectableLabel()
    private let copyLink = WebPane.button(title: "Copy Link")
    private let openInBrowser = WebPane.button(title: "Open in Browser")
    private let errorOverlay = ErrorOverlayBackdropView()
    private let errorIcon = NSImageView()
    private let errorTitle = NSTextField.selectableWrappingLabel()
    private let errorSummary = NSTextField.selectableWrappingLabel()
    private let errorLocation = NSTextField.selectableLabel()
    private let reloadButton = ChromePushButton(title: "Reload", target: nil, action: nil)

    init(isInspectable: Bool) {
        self.isInspectable = isInspectable
        super.init(nibName: nil, bundle: nil)
    }

    @available(*, unavailable)
    required init?(coder: NSCoder) { fatalError("init(coder:) is not supported") }

    override func loadView() {
        for (button, action) in [
            (back, #selector(navigateBack(_:))), (forward, #selector(navigateForward(_:))),
            (copyLink, #selector(copyLink(_:))), (openInBrowser, #selector(openInDefaultBrowser(_:))),
        ] {
            button.target = self
            button.action = action
        }
        location.font = .systemFont(ofSize: NSFont.smallSystemFontSize)
        location.textColor = .secondaryLabelColor
        location.lineBreakMode = .byTruncatingMiddle
        location.maximumNumberOfLines = 1
        location.setContentCompressionResistancePriority(.defaultLow, for: .horizontal)
        location.setContentHuggingPriority(.defaultLow, for: .horizontal)

        let header = NSStackView(views: [back, forward, location, copyLink, openInBrowser])
        header.orientation = .horizontal
        header.spacing = 4
        header.edgeInsets = NSEdgeInsets(top: 0, left: 8, bottom: 0, right: 8)
        header.setCustomSpacing(8, after: forward)
        header.setCustomSpacing(8, after: location)
        let line = NSBox()
        line.boxType = .separator
        let root = NSView()
        for view in [header, line, page] as [NSView] {
            view.translatesAutoresizingMaskIntoConstraints = false
            root.addSubview(view)
        }
        NSLayoutConstraint.activate([
            header.topAnchor.constraint(equalTo: root.topAnchor),
            header.leadingAnchor.constraint(equalTo: root.leadingAnchor),
            header.trailingAnchor.constraint(equalTo: root.trailingAnchor),
            header.heightAnchor.constraint(equalToConstant: Self.headerHeight),
            line.topAnchor.constraint(equalTo: header.bottomAnchor),
            line.leadingAnchor.constraint(equalTo: root.leadingAnchor),
            line.trailingAnchor.constraint(equalTo: root.trailingAnchor),
            page.topAnchor.constraint(equalTo: line.bottomAnchor),
            page.leadingAnchor.constraint(equalTo: root.leadingAnchor),
            page.trailingAnchor.constraint(equalTo: root.trailingAnchor),
            page.bottomAnchor.constraint(equalTo: root.bottomAnchor),
        ])
        view = root
        buildErrorOverlay()
        showLocation()
        showHistory()
    }

    private func buildErrorOverlay() {
        errorOverlay.translatesAutoresizingMaskIntoConstraints = false
        errorOverlay.isHidden = true

        errorIcon.symbolConfiguration = NSImage.SymbolConfiguration(pointSize: 28, weight: .regular)
        errorIcon.contentTintColor = .secondaryLabelColor

        errorTitle.font = .systemFont(ofSize: NSFont.systemFontSize(for: .regular) + 2, weight: .semibold)
        errorTitle.textColor = .labelColor
        errorTitle.alignment = .center
        errorTitle.maximumNumberOfLines = 2

        errorSummary.font = .systemFont(ofSize: NSFont.systemFontSize(for: .regular))
        errorSummary.textColor = .secondaryLabelColor
        errorSummary.alignment = .center
        errorSummary.maximumNumberOfLines = 4

        errorLocation.font = .systemFont(ofSize: NSFont.smallSystemFontSize)
        errorLocation.textColor = .tertiaryLabelColor
        errorLocation.lineBreakMode = .byTruncatingMiddle
        errorLocation.maximumNumberOfLines = 1
        errorLocation.alignment = .center

        reloadButton.target = self
        reloadButton.action = #selector(reloadPage(_:))
        reloadButton.bezelStyle = .rounded
        reloadButton.controlSize = .regular

        let stack = NSStackView(views: [errorIcon, errorTitle, errorSummary, errorLocation, reloadButton])
        stack.orientation = .vertical
        stack.alignment = .centerX
        stack.spacing = 8
        stack.setCustomSpacing(12, after: errorIcon)
        stack.setCustomSpacing(14, after: errorLocation)
        stack.translatesAutoresizingMaskIntoConstraints = false

        errorOverlay.addSubview(stack)
        page.addSubview(errorOverlay)
        NSLayoutConstraint.activate([
            errorOverlay.topAnchor.constraint(equalTo: page.topAnchor),
            errorOverlay.leadingAnchor.constraint(equalTo: page.leadingAnchor),
            errorOverlay.trailingAnchor.constraint(equalTo: page.trailingAnchor),
            errorOverlay.bottomAnchor.constraint(equalTo: page.bottomAnchor),
            stack.centerXAnchor.constraint(equalTo: errorOverlay.centerXAnchor),
            stack.centerYAnchor.constraint(equalTo: errorOverlay.centerYAnchor),
            stack.leadingAnchor.constraint(greaterThanOrEqualTo: errorOverlay.leadingAnchor, constant: 32),
            stack.trailingAnchor.constraint(lessThanOrEqualTo: errorOverlay.trailingAnchor, constant: -32),
            stack.widthAnchor.constraint(lessThanOrEqualToConstant: 360),
        ])
    }

    private static func button(symbol: String, label: String) -> ChromeButton {
        let button = ChromeButton()
        button.image = NSImage(systemSymbolName: symbol, accessibilityDescription: label) ?? NSImage()
        button.imagePosition = .imageOnly
        button.controlSize = .small
        button.minimumIntrinsicSize = NSSize(
            width: NativeChromeStyle.titleBarControlHeight,
            height: NativeChromeStyle.titleBarControlHeight)
        button.toolTip = label
        button.setAccessibilityLabel(label)
        button.syncChromeState(animated: false)
        return button
    }

    private static func button(title: String) -> ChromeButton {
        let button = ChromeButton()
        button.title = title
        button.controlSize = .small
        button.font = .systemFont(ofSize: NSFont.smallSystemFontSize)
        button.contentPadding = NSEdgeInsets(top: 3, left: 7, bottom: 3, right: 7)
        button.syncChromeState(animated: false)
        return button
    }

    // MARK: - Showing

    /// The policy of the site the pane was last opened on (`WebPaneState.site`).
    var policy: WebViewPolicy? { state.site.map(WebViewPolicy.init(site:)) }

    /// Opens the pane on `page`, or as it was left when it was last opened on it. A page on
    /// another site than the last starts a new web view (`WebPaneState.open`).
    func open(_ page: WebSite.Page) {
        loadViewIfNeeded()
        let opening = state.open(page, hasPage: hasPage)
        if opening.replacesWebView { dropWebView() }
        let webView = webView ?? makeWebView()
        showLocation()
        hideErrorOverlay()
        if let load = opening.load {
            webView.load(URLRequest(url: load))
        }
    }

    /// Gives the web view the keyboard, once the host shows the pane.
    func focus() { webView?.window?.makeFirstResponder(webView) }

    /// Reload Page, and after Metabrowser > Clear Website Data…: retries a failed
    /// navigation, loads the initial page if none committed yet, or reloads the committed page.
    func reload() {
        guard let webView else { return }
        let page = state.pageToLoad(hasPage: hasPage)
        hideErrorOverlay()
        if let page {
            webView.load(URLRequest(url: page))
        } else {
            webView.reload()
        }
    }

    /// After Metabrowser > Clear Website Data…: reloads, signed out, if what was cleared
    /// includes the pane's site's data (`WebPaneState.reloads(after:)`).
    func reload(after clearing: WebDataClearing) {
        if state.reloads(after: clearing) { reload() }
    }

    /// Lets the web view go at once: the page gave up its web view, or it closes.
    func discard() { letWebViewGo() }

    /// The host is about to show the pane.
    func hostWillShow() {
        isShown = true
        release?.cancel()
        release = nil
    }

    /// The host hid the pane.
    func hostDidHide() {
        isShown = false
        if webView != nil { releaseLater() }
    }

    /// Whether the web view has a committed page: a first load that failed leaves none.
    private var hasPage: Bool { webView?.backForwardList.currentItem != nil }

    private func makeWebView() -> WKWebView {
        let webView = WebConfiguration.makeWebPaneView(
            isInspectable: isInspectable, preview: state.site?.previewOrigin != nil)
        webView.navigationDelegate = self
        webView.uiDelegate = ui
        webView.frame = page.bounds
        webView.autoresizingMask = [.width, .height]
        page.addSubview(webView, positioned: .below, relativeTo: errorOverlay)
        observations = [
            webView.observe(\.url) { [weak self] _, _ in MainActor.assumeIsolated { self?.showLocation() } },
            webView.observe(\.canGoBack) { [weak self] _, _ in MainActor.assumeIsolated { self?.showHistory() } },
            webView.observe(\.canGoForward) { [weak self] _, _ in MainActor.assumeIsolated { self?.showHistory() } },
        ]
        self.webView = webView
        return webView
    }

    /// Lets the web view go, and with it what the pane was opened for.
    private func letWebViewGo() {
        state.discard()
        dropWebView()
    }

    /// Lets the web view go, keeping `state`, as opening it on another site does.
    private func dropWebView() {
        release?.cancel()
        release = nil
        hideErrorOverlay()
        guard let webView else { return }
        observations = []
        webView.stopLoading()
        webView.navigationDelegate = nil
        webView.uiDelegate = nil
        webView.removeFromSuperview()
        self.webView = nil
        showLocation()
        showHistory()
    }

    /// Lets the web view go after `keptAfterClosing`, unless the pane showed again, or the
    /// page holds text the user has not sent (`WebPaneState.unsentTextProbe`),
    /// which keeps it for another while.
    private func releaseLater() {
        release?.cancel()
        release = Task { [weak self] in
            try? await Task.sleep(for: WebPaneState.keptAfterClosing)
            guard !Task.isCancelled, let self, !isShown, let webView else { return }
            let unsent = try? await webView.evaluateJavaScript(
                WebPaneState.unsentTextProbe, in: nil, contentWorld: .defaultClient)
            guard !Task.isCancelled, !isShown else { return }
            if unsent as? Bool == true { releaseLater() } else { letWebViewGo() }
        }
    }

    // MARK: - The page's panels

    /// Shows what the page asked for as an app-modal panel, with the host held open behind
    /// it: a transient popover would close as the panel takes the keyboard.
    private func present(_ request: WebViewUI.Request, answer: @escaping @MainActor (WebViewUI.Answer) -> Void) {
        let held = host
        held?.holdPaneOpen(true)
        defer { held?.holdPaneOpen(false) }
        switch request {
        case .alert(let message):
            let alert = NSAlert()
            alert.messageText = message
            alert.runModal()
            answer(.dismissed)
        case .confirm(let message):
            let alert = NSAlert()
            alert.messageText = message
            alert.addButton(withTitle: "OK")
            alert.addButton(withTitle: "Cancel")
            answer(.confirmed(alert.runModal() == .alertFirstButtonReturn))
        case .prompt(let prompt, let defaultText):
            let alert = NSAlert()
            alert.messageText = prompt
            alert.addButton(withTitle: "OK")
            alert.addButton(withTitle: "Cancel")
            let field = NSTextField(string: defaultText ?? "")
            field.frame = NSRect(x: 0, y: 0, width: 280, height: 24)
            alert.accessoryView = field
            answer(.text(alert.runModal() == .alertFirstButtonReturn ? field.stringValue : nil))
        case .openFiles(let multiple, let directories):
            let panel = NSOpenPanel()
            panel.allowsMultipleSelection = multiple
            panel.canChooseDirectories = directories
            answer(.files(panel.runModal() == .OK ? panel.urls : nil))
        }
    }

    /// The page the pane shows, for Copy Link and Open in Browser: the web view's, while it
    /// is one of its site's, or else the one it was opened on.
    private var shownPage: URL? {
        if let url = webView?.url, state.site?.staysInView(url) == true { return url }
        return state.openedFor
    }

    private func showLocation() {
        location.stringValue = WebLocation.text(shownPage)
        location.toolTip = shownPage?.absoluteString
        openInBrowser.toolTip = browserDestination?.absoluteString
    }

    private func showHistory() {
        back.isEnabled = webView?.canGoBack ?? false
        forward.isEnabled = webView?.canGoForward ?? false
    }

    private func showFailure(_ error: any Error, url: URL?) {
        guard let classified = WebPaneError.classify(error, url: url) else { return }
        state.noteFailure(WebPaneError.failingURL(for: error, fallback: url))
        AppLog.app.error("web pane load failed: \(error, privacy: .public)")
        let symbolName: String = switch classified.kind {
        case .offline: "wifi.slash"
        case .localServerUnreachable: "bolt.horizontal.circle"
        case .timedOut: "clock.badge.exclamationmark"
        case .secureConnectionFailed: "lock.slash"
        case .loadFailed: "exclamationmark.triangle"
        }
        errorIcon.image = NSImage(systemSymbolName: symbolName, accessibilityDescription: classified.title)
        errorTitle.stringValue = classified.title
        errorSummary.stringValue = classified.summary
        if let locationText = classified.location, !locationText.isEmpty {
            errorLocation.stringValue = locationText
            errorLocation.toolTip = locationText
            errorLocation.isHidden = false
        } else {
            errorLocation.stringValue = ""
            errorLocation.toolTip = nil
            errorLocation.isHidden = true
        }
        reloadButton.title = classified.reloadLabel
        errorOverlay.isHidden = false
    }

    private func hideErrorOverlay() {
        state.clearFailure()
        errorOverlay.isHidden = true
    }

    // MARK: - Actions, from the header or the main menu

    @objc func navigateBack(_ sender: Any?) { webView?.goBack() }
    @objc func navigateForward(_ sender: Any?) { webView?.goForward() }
    @objc func reloadPage(_ sender: Any?) { reload() }

    // The site at its own zoom, apart from the pages' remembered one and never saved.
    @objc func actualSize(_ sender: Any?) { webView?.pageZoom = 1 }
    @objc func zoomIn(_ sender: Any?) { webView.map { $0.pageZoom = PageZoom.zoomedIn($0.pageZoom) } }
    @objc func zoomOut(_ sender: Any?) { webView.map { $0.pageZoom = PageZoom.zoomedOut($0.pageZoom) } }

    /// Off while the pane has the keyboard (`validateMenuItem`), so neither prints nor
    /// searches the page hidden behind it.
    @objc func printPage(_ sender: Any?) {}
    @objc func performFindAction(_ sender: Any?) {}

    private var browserDestination: URL? {
        state.site?.previewOrigin == nil ? shownPage : state.openedFor
    }

    /// Opens the clicked URL for an external preview, or the visible page for View on GitHub.
    @objc func openInDefaultBrowser(_ sender: Any?) {
        guard let page = browserDestination else { return NSSound.beep() }
        NSWorkspace.shared.open(page)
        host?.closePane(sender)
    }

    /// The header's Copy Link: the page the pane shows, as a URL and as text.
    @objc func copyLink(_ sender: Any?) {
        guard let page = shownPage else { return NSSound.beep() }
        let board = NSPasteboard.general
        board.clearContents()
        board.writeObjects([page as NSURL])
        board.setString(page.absoluteString, forType: .string)
    }

    /// Command-W closes the host, not the window behind it.
    @objc func performClose(_ sender: Any?) { host?.closePane(sender) }

    override func cancelOperation(_ sender: Any?) { host?.closePane(sender) }

    func validateMenuItem(_ item: NSMenuItem) -> Bool {
        switch item.action {
        case #selector(navigateBack(_:)): webView?.canGoBack ?? false
        case #selector(navigateForward(_:)): webView?.canGoForward ?? false
        case #selector(reloadPage(_:)), #selector(actualSize(_:)), #selector(zoomIn(_:)), #selector(zoomOut(_:)):
            webView != nil
        case #selector(openInDefaultBrowser(_:)), #selector(copyLink(_:)): shownPage != nil
        case #selector(printPage(_:)), #selector(performFindAction(_:)): false
        default: true
        }
    }
}

extension WebPane: WKNavigationDelegate {
    func webView(
        _ webView: WKWebView, decidePolicyFor action: WKNavigationAction,
        decisionHandler: @escaping @MainActor (WKNavigationActionPolicy) -> Void
    ) {
        guard let policy else { return decisionHandler(.cancel) }
        let linkClick = action.navigationType == .linkActivated
        let decision = policy.decide(
            action.request.url, isMainFrame: action.targetFrame?.isMainFrame ?? true,
            byUser: [.linkActivated, .formSubmitted, .formResubmitted].contains(action.navigationType),
            shouldDownload: action.shouldPerformDownload,
            wantsNewWindow: linkClick && action.modifierFlags.contains(.command))
        decisionHandler(follow(decision) ? .allow : .cancel)
    }

    func webView(
        _ webView: WKWebView, decidePolicyFor response: WKNavigationResponse,
        decisionHandler: @escaping @MainActor (WKNavigationResponsePolicy) -> Void
    ) {
        guard response.isForMainFrame else { return decisionHandler(.allow) }
        guard let policy else { return decisionHandler(.cancel) }
        let disposition = (response.response as? HTTPURLResponse)?.value(forHTTPHeaderField: "Content-Disposition")
        let decision = policy.decideResponse(
            response.response.url,
            ResponsePolicy.decide(canShowMIMEType: response.canShowMIMEType, contentDisposition: disposition))
        decisionHandler(follow(decision) ? .allow : .cancel)
    }

    /// Carries out `decision`, and says whether WebKit goes on with the load.
    private func follow(_ decision: NavigationDecision) -> Bool {
        switch decision {
        case .allow: return true
        case .openExternally(let url):
            NSWorkspace.shared.open(url)
            return false
        case .download, .openInNewWindow, .cancel: return false
        }
    }

    func webView(_ webView: WKWebView, didCommit navigation: WKNavigation!) {
        hideErrorOverlay()
        showLocation()
    }

    func webView(_ webView: WKWebView, didFinish navigation: WKNavigation!) {
        hideErrorOverlay()
        showLocation()
    }

    func webView(_ webView: WKWebView, didFailProvisionalNavigation navigation: WKNavigation!, withError error: any Error) {
        showFailure(error, url: webView.url ?? state.openedFor)
    }

    func webView(_ webView: WKWebView, didFail navigation: WKNavigation!, withError error: any Error) {
        showFailure(error, url: webView.url ?? state.openedFor)
    }

    func webViewWebContentProcessDidTerminate(_ webView: WKWebView) {
        if recoveries.allow() { reload() }  // a page that never committed loads again
    }
}

/// Solid system-adaptive window background behind `WebPane`'s native error overlay so
/// Light and Dark appearance changes repaint cleanly without letting a blank white web view
/// show through.
private final class ErrorOverlayBackdropView: NSView {
    override var wantsUpdateLayer: Bool { true }

    override init(frame frameRect: NSRect) {
        super.init(frame: frameRect)
        wantsLayer = true
    }

    @available(*, unavailable)
    required init?(coder: NSCoder) { fatalError("unused") }

    override func updateLayer() {
        layer?.backgroundColor = NSColor.windowBackgroundColor.cgColor
    }
}
