import CoreGraphics
import Foundation
import Testing
@testable import ShellCore

@Suite struct WebSitePageTests {
    @Test func theButtonsPagesOnGitHubAreShown() {
        for href in [
            "https://github.com/octo/demo/blob/main/docs/guide.md",
            "https://github.com/octo/demo/tree/0123456789abcdef0123456789abcdef01234567/docs",
            "https://github.com/octo/demo/blob/main/docs/a%20b/%E9%9B%AA%20(1).md",
            "https://github.com/octo/demo/pull/12", "https://github.com/octo/demo/commit/0123456",
            "https://GitHub.com/octo/demo/tree/main",
            "https://github.com:443/octo/demo/tree/main",
        ] {
            #expect(WebSite.page(href)?.url.absoluteString == href, "\(href)")
            #expect(WebSite.page(href)?.site == .gitHub, "\(href)")
        }
    }

    /// Only a known site's page hosts, which for GitHub is github.com itself: a marked link
    /// anywhere else opens no pane.
    @Test func anythingElseIsIgnored() {
        for href in [
            "", "about:blank", "javascript:alert(1)", "http://github.com/octo/demo",
            "https://www.github.com/octo/demo", "https://gist.github.com/octo/1",
            "https://raw.githubusercontent.com/octo/demo/main/a.md", "https://github.io/octo",
            "https://github.com.example.com/octo/demo", "https://example.com/?u=https://github.com/",
            "https://user@github.com/octo/demo", "https://github.com:8443/octo/demo",
            "https://%67ithub.com/octo/demo", "file:///tmp/a.md",
            "https://github.com/" + String(repeating: "a", count: WebSite.maximumPageLength),
        ] {
            #expect(WebSite.page(href) == nil, "\(href.prefix(80))")
        }
    }
}

@Suite struct WebLocationTests {
    private func location(_ text: String) -> String { WebLocation.text(URL(string: text)) }

    @Test func itIsTheHostAndPathWithoutTheSchemeQueryOrFragment() {
        #expect(location("https://github.com/octo/demo/blob/main/README.md?plain=1#L3")
            == "github.com/octo/demo/blob/main/README.md")
        #expect(location("https://github.com/octo/demo/tree/main/docs/") == "github.com/octo/demo/tree/main/docs")
        #expect(location("https://github.com/") == "github.com")
        #expect(location("https://GitHub.com/login") == "github.com/login")
    }

    @Test func itDecodesThePathForReading() {
        #expect(location("https://github.com/octo/demo/blob/main/a%20b/%E9%9B%AA%20(1).md")
            == "github.com/octo/demo/blob/main/a b/雪 (1).md")
    }

    /// A line break or a bidirectional override in a decoded path could break the line or
    /// reorder what it says, so such a path stays encoded.
    @Test func aPathThatWouldBreakOrReorderTheLineStaysEncoded() {
        #expect(location("https://github.com/octo/demo/blob/main/a%0Ab.md") == "github.com/octo/demo/blob/main/a%0Ab.md")
        #expect(location("https://github.com/octo/demo/blob/main/%E2%80%AEdm.txt")
            == "github.com/octo/demo/blob/main/%E2%80%AEdm.txt")
    }

    @Test func noPageNamesNothing() {
        #expect(WebLocation.text(nil) == "")
        #expect(location("about:blank") == "")
    }
}

@Suite struct WebViewPolicyTests {
    private let gitHub = WebViewPolicy(site: .gitHub)
    private func url(_ text: String) -> URL { URL(string: text)! }

    /// The policy is the site's: another site's pane keeps its own domains and sends
    /// GitHub's to the default browser, as GitHub's sends every other site's.
    @Test func eachSiteKeepsItsOwnDomains() {
        let example = WebViewPolicy(site: WebSite(name: "Example", domains: ["example.org"], pageHosts: ["example.org"]))
        let page = url("https://docs.example.org/guide"), github = url("https://github.com/octo/demo")
        #expect(example.decide(page, isMainFrame: true, byUser: true) == .allow)
        #expect(example.decide(github, isMainFrame: true, byUser: true) == .openExternally(github))
        #expect(gitHub.decide(page, isMainFrame: true, byUser: true) == .openExternally(page))
        #expect(example.decideNewWindow(github) == .openExternally(github))
    }

