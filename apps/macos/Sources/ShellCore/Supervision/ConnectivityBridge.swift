import Foundation

/// A point-in-time snapshot of the Mac's network path, suitable for pure state-machine
/// transitions without importing `Network` in `ShellCore`.
public nonisolated struct NetworkSnapshot: Sendable, Equatable {
    /// Whether the system currently reports a usable network route (`NWPath.Status.satisfied`).
    public var isSatisfied: Bool
    /// Whether macOS Low Data Mode is active on the current path (`NWPath.isConstrained`).
    public var isConstrained: Bool
    /// Whether the current path is cellular or a personal hotspot (`NWPath.isExpensive`).
    public var isExpensive: Bool
    /// Stable identifier of the active interface(s) (e.g. `"wifi:en0"` or `"wired:en5"`),
    /// used to detect network switches while remaining satisfied.
    public var interfaceSignature: String

    public init(
        isSatisfied: Bool,
        isConstrained: Bool = false,
        isExpensive: Bool = false,
        interfaceSignature: String = ""
    ) {
        self.isSatisfied = isSatisfied
        self.isConstrained = isConstrained
        self.isExpensive = isExpensive
        self.interfaceSignature = interfaceSignature
    }
}

/// JSON payload sent to `POST /api/source/connectivity` on each running `metab` server.
public nonisolated struct ConnectivityHintPayload: Sendable, Equatable, Encodable {
    public enum Hint: String, Sendable, Equatable, Encodable {
        case online
        case offline
    }

    public var hint: Hint
    public var constrained: Bool
    public var reason: String

    public init(hint: Hint, constrained: Bool, reason: String) {
        self.hint = hint
        self.constrained = constrained
        self.reason = reason
    }
}

/// One actionable connectivity transition emitted by `ConnectivityStateMachine`.
public nonisolated struct ConnectivityTransition: Sendable, Equatable {
    /// The hint to broadcast to running servers via `POST /api/source/connectivity`.
    public var payload: ConnectivityHintPayload
    /// Whether failed repository sessions whose `GitHubFailure.Kind.rechecksOnReconnect`
    /// is true should be retried (e.g., returning online, switching interfaces, or waking online).
    public var shouldRecheckFailures: Bool

    public init(payload: ConnectivityHintPayload, shouldRecheckFailures: Bool) {
        self.payload = payload
        self.shouldRecheckFailures = shouldRecheckFailures
    }
}

