import AppKit
import ApplicationServices
import Foundation

// Hosted-only native input adapter. Never asks for trust or accesses another PID.
// Every positive result comes from the real browser chrome, excluding AXWebArea.
@main
struct ChromeFind {
    enum Refusal: Error { case unavailable(String) }
    static let start = ProcessInfo.processInfo.systemUptime
    static var receipt: [String: Any] = [
        "schema": "chrome-native-find-ui/v2", "status": "inability",
        "prompt_requested": false, "tcc_changed": false,
        "method": "CGEvent.postToPid native Find sentinel zero-to-one; AX ancestry and toolbar readback",
        "events": [[String: Any]](), "field_values": [[String: Any]](),
    ]
    static func now() -> Double { (ProcessInfo.processInfo.systemUptime - start) * 1000 }
    static func require(_ condition: Bool, _ reason: String) throws {
        if !condition { throw Refusal.unavailable(reason) }
    }
    static func checkpoint(_ stage: String) {
        var partial: [String: Any] = ["stage": stage, "at_ms": now()]
        for key in ["trusted", "pid", "executable", "before_activation", "before_find", "field_before", "events"] {
            if let value = receipt[key] { partial[key] = value }
        }
        if let bytes = try? JSONSerialization.data(withJSONObject: partial, options: [.sortedKeys]) {
            FileHandle.standardError.write(bytes); FileHandle.standardError.write(Data("\n".utf8))
        }
    }
    static func attr(_ element: AXUIElement, _ name: String) -> CFTypeRef? {
        var value: CFTypeRef?
        return AXUIElementCopyAttributeValue(element, name as CFString, &value) == .success ? value : nil
    }
    static func text(_ element: AXUIElement, _ name: String) -> String { attr(element, name) as? String ?? "" }
    static func element(_ value: CFTypeRef?) -> AXUIElement? {
        guard let value, CFGetTypeID(value) == AXUIElementGetTypeID() else { return nil }
        return unsafeBitCast(value, to: AXUIElement.self)
    }
    static func pidOf(_ element: AXUIElement) throws -> pid_t {
        var value: pid_t = 0
        try require(AXUIElementGetPid(element, &value) == .success && value > 1, "AX PID unavailable")
        return value
    }
    static func state(_ pid: pid_t, _ executable: String, _ label: String) throws -> [String: Any] {
        guard let app = NSRunningApplication(processIdentifier: pid) else { throw Refusal.unavailable("owned browser exited") }
        let actual = app.executableURL?.resolvingSymlinksInPath().path ?? ""
        let row: [String: Any] = ["label": label, "at_ms": now(), "pid": Int(pid),
            "executable": actual, "active": app.isActive, "terminated": app.isTerminated,
            "regular": app.activationPolicy == .regular,
            "frontmost_pid": Int(NSWorkspace.shared.frontmostApplication?.processIdentifier ?? 0)]
        try require(actual == executable && !app.isTerminated && app.activationPolicy == .regular, "owned executable/PID changed")
        return row
    }
    static func active(_ row: [String: Any], _ pid: pid_t) -> Bool {
        row["active"] as? Bool == true && row["frontmost_pid"] as? Int == Int(pid)
    }
    static func wait(_ body: () throws -> Bool) throws {
        let until = now() + 5000
        repeat {
            if try body() { return }
            RunLoop.current.run(until: Date(timeIntervalSinceNow: 0.05))
        } while now() < until
        throw Refusal.unavailable("bounded native UI wait expired")
    }
    static func key(_ code: CGKeyCode, flags: CGEventFlags = [], unicode: String? = nil, pid: pid_t) throws {
        guard let source = CGEventSource(stateID: .privateState),
              let down = CGEvent(keyboardEventSource: source, virtualKey: code, keyDown: true),
              let up = CGEvent(keyboardEventSource: source, virtualKey: code, keyDown: false) else {
            throw Refusal.unavailable("native keyboard event unavailable")
        }
        down.flags = flags; up.flags = flags
        if let unicode {
            let units = Array(unicode.utf16)
            units.withUnsafeBufferPointer { bytes in
                down.keyboardSetUnicodeString(stringLength: bytes.count, unicodeString: bytes.baseAddress)
                up.keyboardSetUnicodeString(stringLength: bytes.count, unicodeString: bytes.baseAddress)
            }
        }
        let before = now(); down.postToPid(pid); up.postToPid(pid)
        var events = receipt["events"] as! [[String: Any]]
        events.append(["pid": Int(pid), "before_ms": before, "after_ms": now(),
            "code": Int(code), "command": flags.contains(.maskCommand), "unicode": unicode ?? ""])
        receipt["events"] = events
    }
    static func focusedFind(_ app: AXUIElement, _ pid: pid_t) throws -> AXUIElement? {
        guard let field = element(attr(app, kAXFocusedUIElementAttribute)),
              text(field, kAXRoleAttribute) == kAXTextFieldRole,
              [text(field, kAXTitleAttribute), text(field, kAXDescriptionAttribute)].contains("Find") else { return nil }
        try require(try pidOf(field) == pid, "Find field belongs to another PID")
        return field
    }
    static func ancestry(_ app: AXUIElement, _ field: AXUIElement, _ pid: pid_t) throws -> [(AXUIElement, [String: Any])] {
        guard let window = element(attr(app, kAXFocusedWindowAttribute)) else { throw Refusal.unavailable("focused window absent") }
        try require(try pidOf(window) == pid, "focused window belongs to another PID")
        try require(text(window, kAXRoleAttribute) == kAXWindowRole && attr(window, kAXMinimizedAttribute) as? Bool == false,
                    "focused window hidden or unknown")
        var ancestor: AXUIElement? = field, chain = [(AXUIElement, [String: Any])](), seen = Set<CFHashCode>()
        while let node = ancestor, chain.count < 12 {
            try require(!seen.contains(CFHash(node)), "AX ancestry cycle"); seen.insert(CFHash(node))
            try require(try pidOf(node) == pid, "AX ancestor belongs to another PID")
            let parent = element(attr(node, kAXParentAttribute)), role = text(node, kAXRoleAttribute)
            try require(role != "AXWebArea", "Find field descends from webpage content")
            chain.append((node, ["id": String(CFHash(node)), "parent_id": parent.map { String(CFHash($0)) } ?? "",
                "pid": Int(pid), "role": role]))
            if CFEqual(node, window) { return chain }
            try require(role != "AXWindow", "Find field belongs to another native window")
            ancestor = parent
        }
        throw Refusal.unavailable("Find field does not reach the focused native window")
    }
    static func toolbar(_ app: AXUIElement, _ field: AXUIElement, _ pid: pid_t, _ query: String, _ result: String) throws -> [String: Any]? {
        guard let focused = try focusedFind(app, pid), CFEqual(focused, field) else { throw Refusal.unavailable("native Find lost focus") }
        let chain = try ancestry(app, field, pid), window = chain.last!.0
        // Search only a true native ancestor below the focused window. Never aggregate the window.
        for (node, _) in chain.dropFirst().dropLast() {
            var rows = [[String: Any]](), stack: [(AXUIElement, Int)] = [(node, 0)]
            var seen = Set<CFHashCode>(), hasField = false, containsWeb = false
            while let (item, depth) = stack.popLast() {
                try require(!seen.contains(CFHash(item)), "AX subtree repeated identity"); seen.insert(CFHash(item))
                try require(rows.count < 600 && depth <= 16 && now() < 25000, "bounded AX tree exceeded")
                try require(try pidOf(item) == pid, "AX subtree belongs to another PID")
                let role = text(item, kAXRoleAttribute)
                if role == "AXWebArea" { containsWeb = true; break }
                let parent = element(attr(item, kAXParentAttribute))
                let row: [String: Any] = ["id": String(CFHash(item)), "parent_id": parent.map { String(CFHash($0)) } ?? "",
                    "pid": Int(pid), "role": role, "title": text(item, kAXTitleAttribute),
                    "description": text(item, kAXDescriptionAttribute), "value": text(item, kAXValueAttribute),
                    "focused_field": CFEqual(item, field)]
                rows.append(row); hasField = hasField || CFEqual(item, field)
                if let children = attr(item, kAXChildrenAttribute) as? [AXUIElement] {
                    try require(children.count <= 600, "bounded AX children exceeded")
                    stack.append(contentsOf: children.reversed().map { ($0, depth + 1) })
                }
            }
            receipt["last_toolbar_scan"] = ["at_ms": now(), "ancestor_role": text(node, kAXRoleAttribute), "nodes": rows]
            let closeRows = rows.filter { row in row["role"] as? String == "AXButton" &&
                [row["title"] as? String, row["description"] as? String].contains("Close find bar") }
            let statusRows = rows.filter { row in row["focused_field"] as? Bool == false &&
                [row["title"] as? String, row["description"] as? String].contains(result) }
            if !containsWeb && hasField && closeRows.count == 1 && statusRows.count == 1 && text(field, kAXValueAttribute) == query {
                let ids = [String(CFHash(field)), closeRows[0]["id"] as! String, statusRows[0]["id"] as! String]
                try require(Set(ids).count == 3, "native Find controls are not distinct")
                let byID = Dictionary(uniqueKeysWithValues: rows.map { ($0["id"] as! String, $0) })
                for row in rows {
                    var cursor = row, reached = false, visited = Set<String>()
                    for _ in 0..<18 {
                        let id = cursor["id"] as! String
                        try require(!visited.contains(id), "AX subtree parent cycle"); visited.insert(id)
                        if id == String(CFHash(node)) { reached = true; break }
                        guard let parent = byID[cursor["parent_id"] as! String] else { break }
                        cursor = parent
                    }
                    try require(reached, "AX subtree parent chain escapes native Find scope")
                }
                return ["at_ms": now(), "pid": Int(pid), "window_id": String(CFHash(window)), "scope_id": String(CFHash(node)),
                    "field_id": ids[0], "close_id": ids[1], "result_id": ids[2], "ancestry": chain.map { $0.1 },
                    "window_role": text(window, kAXRoleAttribute), "window_minimized": false,
                    "scope_within_focused_window": true, "excluded_web_areas": true, "query": query, "result_label": result,
                    "field_value": text(field, kAXValueAttribute), "nodes": rows,
                    "close_count": closeRows.count, "result_count": statusRows.count]
            }
        }
        return nil
    }
    static func emit(_ kind: String) {
        let bytes = try! JSONSerialization.data(withJSONObject: ["kind": kind, "receipt": receipt], options: [.sortedKeys])
        FileHandle.standardOutput.write(bytes); FileHandle.standardOutput.write(Data("\n".utf8))
    }
    static func main() {
        do {
            try require(ProcessInfo.processInfo.environment["GITHUB_ACTIONS"] == "true" &&
                        ProcessInfo.processInfo.environment["RUNNER_ENVIRONMENT"] == "github-hosted", "hosted-only helper")
            let args = CommandLine.arguments
            let trusted = AXIsProcessTrusted(); receipt["trusted"] = trusted
            checkpoint("trust_preflight")
            if args.count == 2 && args[1] == "preflight" {
                receipt["status"] = trusted ? "eligible" : "inability"
                receipt["reason"] = trusted ? "native Find remains unverified" : "Accessibility trust unavailable; no prompt requested"
            } else {
                try require(args.count == 4, "expected owned PID, exact executable and query")
                guard let pid = pid_t(args[1]), pid > 1 else { throw Refusal.unavailable("invalid owned PID") }
                let executable = URL(fileURLWithPath: args[2]).resolvingSymlinksInPath().path, query = args[3]
                try require(query == "MB_NATIVE_FIND_auto256_accent_189bd7ac", "unexpected query")
                try require(trusted, "Accessibility trust unavailable; no prompt requested")
                receipt["pid"] = Int(pid); receipt["executable"] = executable; receipt["query"] = query
                receipt["before_activation"] = try state(pid, executable, "before_activation")
                checkpoint("before_activation")
                guard let running = NSRunningApplication(processIdentifier: pid) else { throw Refusal.unavailable("owned browser absent") }
                receipt["activation_returned"] = running.activate(options: [.activateIgnoringOtherApps])
                try wait { active(try state(pid, executable, "wait_active"), pid) }
                receipt["before_find"] = try state(pid, executable, "before_find")
                checkpoint("before_find")
                let app = AXUIElementCreateApplication(pid)
                try require(AXUIElementSetMessagingTimeout(app, 0.25) == .success, "cannot bound AX messaging")
                try key(3, flags: .maskCommand, pid: pid) // macOS virtual key F
                var field: AXUIElement?
                try wait { field = try focusedFind(app, pid); return field != nil }
                guard let field else { throw Refusal.unavailable("native Find field unavailable") }
                receipt["initial_ancestry"] = try ancestry(app, field, pid).map { $0.1 }
                receipt["field_before"] = ["role": text(field, kAXRoleAttribute), "title": text(field, kAXTitleAttribute),
                    "description": text(field, kAXDescriptionAttribute), "value": text(field, kAXValueAttribute), "at_ms": now()]
                try require(text(field, kAXValueAttribute).isEmpty, "unexpected initial native query")
                checkpoint("native_field_observed")
                try key(0, flags: .maskCommand, pid: pid) // native Cmd+A in the verified Find field
                var typed = ""
                for char in "~" + query {
                    try require(active(try state(pid, executable, "typing"), pid), "owned browser lost foreground")
                    guard let current = try focusedFind(app, pid), CFEqual(current, field) else { throw Refusal.unavailable("native Find lost keyboard focus") }
                    try key(0, unicode: String(char), pid: pid)
                    typed += String(char)
                    try wait { text(field, kAXValueAttribute) == typed }
                    var values = receipt["field_values"] as! [[String: Any]]
                    values.append(["at_ms": now(), "value": text(field, kAXValueAttribute)])
                    receipt["field_values"] = values
                }
                var zero: [String: Any]?
                try wait { zero = try toolbar(app, field, pid, "~" + query, "No results"); return zero != nil }
                receipt["zero_toolbar"] = zero!
                receipt["zero_ready_at_ms"] = now(); receipt["status"] = "zero_ready"; emit("zero_ready")
                // Parent observes zero scroll and arms the page without any DOM change.
                // Outer process timeout bounds this one stdin handshake.
                try require(readLine() == "page_armed", "page did not confirm zero scroll and arm")
                receipt["page_arm_ack_at_ms"] = now()
                guard let zeroAgain = try toolbar(app, field, pid, "~" + query, "No results") else { throw Refusal.unavailable("zero state changed before final native edit") }
                receipt["zero_rechecked"] = zeroAgain
                receipt["before_transition"] = try state(pid, executable, "before_transition")
                try require(active(receipt["before_transition"] as! [String: Any], pid), "owned browser lost foreground")
                try key(123, flags: .maskCommand, pid: pid) // kVK_LeftArrow: native Command-Left in field
                try require(text(field, kAXValueAttribute) == "~" + query, "navigation unexpectedly edited field")
                try key(117, pid: pid) // kVK_ForwardDelete: remove only the absent leading sentinel
                var matched: [String: Any]?
                try wait { matched = try toolbar(app, field, pid, query, "Result 1 of 1"); return matched != nil }
                receipt["toolbar"] = matched!
                receipt["after_find"] = try state(pid, executable, "after_find")
                try require(active(receipt["after_find"] as! [String: Any], pid), "owned browser lost foreground")
                receipt["status"] = "native_toolbar_match"
                receipt["reason"] = "native sentinel No results changed to full-query Result 1 of 1; page reveal separately validated"
            }
        } catch { receipt["status"] = "inability"; receipt["reason"] = String(describing: error) }
        receipt["completed_at_ms"] = now()
        if CommandLine.arguments.count == 2 {
            let data = try! JSONSerialization.data(withJSONObject: receipt, options: [.sortedKeys, .prettyPrinted])
            FileHandle.standardOutput.write(data); FileHandle.standardOutput.write(Data("\n".utf8))
        } else { emit("final") }
    }
}