    @Test func gitHubsOwnDomainsStayInTheView() {
        for text in [
            "https://github.com/login", "https://github.com/sessions/two-factor", "https://gist.github.com/octo/1",
            "https://raw.githubusercontent.com/octo/demo/main/a.md", "https://avatars.githubusercontent.com/u/1",
            "https://github.githubassets.com/assets/app.js", "https://GITHUB.COM/octo", "https://github.com:443/octo",
        ] {
            #expect(gitHub.staysInView(url(text)), "\(text)")
        }
    }

    @Test func nothingElseDoes() {
        for text in [
            "http://github.com/login", "https://octo.github.io/demo", "https://evilgithub.com/",
            "https://github.com.example.com/", "https://example.com/github.com", "https://github.com:8443/",
            "https://user@github.com/", "https://accounts.google.com/", "mailto:octo@github.com",
        ] {
            #expect(!gitHub.staysInView(url(text)), "\(text)")
        }
    }

    @Test func gitHubPagesLoadInPlace() {
        let page = url("https://github.com/octo/demo/blob/main/a.md")
        #expect(gitHub.decide(page, isMainFrame: true, byUser: true) == .allow)
        // A redirect or a page's own script on github.com, such as signing in.
        #expect(gitHub.decide(url("https://github.com/session"), isMainFrame: true, byUser: false) == .allow)
        #expect(gitHub.decide(url("about:blank"), isMainFrame: true, byUser: false) == .allow)
    }

    @Test func anotherSiteOpensInTheDefaultBrowserOnlyWhenTheUserAsks() {
        let other = url("https://example.com/docs")
        #expect(gitHub.decide(other, isMainFrame: true, byUser: true) == .openExternally(other))
        #expect(gitHub.decide(other, isMainFrame: true, byUser: false) == .cancel)
        let mail = url("mailto:octo@example.com")
        #expect(gitHub.decide(mail, isMainFrame: true, byUser: true) == .openExternally(mail))
        #expect(gitHub.decide(url("file:///etc/hosts"), isMainFrame: true, byUser: true) == .cancel)
        #expect(gitHub.decide(url("javascript:alert(1)"), isMainFrame: true, byUser: true) == .cancel)
        #expect(gitHub.decide(nil, isMainFrame: true, byUser: true) == .cancel)
    }

    @Test func commandClickOpensAGitHubPageInTheDefaultBrowser() {
        let page = url("https://github.com/octo/demo/pulls")
        #expect(gitHub.decide(page, isMainFrame: true, byUser: true, wantsNewWindow: true) == .openExternally(page))
    }

    @Test func subframesAreThePagesOwn() {
        let other = url("https://viewscreen.example.com/render")
        #expect(gitHub.decide(other, isMainFrame: false, byUser: false) == .allow)
    }

