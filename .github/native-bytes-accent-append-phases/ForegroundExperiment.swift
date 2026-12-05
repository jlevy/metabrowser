// Hosted-only diagnostic. No product target imports this file.
import AppKit
import Foundation

@MainActor
final class ForegroundExperiment: NSObject {
    static let identifier = "native-bytes-accent-append-phases-001"
    static let settleSeconds = 1.0
    static let maximumEvents = 256
    let condition: String
    let slot: String
    let window: NSWindow
    let started = ProcessInfo.processInfo.systemUptime
    var events: [[String: Any]] = []
    var refused: [String] = []
    var overflow = 0
    var observingMeasurement = false
    var navigationState: [String: Any]?
    var activationRequestedAt = 0.0

    init(window: NSWindow) {
        let env = ProcessInfo.processInfo.environment
        guard env["GITHUB_ACTIONS"] == "true", env["RUNNER_ENVIRONMENT"] == "github-hosted",
              env["RUNNER_OS"] == "macOS", env["CI"] == "true",
              env["MB_NATIVE_FOREGROUND_EXPERIMENT"] == Self.identifier,
              let condition = env["MB_NATIVE_FOREGROUND_CONDITION"],
              ["stock", "confirmed"].contains(condition),
              let slot = env["MB_NATIVE_FOREGROUND_SLOT"], !slot.isEmpty,
              type(of: window) == NSWindow.self else {
            fail("foreground experiment requires an ordinary measurement window on its hosted macOS runner")
        }
        self.condition = condition
        self.slot = slot
        self.window = window
        super.init()
        for name in [NSApplication.didBecomeActiveNotification, NSApplication.didResignActiveNotification] {
            NotificationCenter.default.addObserver(self, selector: #selector(changed(_:)), name: name, object: NSApp)
        }
        for name in [NSWindow.didBecomeKeyNotification, NSWindow.didResignKeyNotification,
                     NSWindow.didChangeOcclusionStateNotification] {
            NotificationCenter.default.addObserver(self, selector: #selector(changed(_:)), name: name, object: window)
        }
        NSWorkspace.shared.notificationCenter.addObserver(
            self, selector: #selector(changed(_:)), name: NSWorkspace.didActivateApplicationNotification, object: nil)
        append("before_activation")
    }

    func now() -> Double { (ProcessInfo.processInfo.systemUptime - started) * 1000 }

    func state(_ event: String) -> [String: Any] {
        let current = NSRunningApplication.current
        let front = NSWorkspace.shared.frontmostApplication
        let owned = front?.processIdentifier == ProcessInfo.processInfo.processIdentifier
        return [
            "event": event, "at_ms": now(), "driver_pid": Int(ProcessInfo.processInfo.processIdentifier),
            "frontmost_pid": front.map { Int($0.processIdentifier) as Any } ?? NSNull(),
            "frontmost_owned": owned, "app_active": NSApp.isActive, "running_app_active": current.isActive,
            "key_window": window.isKeyWindow, "main_window": window.isMainWindow,
            "visible": window.isVisible, "occlusion_visible": window.occlusionState.contains(.visible),
            "regular_activation_policy": NSApp.activationPolicy() == .regular,
            "window_number": window.windowNumber, "window_class": String(describing: type(of: window)),
        ]
    }

    static func hasForeground(_ receipt: [String: Any]) -> Bool {
        ["frontmost_owned", "app_active", "running_app_active", "key_window", "visible",
         "occlusion_visible", "regular_activation_policy"].allSatisfy { receipt[$0] as? Bool == true }
    }

    @discardableResult
    func append(_ event: String, kind: String = "marker", notificationPID: Int? = nil) -> [String: Any] {
        var receipt = state(event)
        receipt["sequence"] = events.count + overflow
        receipt["kind"] = kind
        receipt["notification_pid"] = notificationPID.map { $0 as Any } ?? NSNull()
        if events.count < Self.maximumEvents { events.append(receipt) } else { overflow += 1 }
        let typedLoss = kind == "app_deactivated" || kind == "window_key_lost" ||
            (kind == "workspace_activated" && notificationPID != Int(ProcessInfo.processInfo.processIdentifier))
        if observingMeasurement, condition == "confirmed", (!Self.hasForeground(receipt) || typedLoss),
           !refused.contains("foreground_lost_during_measurement") {
            refused.append("foreground_lost_during_measurement")
        }
        return receipt
    }

    @objc func changed(_ notification: Notification) {
        let kind: String
        switch notification.name {
        case NSApplication.didBecomeActiveNotification: kind = "app_activated"
        case NSApplication.didResignActiveNotification: kind = "app_deactivated"
        case NSWindow.didBecomeKeyNotification: kind = "window_key_gained"
        case NSWindow.didResignKeyNotification: kind = "window_key_lost"
        case NSWindow.didChangeOcclusionStateNotification: kind = "window_occlusion"
        case NSWorkspace.didActivateApplicationNotification: kind = "workspace_activated"
        default: kind = "unknown_notification"
        }
        let application = notification.userInfo?[NSWorkspace.applicationUserInfoKey] as? NSRunningApplication
        append(notification.name.rawValue, kind: kind,
               notificationPID: application.map { Int($0.processIdentifier) })
    }

    func requestActivation() {
        activationRequestedAt = now()
        if condition == "confirmed" {
            // Public but deprecated: intentionally isolated to a disposable hosted experiment.
            // The request is not proof. Actual AppKit/window/workspace state is checked below.
            NSApp.activate(ignoringOtherApps: true)
        } else {
            NSApp.activate()
        }
        append("activation_requested")
    }

    func afterCommonSettle(_ navigate: @escaping @MainActor () -> Void) {
        DispatchQueue.main.asyncAfter(deadline: .now() + Self.settleSeconds) { [self] in
            let receipt = append("before_navigation")
            navigationState = receipt
            if condition == "confirmed", !Self.hasForeground(receipt) {
                refused.append("foreground_not_confirmed_before_navigation")
                emit(["foreground_experiment": finish(), "foreground_refusal": true])
                _ = FileHandle.standardInput.readDataToEndOfFile()
                exit(0)
            }
            observingMeasurement = true
            navigate()
        }
    }

    func finish() -> [String: Any] {
        let finalState = append("measurement_completed")
        observingMeasurement = false
        if condition == "confirmed", !Self.hasForeground(finalState), !refused.contains("foreground_not_confirmed_at_completion") {
            refused.append("foreground_not_confirmed_at_completion")
        }
        if overflow > 0 { refused.append("native_event_buffer_overflow") }
        NotificationCenter.default.removeObserver(self)
        NSWorkspace.shared.notificationCenter.removeObserver(self)
        return [
            "schema": "native-foreground-receipt/v1", "experiment": Self.identifier,
            "condition": condition, "slot": slot, "settle_seconds": Self.settleSeconds,
            "activation_api": condition == "confirmed" ? "NSApplication.activate(ignoringOtherApps:true)" : "NSApplication.activate()",
            "activation_requested_at_ms": activationRequestedAt,
            "before_navigation": navigationState.map { $0 as Any } ?? NSNull(), "at_completion": finalState,
            "events": events, "event_overflow": overflow, "refusals": refused,
            "clock": "ProcessInfo.systemUptime-relative; not subtracted from page performance.now",
        ]
    }
}
