/// Which of a window's WebKit navigations may still change what the window shows.
///
/// A window covers its page with the status view until the navigation its `load`
/// submitted commits AND either the SPA signals `metabrowser:first-view-settled`
/// (`PageReadyRequests`), a non-SPA page finishes loading, or the safety ceiling elapses.
/// Between `didCommit` and ready, the web view is unhidden behind the opaque status view
/// so WebKit keeps `document.visibilityState === "visible"` and runs `requestAnimationFrame`,
/// layout, and paint before the status view lifts.
///
/// Server state that replaces the page (the server starting, failing, or waiting,
/// a discarded page, a window that gave up after its content process kept dying)
/// supersedes any in-flight load or pending ready-reveal, and so does a newer load. WebKit
/// still delivers a superseded navigation's commit, ready signal, or failure if it was
/// already on its way, and the window must not let it hide the server's failure and Retry,
/// or replace the server's diagnostic with a page error. So each callback is matched, by
/// identity, against the one navigation that may reveal the page, and a supersede leaves none.
///
/// `PageLoads` covers the loads still waiting to submit; this covers the one submitted.
/// `Navigation` is `WKNavigation` in the app, which hands WebKit's callbacks the object
/// `load` returned. Holding it keeps its address from naming a later navigation.
public struct PageReveal<Navigation: AnyObject> {
    public enum CommitAction: Equatable, Sendable {
        case ignored
        /// The awaited navigation committed: keep the web view visible behind the opaque
        /// status view and wait for `revealsOnReady()` (or fallback timeout) to lift it.
        case awaitReady
    }

    private enum Awaiting {
        case nothing
        /// The window's load: only its commit advances to `.ready`.
        case navigation(Navigation)
        /// The next commit advances to `.ready`: the window's load was cancelled by a
        /// navigation it did not start, such as the page's own, or WebKit named none.
        case nextCommit
        /// The awaited navigation committed and is rendering behind the opaque status view
        /// until `metabrowser:first-view-settled` (or the safety fallback) lifts the cover.
        case ready(Navigation?)
    }

    private var awaiting = Awaiting.nothing

    public init() {}

    /// Whether a committed navigation is currently rendering behind the status view waiting
    /// for its ready signal or fallback timeout.
    public var isAwaitingReady: Bool {
        if case .ready = awaiting { return true }
        return false
    }

    /// `load` submitted `navigation`: its commit advances to ready-wait, and no earlier
    /// navigation's callback changes the status.
    public mutating func submitted(_ navigation: Navigation?) {
        awaiting = navigation.map(Awaiting.navigation) ?? .nextCommit
    }

    /// Server state replaced the page: no navigation submitted until now may reveal it
    /// or report a failure. True if one was still on its way or awaiting ready-reveal,
    /// which the window then stops.
    @discardableResult
    public mutating func supersede() -> Bool {
        defer { awaiting = .nothing }
        if case .nothing = awaiting { return false }
        return true
    }

    /// The window reloaded after its content process died. The reload reveals the page
    /// in place of a load still on its way (including one awaiting ready); with none, the
    /// page was already shown, and nothing reveals it.
    public mutating func reloaded(_ navigation: Navigation?) {
        if case .nothing = awaiting { return }
        submitted(navigation)
    }

    /// Advances the awaited navigation from commit-wait into ready-wait, returning
    /// `.awaitReady` once so the window can unhide the web view behind the status cover
    /// and arm its fallback ceiling.
    public mutating func commit(_ navigation: Navigation?) -> CommitAction {
        guard isAwaitedCommit(navigation) else { return .ignored }
        awaiting = .ready(navigation)
        return .awaitReady
    }

    /// Whether `metabrowser:first-view-settled` (or a non-SPA `DOMContentLoaded` signal)
    /// lifts the status cover. Returns `true` at most once per committed load.
    public mutating func revealsOnReady() -> Bool {
        guard case .ready = awaiting else { return false }
        awaiting = .nothing
        return true
    }

    /// Whether the safety fallback timeout (or `didFinish` on a sandboxed `/raw` document
    /// that cannot message `PageReadyRequests`) lifts the status cover for `navigation`.
    public mutating func revealsOnFallback(for navigation: Navigation?) -> Bool {
        guard case .ready(let committed) = awaiting else { return false }
        if let committed, let navigation, committed !== navigation { return false }
        awaiting = .nothing
        return true
    }

    /// Whether the window shows `navigation`'s provisional failure in place of the page.
    /// A `cancelled` one shows nothing: a cancel of the window's load by another
    /// navigation passes the reveal to the next commit.
    public mutating func reports(failureOf navigation: Navigation?, cancelled: Bool) -> Bool {
        guard isAwaitedCommit(navigation) else { return false }
        awaiting = cancelled ? .nextCommit : .nothing
        return !cancelled
    }

    private func isAwaitedCommit(_ navigation: Navigation?) -> Bool {
        switch awaiting {
        case .nothing, .ready: false
        case .navigation(let awaited): navigation === awaited
        case .nextCommit: true
        }
    }
}