    /// A download goes to the default browser, and only when the user asked for it: never
    /// a save panel over the popover.
    @Test func aDownloadOpensInTheDefaultBrowserWhenTheUserAsks() {
        let file = url("https://github.com/octo/demo/raw/main/a.zip")
        #expect(gitHub.decide(file, isMainFrame: true, byUser: true, shouldDownload: true) == .openExternally(file))
        #expect(gitHub.decide(file, isMainFrame: true, byUser: false, shouldDownload: true) == .cancel)
        #expect(gitHub.decide(url("blob:https://github.com/1"), isMainFrame: true, byUser: true, shouldDownload: true)
            == .cancel)
    }

    @Test func aResponseShowsOrItsDownloadFromGitHubOpensInTheBrowser() {
        let zip = url("https://codeload.github.com/octo/demo/zip/refs/heads/main")
        #expect(gitHub.decideResponse(zip, .show) == .allow)
        #expect(gitHub.decideResponse(zip, .download) == .openExternally(zip))
        #expect(gitHub.decideResponse(url("https://example.com/a.zip"), .download) == .cancel)
        #expect(gitHub.decideResponse(nil, .download) == .cancel)
    }

    @Test func aNewWindowForGitHubLoadsHereAndOtherwiseOpensInTheBrowser() {
        let page = url("https://github.com/octo/demo")
        let other = url("https://example.com/")
        #expect(gitHub.decideNewWindow(page) == .allow)
        #expect(gitHub.decideNewWindow(other) == .openExternally(other))
        #expect(gitHub.decideNewWindow(url("file:///etc/hosts")) == .cancel)
        #expect(gitHub.decideNewWindow(nil) == .cancel)
    }

    @Test func anOrdinaryPreviewNeverHandsPageRequestsToAnotherApplication() throws {
        let page = try #require(WebSite.preview("https://example.org/docs"))
        let preview = WebViewPolicy(site: page.site)
        let next = url("https://example.org/next")
        #expect(preview.decide(next, isMainFrame: true, byUser: false) == .allow)
        #expect(preview.decideNewWindow(next) == .allow)
        // A script-submitted form can arrive with byUser=true. Neither classification,
        // popup handling, Command-click, nor a download may dispatch to another app.
        for destination in [next, url("https://elsewhere.example/docs"), url("mailto:help@example.org")] {
            for byUser in [false, true] {
                for isMainFrame in [false, true] {
                    for shouldDownload in [false, true] {
                        for wantsNewWindow in [false, true] {
                            let decision = preview.decide(
                                destination, isMainFrame: isMainFrame, byUser: byUser,
                                shouldDownload: shouldDownload, wantsNewWindow: wantsNewWindow)
                            #expect(decision != .openExternally(destination))
                        }
                    }
                }
            }
            #expect(preview.decideNewWindow(destination) != .openExternally(destination))
            #expect(preview.decideResponse(destination, .download) == .cancel)
        }
        #expect(preview.decide(url("https://elsewhere.example/docs"), isMainFrame: true, byUser: true) == .cancel)
    }

    @Test func anOrdinaryPreviewRequiresAWebOriginForItsMainFrame() throws {
        let page = try #require(WebSite.preview("https://example.org/docs"))
        let preview = WebViewPolicy(site: page.site)
        for address in ["about:blank", "blob:https://example.org/id", "data:text/html,<p>Replacement</p>"] {
            let document = url(address)
            for byUser in [false, true] {
                #expect(preview.decide(document, isMainFrame: true, byUser: byUser) == .cancel)
                #expect(preview.decide(document, isMainFrame: false, byUser: byUser) == .allow)
            }
            #expect(gitHub.decide(document, isMainFrame: true, byUser: false) == .allow)
        }
    }
}

@Suite struct WebPaneStateTests {
    private static let example = WebSite(name: "Example", domains: ["example.org"], pageHosts: ["example.org"])
    private let readme = WebSite.Page(site: .gitHub, url: URL(string: "https://github.com/octo/demo/blob/main/README.md")!)
    private let guide = WebSite.Page(site: .gitHub, url: URL(string: "https://github.com/octo/demo/blob/main/docs/guide.md")!)
    private let elsewhere = WebSite.Page(site: example, url: URL(string: "https://example.org/guide")!)

    private func keeps(_ load: URL?) -> WebPaneState.Opening { .init(replacesWebView: false, load: load) }

    @Test func theFirstOpeningLoadsTheItemsPage() {
        var state = WebPaneState()
        #expect(state.openedFor == nil && state.site == nil)
        #expect(state.open(readme, hasPage: false) == keeps(readme.url))
        #expect(state.openedFor == readme.url)
        #expect(state.site == .gitHub)
    }

    /// Opened again for the same item, it shows as it was left, with no load.
    @Test func theSameItemShowsItAsItWasLeft() {
        var state = WebPaneState()
        _ = state.open(readme, hasPage: false)
        #expect(state.open(readme, hasPage: true) == keeps(nil))
    }

    /// A first load that failed, offline say, left no page: opening it again loads it.
    @Test func aPageThatNeverLoadedLoadsWhenOpenedAgain() {
        var state = WebPaneState()
        _ = state.open(readme, hasPage: false)
        #expect(state.open(readme, hasPage: false) == keeps(readme.url))
    }

    /// Another page on the same site loads in the same web view, keeping its history.
    @Test func anotherItemLoadsItsPage() {
        var state = WebPaneState()
        _ = state.open(readme, hasPage: false)
        #expect(state.open(guide, hasPage: true) == keeps(guide.url))
        #expect(state.open(readme, hasPage: true) == keeps(readme.url))
    }

