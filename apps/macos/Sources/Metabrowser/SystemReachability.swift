import AppKit
import Network
import ShellCore

/// Observes macOS network path changes (`NWPathMonitor`, including Low Data Mode
/// `isConstrained`, `isExpensive`, and interface switches) and sleep/wake notifications
/// (`NSWorkspace.didWakeNotification`), feeding them through `ConnectivityStateMachine`
/// so running `metab` servers receive `POST /api/source/connectivity` hints and failed
/// reconnectable sessions retry automatically.
final class SystemReachability {
    /// Short settle delay before auto-retrying failed repository starts after reconnect or
    /// wake, avoiding immediate re-failures while Wi-Fi/DNS finish coming up.
    static let defaultRecheckDelay = Duration.seconds(2)

    private let monitorQueue = DispatchQueue(
        label: "\(appIdentity.bundleIdentifier).reachability", qos: .utility)
    private let recheckDelay: Duration
    /// An initially usable path needs no server hint but may unblock deferred work.
    var onAvailable: () -> Void = {}
    private let onTransition: (ConnectivityTransition) -> Void
    private let onRecheckFailures: () -> Void
    private var stateMachine: ConnectivityStateMachine
    private var monitor: NWPathMonitor?
    private var wakeObserver: (any NSObjectProtocol)?
    private var recheckTask: Task<Void, Never>?

    init(
        initial: NetworkSnapshot? = nil,
        recheckDelay: Duration = SystemReachability.defaultRecheckDelay,
        onTransition: @escaping (ConnectivityTransition) -> Void,
        onRecheckFailures: @escaping () -> Void
    ) {
        stateMachine = ConnectivityStateMachine(initial: initial)
        self.recheckDelay = recheckDelay
        self.onTransition = onTransition
        self.onRecheckFailures = onRecheckFailures
    }

    var currentSnapshot: NetworkSnapshot? { stateMachine.current }

    /// Hint to push immediately to a newly-ready server when this Mac is already offline
    /// or in Low Data Mode.
    var initialServerPayload: ConnectivityHintPayload? { stateMachine.initialServerPayload }

    func start() {
        guard monitor == nil else { return }
        let pathMonitor = NWPathMonitor()
        pathMonitor.pathUpdateHandler = { @Sendable [weak self] path in
            let snapshot = Self.snapshot(from: path)
            Task { @MainActor [weak self] in
                self?.handlePathUpdate(snapshot)
            }
        }
        pathMonitor.start(queue: monitorQueue)
        monitor = pathMonitor

        wakeObserver = NSWorkspace.shared.notificationCenter.addObserver(
            forName: NSWorkspace.didWakeNotification,
            object: nil,
            queue: .main
        ) { @Sendable [weak self] _ in
            Task { @MainActor [weak self] in
                self?.handleWake()
            }
        }
    }

    func stop() {
        recheckTask?.cancel()
        recheckTask = nil
        monitor?.pathUpdateHandler = nil
        monitor?.cancel()
        monitor = nil
        if let wakeObserver {
            NSWorkspace.shared.notificationCenter.removeObserver(wakeObserver)
            self.wakeObserver = nil
        }
    }

    func handlePathUpdate(_ snapshot: NetworkSnapshot) {
        let first = stateMachine.current == nil
        if let transition = stateMachine.update(snapshot) {
            apply(transition)
        } else if first {
            onAvailable()
        }
    }

    func handleWake() {
        let snapshot = monitor.map { Self.snapshot(from: $0.currentPath) }
        guard let transition = stateMachine.onWake(snapshot: snapshot) else { return }
        apply(transition)
    }

    private func apply(_ transition: ConnectivityTransition) {
        let payload = transition.payload
        AppLog.app.info(
            "connectivity transition: hint=\(payload.hint.rawValue, privacy: .public) constrained=\(payload.constrained, privacy: .public) reason=\(payload.reason, privacy: .public) recheck=\(transition.shouldRecheckFailures, privacy: .public)")
        if payload.hint == .offline {
            recheckTask?.cancel()
            recheckTask = nil
        }
        onTransition(transition)
        if payload.hint == .online && !payload.constrained { onAvailable() }
        if transition.shouldRecheckFailures {
            scheduleRecheck()
        }
    }

    private func scheduleRecheck() {
        recheckTask?.cancel()
        let delay = recheckDelay
        recheckTask = Task { [weak self] in
            if delay > .zero {
                do {
                    try await Task.sleep(for: delay)
                } catch {
                    return
                }
            }
            guard !Task.isCancelled, let self, self.stateMachine.current?.isSatisfied != false else { return }
            self.recheckTask = nil
            self.onRecheckFailures()
        }
    }

    nonisolated static func snapshot(from path: NWPath) -> NetworkSnapshot {
        let active = path.availableInterfaces.filter { path.usesInterfaceType($0.type) }
        let chosen = active.isEmpty ? path.availableInterfaces : active
        let signature = chosen
            .map { "\(interfaceTypeName($0.type)):\($0.name)" }
            .sorted()
            .joined(separator: ",")
        return NetworkSnapshot(
            isSatisfied: path.status == .satisfied,
            isConstrained: path.isConstrained,
            isExpensive: path.isExpensive,
            interfaceSignature: signature)
    }

    private nonisolated static func interfaceTypeName(_ type: NWInterface.InterfaceType) -> String {
        switch type {
        case .wifi: "wifi"
        case .wiredEthernet: "wired"
        case .cellular: "cellular"
        case .loopback: "loopback"
        case .other: "other"
        @unknown default: "unknown"
        }
    }
}
