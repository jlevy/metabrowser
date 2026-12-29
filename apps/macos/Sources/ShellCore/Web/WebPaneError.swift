import Foundation

/// Classifies a `WKNavigation` load failure for native web panes (`WebPane`) into calm,
/// reader-safe copy while ignoring cancelled navigations and normal WebKit policy
/// interruptions.
public nonisolated struct WebPaneError: Equatable, Sendable {
    public enum Kind: Equatable, Sendable {
        /// This Mac is offline or could not reach the remote host.
        case offline
        /// A local Metabrowser server (`127.0.0.1`, `localhost`, or `::1`) did not answer.
        case localServerUnreachable
        /// The request timed out before finishing.
        case timedOut
        /// A TLS or certificate problem prevented a trusted connection.
        case secureConnectionFailed
        /// Any other navigation or transport load failure.
        case loadFailed
    }

    /// WebKit's error domain string, matched without importing WebKit in pure classification.
    public static let webKitErrorDomain = "WebKitErrorDomain"
    /// `WebKitErrorFrameLoadInterruptedByPolicyChange` (102): normal when navigation policy
    /// hands a link off to the default browser or cancels a load.
    public static let frameLoadInterruptedByPolicyChange = 102
    /// `WebKitErrorPlugInWillHandleLoad` (204): normal when another handler takes the load.
    public static let plugInWillHandleLoad = 204

    public var kind: Kind
    public var title: String
    public var summary: String
    public var reloadLabel: String
    /// Optional reader-safe host and path (stripped of queries, fragments, and credentials).
    public var location: String?

    public init(
        kind: Kind,
        title: String,
        summary: String,
        reloadLabel: String = "Reload",
        location: String? = nil
    ) {
        self.kind = kind
        self.title = title
        self.summary = summary
        self.reloadLabel = reloadLabel
        self.location = location
    }

    /// Resolves the URL that actually failed to load, preferring Foundation's failing-URL
    /// metadata over a caller-supplied fallback (such as a previously committed `webView.url`).
    public static func failingURL(for error: any Error, fallback: URL? = nil) -> URL? {
        let nsError = error as NSError
        if let failing = nsError.userInfo[NSURLErrorFailingURLErrorKey] as? URL {
            return failing
        }
        return fallback
    }

    /// Classifies an error delivered to `didFailProvisionalNavigation` or `didFail`.
    /// Returns `nil` for cancelled loads (`NSURLErrorCancelled`, `-999`) and WebKit
    /// policy/plugin load interruptions.
    public static func classify(_ error: any Error, url: URL? = nil) -> WebPaneError? {
        let nsError = error as NSError
        let failingURL = Self.failingURL(for: nsError, fallback: url)
        return classify(domain: nsError.domain, code: nsError.code, url: failingURL)
    }

    /// Pure domain/code classifier for unit testing and `WKNavigationDelegate` callbacks.
    public static func classify(domain: String, code: Int, url: URL? = nil) -> WebPaneError? {
        if domain == NSURLErrorDomain, code == NSURLErrorCancelled {
            return nil
        }
        if domain == webKitErrorDomain,
           code == frameLoadInterruptedByPolicyChange || code == plugInWillHandleLoad
        {
            return nil
        }

        let locationText = url.flatMap { candidate -> String? in
            let formatted = WebLocation.text(candidate)
            return formatted.isEmpty ? nil : formatted
        }
        let isLocal = url.map(Self.isLoopback) ?? false

        if domain == NSURLErrorDomain {
            switch code {
            case NSURLErrorNotConnectedToInternet,
                 NSURLErrorNetworkConnectionLost,
                 NSURLErrorDataNotAllowed,
                 NSURLErrorInternationalRoamingOff,
                 NSURLErrorCannotLoadFromNetwork:
                if isLocal {
                    return localServerError(location: locationText)
                }
                return WebPaneError(
                    kind: .offline,
                    title: "You appear to be offline",
                    summary: "This page could not be loaded because this Mac is offline. Check your connection and try reloading.",
                    reloadLabel: "Reload",
                    location: locationText)
            case NSURLErrorCannotFindHost,
                 NSURLErrorCannotConnectToHost,
                 NSURLErrorDNSLookupFailed:
                if isLocal {
                    return localServerError(location: locationText)
                }
                return WebPaneError(
                    kind: .offline,
                    title: "Could not reach this site",
                    summary: "Check your internet connection and try reloading in a moment.",
                    reloadLabel: "Reload",
                    location: locationText)
            case NSURLErrorTimedOut:
                if isLocal {
                    return localServerError(location: locationText)
                }
                return WebPaneError(
                    kind: .timedOut,
                    title: "The page took too long to respond",
                    summary: "The connection timed out before the page loaded. Try reloading.",
                    reloadLabel: "Reload",
                    location: locationText)
            case NSURLErrorSecureConnectionFailed,
                 NSURLErrorServerCertificateHasBadDate,
                 NSURLErrorServerCertificateUntrusted,
                 NSURLErrorServerCertificateHasUnknownRoot,
                 NSURLErrorServerCertificateNotYetValid,
                 NSURLErrorClientCertificateRejected,
                 NSURLErrorClientCertificateRequired:
                return WebPaneError(
                    kind: .secureConnectionFailed,
                    title: "Could not establish a secure connection",
                    summary: "The site’s security certificate could not be verified. Try reloading or open it in your browser.",
                    reloadLabel: "Reload",
                    location: locationText)
            default:
                break
            }
        }

        if isLocal {
            return localServerError(location: locationText)
        }
        return WebPaneError(
            kind: .loadFailed,
            title: "Could not load this page",
            summary: "The page did not finish loading. Try reloading, or open it in your browser.",
            reloadLabel: "Reload",
            location: locationText)
    }

    private static func localServerError(location: String?) -> WebPaneError {
        WebPaneError(
            kind: .localServerUnreachable,
            title: "Metabrowser server is not reachable",
            summary: "The local server did not answer. Reload to try again, or restart the folder’s server.",
            reloadLabel: "Reload",
            location: location)
    }

    private static func isLoopback(_ url: URL) -> Bool {
        guard let host = url.host(percentEncoded: false)?.lowercased() else { return false }
        return host == "127.0.0.1" || host == "localhost" || host == "::1"
    }
}