    /// A page on another site starts a new web view under that site's policy, so Back never
    /// returns to pages the new policy cancels; and back again does the same.
    @Test func anotherSitesPageReplacesTheWebView() {
        var state = WebPaneState()
        _ = state.open(readme, hasPage: false)
        #expect(state.open(elsewhere, hasPage: true) == .init(replacesWebView: true, load: elsewhere.url))
        #expect(state.site == Self.example)
        #expect(state.open(readme, hasPage: true) == .init(replacesWebView: true, load: readme.url))
        #expect(state.site == .gitHub)
    }

    @Test func afterItsWebViewIsLetGoItLoadsAgain() {
        var state = WebPaneState()
        _ = state.open(readme, hasPage: false)
        state.discard()
        #expect(state.openedFor == nil && state.site == nil)
        #expect(state.open(readme, hasPage: false) == keeps(readme.url))
    }

    /// Reload Page reloads a page that loaded, and loads one that never did, since WebKit's
    /// reload does nothing without a committed page.
    @Test func reloadingAPageThatNeverLoadedLoadsIt() {
        var state = WebPaneState()
        #expect(state.pageToLoad(hasPage: false) == nil)
        _ = state.open(readme, hasPage: false)
        #expect(state.pageToLoad(hasPage: false) == readme.url)
        #expect(state.pageToLoad(hasPage: true) == nil)
    }

    /// A failed provisional navigation to page B while page A is still committed makes
    /// Reload retry page B; reopening on page A or committing clears the failed URL.
    @Test func reloadRetriesFailedProvisionalURLAndReopeningClearsIt() {
        var state = WebPaneState()
        _ = state.open(readme, hasPage: false)
        state.noteFailure(guide.url)
        #expect(state.failedURL == guide.url)
        #expect(state.pageToLoad(hasPage: true) == guide.url)

        // Reopening the pane on the already-committed page keeps it (load == nil) and
        // clears the stale failed URL so a later Reload reloads the committed page.
        #expect(state.open(readme, hasPage: true) == keeps(nil))
        #expect(state.failedURL == nil)
        #expect(state.pageToLoad(hasPage: true) == nil)

        state.noteFailure(guide.url)
        state.clearFailure()
        #expect(state.failedURL == nil)

        state.noteFailure(guide.url)
        state.discard()
        #expect(state.failedURL == nil)
    }

    /// Clearing another site's data leaves the pane alone, so text the user has not sent
    /// stays; clearing any of its own domains, or all, reloads it.
    @Test func clearingReloadsOnlyAPaneOfAClearedSite() {
        var state = WebPaneState()
        #expect(!state.reloads(after: .all))
        _ = state.open(readme, hasPage: true)
        #expect(state.reloads(after: .all))
        #expect(state.reloads(after: .sites(["githubassets.com"])))
        #expect(state.reloads(after: .sites(["github.com", "example.org"])))
        #expect(!state.reloads(after: .sites(["example.org"])))
        #expect(!state.reloads(after: .cancelled))
    }
}

@Suite struct WebSiteKnownTests {
    /// A known site's page hosts are its own: a marked link the page sends to a pane must
    /// load under that pane's policy, or the pane would open blank.
    @Test func everyPageHostStaysInItsSitesView() throws {
        for site in WebSite.known {
            for host in site.pageHosts {
                let page = try #require(URL(string: "https://\(host)/"))
                #expect(WebViewPolicy(site: site).staysInView(page), "\(site.name): \(host)")
                #expect(WebSite.page(page.absoluteString)?.site == site, "\(site.name): \(host)")
            }
        }
    }

    /// No two known sites share a domain, or one's lies under another's: `WebSite.page`
    /// takes the first site that matches, and each site's sign-in is its own to clear.
    @Test func noTwoSitesShareADomain() {
        let sites = WebSite.known
        for (i, first) in sites.enumerated() {
            for second in sites[(i + 1)...] {
                for a in first.domains {
                    for b in second.domains {
                        let overlap = a == b || a.hasSuffix("." + b) || b.hasSuffix("." + a)
                        #expect(!overlap, "\(first.name) \(a), \(second.name) \(b)")
                    }
                }
            }
        }
    }
}

