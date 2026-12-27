import Foundation
import Testing
@testable import ShellCore

@Suite struct WebPaneErrorTests {
    private let remoteURL = URL(string: "https://github.com/octo/demo/pull/42?token=secret#diff-1")!
    private let loopbackIPv4 = URL(string: "http://127.0.0.1:8411/view/README.md")!
    private let loopbackLocalhost = URL(string: "http://localhost:8475/pull/12")!
    private let loopbackIPv6 = URL(string: "http://[::1]:8475/view/")!

    @Test func ignoresCancelledNavigationsAndWebKitPolicyInterruptions() {
        let cancelled = NSError(domain: NSURLErrorDomain, code: NSURLErrorCancelled)
        #expect(WebPaneError.classify(cancelled, url: remoteURL) == nil)
        #expect(WebPaneError.classify(cancelled, url: loopbackIPv4) == nil)

        let policyInterrupted = NSError(
            domain: WebPaneError.webKitErrorDomain, code: WebPaneError.frameLoadInterruptedByPolicyChange)
        #expect(WebPaneError.classify(policyInterrupted, url: remoteURL) == nil)

        let pluginHandled = NSError(
            domain: WebPaneError.webKitErrorDomain, code: WebPaneError.plugInWillHandleLoad)
        #expect(WebPaneError.classify(pluginHandled, url: remoteURL) == nil)
    }

    @Test func classifiesOfflineAndUnreachableRemoteSitesWithReaderSafeLocation() throws {
        for code in [
            NSURLErrorNotConnectedToInternet,
            NSURLErrorNetworkConnectionLost,
            NSURLErrorDataNotAllowed,
            NSURLErrorCannotLoadFromNetwork,
            NSURLErrorCannotFindHost,
            NSURLErrorCannotConnectToHost,
            NSURLErrorDNSLookupFailed,
        ] {
            let error = NSError(domain: NSURLErrorDomain, code: code)
            let classified = try #require(WebPaneError.classify(error, url: remoteURL), "code \(code)")
            #expect(classified.kind == .offline)
            #expect(!classified.title.isEmpty)
            #expect(!classified.summary.isEmpty)
            #expect(classified.reloadLabel == "Reload")
            // Query tokens and fragments must never leak into the error overlay.
            #expect(classified.location == "github.com/octo/demo/pull/42")
            #expect(!classified.title.contains("NSURLError"))
            #expect(!classified.summary.contains("NSURLError"))
        }
    }

    @Test func distinguishesLocalLoopbackServerUnreachableFromRemoteOffline() throws {
        for url in [loopbackIPv4, loopbackLocalhost, loopbackIPv6] {
            for code in [NSURLErrorCannotConnectToHost, NSURLErrorNotConnectedToInternet, NSURLErrorTimedOut] {
                let error = NSError(domain: NSURLErrorDomain, code: code)
                let classified = try #require(WebPaneError.classify(error, url: url), "\(url) code \(code)")
                #expect(classified.kind == .localServerUnreachable)
                #expect(classified.reloadLabel == "Reload")
                #expect(classified.title.localizedCaseInsensitiveContains("server"))
            }
        }
    }

    @Test func classifiesTimeoutsCertificateFailuresAndFallbackErrors() throws {
        let timeout = try #require(
            WebPaneError.classify(NSError(domain: NSURLErrorDomain, code: NSURLErrorTimedOut), url: remoteURL))
        #expect(timeout.kind == .timedOut)

        let tls = try #require(
            WebPaneError.classify(
                NSError(domain: NSURLErrorDomain, code: NSURLErrorServerCertificateUntrusted), url: remoteURL))
        #expect(tls.kind == .secureConnectionFailed)

        let failingInUserInfo = NSError(
            domain: "CustomDomain", code: 77, userInfo: [NSURLErrorFailingURLErrorKey: remoteURL])
        let generic = try #require(WebPaneError.classify(failingInUserInfo))
        #expect(generic.kind == .loadFailed)
        #expect(generic.location == "github.com/octo/demo/pull/42")
        #expect(generic.reloadLabel == "Reload")
    }

    /// When a pane already has a committed page A and a provisional navigation to page B
    /// fails, `NSURLErrorFailingURLErrorKey` (page B) must win over stale `webView.url`
    /// (page A) for both location display and remote-vs-loopback classification.
    @Test func prefersFailingURLUserInfoOverStaleFallbackURL() throws {
        let committedA = URL(string: "https://github.com/octo/demo/pull/42")!
        let failingB = URL(string: "https://github.com/octo/demo/issues/99?token=secret#section")!
        let remoteError = NSError(
            domain: NSURLErrorDomain,
            code: NSURLErrorNotConnectedToInternet,
            userInfo: [NSURLErrorFailingURLErrorKey: failingB])

        #expect(WebPaneError.failingURL(for: remoteError, fallback: committedA) == failingB)
        let classified = try #require(WebPaneError.classify(remoteError, url: committedA))
        #expect(classified.kind == .offline)
        #expect(classified.location == "github.com/octo/demo/issues/99")

        // Loopback fallback must not mask a remote failing URL, and vice versa.
        let remoteOverLocal = try #require(WebPaneError.classify(remoteError, url: loopbackIPv4))
        #expect(remoteOverLocal.kind == .offline)
        #expect(remoteOverLocal.location == "github.com/octo/demo/issues/99")

        let localError = NSError(
            domain: NSURLErrorDomain,
            code: NSURLErrorCannotConnectToHost,
            userInfo: [NSURLErrorFailingURLErrorKey: loopbackIPv4])
        #expect(WebPaneError.failingURL(for: localError, fallback: committedA) == loopbackIPv4)
        let localOverRemote = try #require(WebPaneError.classify(localError, url: committedA))
        #expect(localOverRemote.kind == .localServerUnreachable)
        #expect(localOverRemote.location == "127.0.0.1/view/README.md")
    }
}