/// Pure, deduplicating connectivity transition machine driven by `NWPathMonitor` snapshots
/// and `NSWorkspace.didWakeNotification`.
public nonisolated struct ConnectivityStateMachine: Sendable, Equatable {
    public private(set) var current: NetworkSnapshot?

    public init(initial: NetworkSnapshot? = nil) {
        self.current = initial
    }

    /// Consumes the latest network snapshot and returns a transition only when the
    /// change is meaningful to running servers or retryable failures.
    public mutating func update(_ snapshot: NetworkSnapshot) -> ConnectivityTransition? {
        guard let previous = current else {
            current = snapshot
            if !snapshot.isSatisfied {
                return ConnectivityTransition(
                    payload: ConnectivityHintPayload(
                        hint: .offline, constrained: snapshot.isConstrained, reason: "path_offline"),
                    shouldRecheckFailures: false)
            }
            if snapshot.isConstrained {
                return ConnectivityTransition(
                    payload: ConnectivityHintPayload(
                        hint: .online, constrained: true, reason: "path_constrained"),
                    shouldRecheckFailures: false)
            }
            return nil
        }

        current = snapshot
        if previous == snapshot {
            return nil
        }

        // Offline -> Online
        if !previous.isSatisfied && snapshot.isSatisfied {
            return ConnectivityTransition(
                payload: ConnectivityHintPayload(
                    hint: .online, constrained: snapshot.isConstrained, reason: "path_online"),
                shouldRecheckFailures: true)
        }

        // Online -> Offline
        if previous.isSatisfied && !snapshot.isSatisfied {
            return ConnectivityTransition(
                payload: ConnectivityHintPayload(
                    hint: .offline, constrained: snapshot.isConstrained, reason: "path_offline"),
                shouldRecheckFailures: false)
        }

        // Still Offline: only report Low Data Mode changes; ignore interface churn while unsatisfied.
        if !snapshot.isSatisfied {
            guard previous.isConstrained != snapshot.isConstrained else { return nil }
            return ConnectivityTransition(
                payload: ConnectivityHintPayload(
                    hint: .offline,
                    constrained: snapshot.isConstrained,
                    reason: snapshot.isConstrained ? "path_constrained" : "path_unconstrained"),
                shouldRecheckFailures: false)
        }

        // Still Online: interface switch (e.g. Wi-Fi <-> Ethernet / VPN) warrants rechecking.
        if previous.interfaceSignature != snapshot.interfaceSignature {
            return ConnectivityTransition(
                payload: ConnectivityHintPayload(
                    hint: .online, constrained: snapshot.isConstrained, reason: "interface_changed"),
                shouldRecheckFailures: true)
        }

        // Still Online on same interface: report Low Data Mode toggles without forcing failure rechecks.
        if previous.isConstrained != snapshot.isConstrained {
            return ConnectivityTransition(
                payload: ConnectivityHintPayload(
                    hint: .online,
                    constrained: snapshot.isConstrained,
                    reason: snapshot.isConstrained ? "path_constrained" : "path_unconstrained"),
                shouldRecheckFailures: false)
        }

        // Only `isExpensive` changed without affecting reachability, interface, or Low Data Mode.
        return nil
    }

    /// Emits a system-wake transition (`reason: "wake"`) so servers clear monotonic sleep
    /// holds immediately and retryable failures recheck when waking online.
    public mutating func onWake(snapshot: NetworkSnapshot? = nil) -> ConnectivityTransition? {
        if let snapshot {
            current = snapshot
        }
        guard let effective = current else {
            return ConnectivityTransition(
                payload: ConnectivityHintPayload(hint: .online, constrained: false, reason: "wake"),
                shouldRecheckFailures: true)
        }
        return ConnectivityTransition(
            payload: ConnectivityHintPayload(
                hint: effective.isSatisfied ? .online : .offline,
                constrained: effective.isConstrained,
                reason: "wake"),
            shouldRecheckFailures: effective.isSatisfied)
    }

    /// Hint to push immediately to a newly-ready server when this Mac is already offline
    /// or in Low Data Mode, or nil when online and unconstrained.
    public var initialServerPayload: ConnectivityHintPayload? {
        guard let current else { return nil }
        if !current.isSatisfied {
            return ConnectivityHintPayload(
                hint: .offline, constrained: current.isConstrained, reason: "path_offline")
        }
        if current.isConstrained {
            return ConnectivityHintPayload(
                hint: .online, constrained: true, reason: "path_constrained")
        }
        return nil
    }
}

/// Fire-and-forget HTTP client pushing connectivity hints to running `metab` servers via
/// `POST /api/source/connectivity`.
public nonisolated struct ConnectivityClient: Sendable {
    public static let route = "api/source/connectivity"
    /// Short loopback timeout: a healthy local server answers in milliseconds, and a hint
    /// must never stall wake or path observers.
    public static let defaultTimeout: TimeInterval = 2

    private let transport: IdentityClient.Transport

    public init(transport: @escaping IdentityClient.Transport = ConnectivityClient.live) {
        self.transport = transport
    }

    public static func request(
        baseURL: URL,
        payload: ConnectivityHintPayload,
        authorization: WebAuthorization = .none
    ) -> URLRequest {
        var request = IdentityClient.request(origin: baseURL, authorization: authorization, route: route)
        request.httpMethod = "POST"
        request.setValue("application/json", forHTTPHeaderField: "Content-Type")
        let encoder = JSONEncoder()
        encoder.outputFormatting = [.sortedKeys]
        request.httpBody = try? encoder.encode(payload)
        return request
    }

    /// Posts *payload* to `<baseURL>/api/source/connectivity`. Swallows transport errors
    /// and returns whether the server answered 2xx.
    @discardableResult
    public func notify(
        baseURL: URL,
        payload: ConnectivityHintPayload,
        authorization: WebAuthorization = .none
    ) async -> Bool {
        let request = Self.request(baseURL: baseURL, payload: payload, authorization: authorization)
        guard let answer = try? await transport(request) else { return false }
        return (200..<300).contains(answer.status)
    }

    /// Ephemeral, uncached, proxy-free loopback session with a short timeout.
    public static let live: IdentityClient.Transport = { request in
        let (body, response) = try await session.data(for: request)
        return ((response as? HTTPURLResponse)?.statusCode ?? 0, body)
    }

    private static let session: URLSession = {
        let configuration = URLSessionConfiguration.ephemeral
        configuration.connectionProxyDictionary = [:]
        configuration.timeoutIntervalForRequest = defaultTimeout
        configuration.timeoutIntervalForResource = defaultTimeout * 2
        configuration.requestCachePolicy = .reloadIgnoringLocalCacheData
        configuration.httpShouldSetCookies = false
        return URLSession(configuration: configuration)
    }()
}