@Suite struct WebDataClearingTests {
    @Test func thePopUpListsAllWebsitesThenTheSites() {
        #expect(WebDataClearing.menu([]) == ["All Websites"])
        #expect(WebDataClearing.menu(["example.org", "github.com"]) == ["All Websites", nil, "example.org", "github.com"])
    }

    /// The pop-up's index maps to what is cleared; the separator, an index past the end,
    /// no selection, and Cancel all clear nothing.
    @Test func theChosenItemIsWhatIsCleared() {
        let sites = ["example.org", "github.com"]
        #expect(WebDataClearing(confirmed: true, selected: 0, sites: sites) == .all)
        #expect(WebDataClearing(confirmed: true, selected: 0, sites: []) == .all)
        #expect(WebDataClearing(confirmed: true, selected: 2, sites: sites) == .sites(["example.org"]))
        #expect(WebDataClearing(confirmed: true, selected: 3, sites: sites) == .sites(["github.com"]))
        for selected in [-1, 1, 4] {
            #expect(WebDataClearing(confirmed: true, selected: selected, sites: sites) == .cancelled, "\(selected)")
        }
        for selected in 0..<4 {
            #expect(WebDataClearing(confirmed: false, selected: selected, sites: sites) == .cancelled, "\(selected)")
        }
    }
}

@Suite struct WebPopoverLayoutTests {
    private let screen = CGSize(width: 1728, height: 1079)

    @Test func itTakesMostOfALargeWindow() {
        let size = WebPopoverLayout.contentSize(window: CGSize(width: 1400, height: 900), screen: screen)
        #expect(size == CGSize(width: 1260, height: 765))
    }

    @Test func itIsNeverSmallerThanTheMinimum() {
        let size = WebPopoverLayout.contentSize(window: CGSize(width: 600, height: 400), screen: screen)
        #expect(size == WebPopoverLayout.minimumSize)
    }

    /// The screen wins over the minimum, less a margin for the popover's border and arrow.
    @Test func itStaysOnASmallScreen() {
        let size = WebPopoverLayout.contentSize(
            window: CGSize(width: 700, height: 500), screen: CGSize(width: 760, height: 540))
        #expect(size == CGSize(width: 760 - WebPopoverLayout.screenMargin, height: 540 - WebPopoverLayout.screenMargin))
        #expect(WebPopoverLayout.contentSize(window: CGSize(width: 1400, height: 900), screen: nil)
            == CGSize(width: 1260, height: 765))
    }

    private let bounds = CGRect(x: 0, y: 0, width: 1000, height: 600)
    private let button = CGRect(x: 880, y: 12, width: 100, height: 24)

    /// In a flipped web view the button's CSS rectangle is its rectangle in points at
    /// 100%; unflipped, it is measured up from the bottom.
    @Test func theAnchorIsTheButtonInTheWebView() {
        let flipped = WebPopoverLayout.anchor(button, viewportWidth: 1000, in: bounds, flipped: true)
        #expect(flipped == button)
        let unflipped = WebPopoverLayout.anchor(button, viewportWidth: 1000, in: bounds, flipped: false)
        #expect(unflipped == CGRect(x: 880, y: 600 - 12 - 24, width: 100, height: 24))
    }

    /// At 200% page zoom the viewport is half the web view's width in CSS pixels.
    @Test func itFollowsThePagesZoom() {
        let zoomed = WebPopoverLayout.anchor(
            CGRect(x: 440, y: 6, width: 50, height: 12), viewportWidth: 500, in: bounds, flipped: true)
        #expect(zoomed == CGRect(x: 880, y: 12, width: 100, height: 24))
    }

    @Test func itIsClippedToTheWebView() {
        let partly = WebPopoverLayout.anchor(
            CGRect(x: 950, y: -10, width: 100, height: 24), viewportWidth: 1000, in: bounds, flipped: true)
        #expect(partly == CGRect(x: 950, y: 0, width: 50, height: 14))
    }

    /// A button scrolled out of sight, or of no size, leaves the popover pointing at the web
    /// view's top right corner.
    @Test func aButtonOutOfSightPointsAtTheTopRightCorner() {
        let gone = CGRect(x: 880, y: -100, width: 100, height: 24)
        #expect(WebPopoverLayout.anchor(gone, viewportWidth: 1000, in: bounds, flipped: true)
            == CGRect(x: 999, y: 0, width: 1, height: 1))
        #expect(WebPopoverLayout.anchor(gone, viewportWidth: 1000, in: bounds, flipped: false)
            == CGRect(x: 999, y: 599, width: 1, height: 1))
        #expect(WebPopoverLayout.anchor(.zero, viewportWidth: 0, in: bounds, flipped: true)
            == CGRect(x: 999, y: 0, width: 1, height: 1))
    }
}

@Suite struct WebViewRequestTests {
    private let href = "https://github.com/octo/demo/blob/main/README.md"

    @Test func aClickCarriesThePageAndWhereTheButtonIs() throws {
        let request = try #require(WebViewRequests.Request([
            "href": href, "rect": [880.5, 12, 100, 24] as [Any], "viewportWidth": 1000,
        ] as [String: Any]))
        #expect(request.page.url.absoluteString == href)
        #expect(request.link == CGRect(x: 880.5, y: 12, width: 100, height: 24))
        #expect(request.viewportWidth == 1000)
    }

    @Test func anExternalPreviewKeepsTheOriginalURLAndStaysOnItsOrigin() throws {
        let href = "https://example.org:8443/docs?q=1#anchor"
        let request = try #require(WebViewRequests.Request([
            "href": href, "external": true, "rect": [10, 20, 30, 40], "viewportWidth": 600,
        ] as [String: Any]))
        let original = try #require(URL(string: href))
        let policy = WebViewPolicy(site: request.page.site)
        #expect(request.page.url == original)
        #expect(policy.staysInView(original))
        #expect(policy.staysInView(try #require(URL(string: "https://example.org:8443/another-page"))))
        for address in [
            "https://example.org/guide", "http://example.org:8443/guide", "https://docs.example.org:8443/guide",
        ] {
            #expect(!policy.staysInView(try #require(URL(string: address))))
        }
        #expect(policy.decideResponse(original, .download) == .cancel)
        #expect(WebSite.preview("mailto:someone@example.org") == nil)
        #expect(WebSite.preview("https://user@example.org") == nil)
    }

    @Test func aMessageOfAnotherShapeIsDropped() {
        let rect: [Any] = [880, 12, 100, 24]
        for body: Any in [
            href, [href], ["href": href] as [String: Any],
            ["href": href, "rect": rect] as [String: Any],
            ["href": href, "rect": [880, 12, 100] as [Any], "viewportWidth": 1000] as [String: Any],
            ["href": href, "rect": [880, 12, -1, 24] as [Any], "viewportWidth": 1000] as [String: Any],
            ["href": href, "rect": [Double.nan, 12, 100, 24] as [Any], "viewportWidth": 1000] as [String: Any],
            ["href": href, "rect": ["880", 12, 100, 24] as [Any], "viewportWidth": 1000] as [String: Any],
            ["href": href, "rect": rect, "viewportWidth": 0] as [String: Any],
            ["href": href, "rect": rect, "viewportWidth": Double.infinity] as [String: Any],
            ["href": "https://example.com/", "rect": rect, "viewportWidth": 1000] as [String: Any],
            ["href": 1, "rect": rect, "viewportWidth": 1000] as [String: Any],
        ] {
            #expect(WebViewRequests.Request(body) == nil, "\(body)")
        }
    }
}

@Suite struct AppDocumentTests {
    private let policy = NavigationPolicy(origin: URL(string: "http://127.0.0.1:8411")!)

    @Test func onlyTheServersOwnMainFrame() {
        #expect(policy.isAppDocument(scheme: "http", host: "127.0.0.1", port: 8411, isMainFrame: true))
        #expect(!policy.isAppDocument(scheme: "http", host: "127.0.0.1", port: 8411, isMainFrame: false))
        #expect(!policy.isAppDocument(scheme: "http", host: "127.0.0.1", port: 8412, isMainFrame: true))
        #expect(!policy.isAppDocument(scheme: "http", host: "localhost", port: 8411, isMainFrame: true))
        // An opaque origin, such as a `/raw` file's under its CSP sandbox.
        #expect(!policy.isAppDocument(scheme: "", host: "", port: 0, isMainFrame: true))
        #expect(!NavigationPolicy().isAppDocument(scheme: "http", host: "127.0.0.1", port: 8411, isMainFrame: true))
    }
}
