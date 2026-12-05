import AppKit
import ApplicationServices
import Foundation

@main
struct ChromeAX {
    enum Stop: Error { case refusal(String) }
    static let origin = ProcessInfo.processInfo.systemUptime
    static var output: URL?
    static var references = [AXUIElement]()
    static var pageURL = ""
    static let knownRoles: Set<String> = ["AXApplication", "AXWindow", "AXWebArea", "AXGroup", "AXToolbar", "AXTextField", "AXButton", "AXStaticText", "AXImage", "AXScrollArea", "AXScrollBar", "AXSplitGroup", "AXTabGroup", "AXRadioButton", "AXCheckBox", "AXPopUpButton", "AXMenuButton", "AXComboBox", "AXSlider", "AXLink", "AXHeading", "AXList", "AXRow", "AXCell", "AXTable", "AXOutline", "AXSeparator", "AXSplitter", "AXProgressIndicator", "AXIncrementor", "AXValueIndicator"]
    static let leafRoles: Set<String> = ["AXTextField", "AXButton", "AXStaticText", "AXImage", "AXScrollBar", "AXRadioButton", "AXCheckBox", "AXSlider", "AXLink", "AXSeparator", "AXProgressIndicator", "AXValueIndicator"]
    static var receipt: [String: Any] = ["schema": "chrome-find-ax-discovery/v1", "completed": false,
        "query_typed": false, "prompt_requested": false, "tcc_changed": false,
        "status": "incomplete", "events": [[String: Any]](), "phases": [[String: Any]]()]
    static func now() -> Double { let fixed = origin; return (ProcessInfo.processInfo.systemUptime - fixed) * 1000 }
    static func require(_ ok: Bool, _ message: String) throws { if !ok { throw Stop.refusal(message) } }
    static func flush() {
        receipt["retained_at_ms"] = now()
        guard let output, let bytes = try? JSONSerialization.data(withJSONObject: receipt, options: [.sortedKeys, .prettyPrinted]) else { return }
        do { try bytes.write(to: output, options: .atomic) } catch { fatalError("cannot retain AX discovery receipt") }
    }
    static func id(_ element: AXUIElement) throws -> String {
        if let index = references.firstIndex(where: { CFEqual($0, element) }) { return "ax-\(index)" }
        try require(references.count < 1024, "AX reference bound exceeded")
        references.append(element); return "ax-\(references.count - 1)"
    }
    static func element(_ value: CFTypeRef?) -> AXUIElement? {
        guard let value, CFGetTypeID(value) == AXUIElementGetTypeID() else { return nil }
        return unsafeBitCast(value, to: AXUIElement.self)
    }
    static func read(_ element: AXUIElement, _ name: String) -> (AXError, CFTypeRef?) {
        guard AXUIElementSetMessagingTimeout(element, 0.15) == .success else { return (.cannotComplete, nil) }
        var value: CFTypeRef?
        let status = AXUIElementCopyAttributeValue(element, name as CFString, &value)
        return (status, value)
    }
    static func role(_ element: AXUIElement) -> [String: Any] {
        let (status, value) = read(element, kAXRoleAttribute)
        let raw = value as? String
        return ["error": status.rawValue, "value": raw.flatMap { knownRoles.contains($0) ? $0 : nil } as Any? ?? NSNull()]
    }
    static func matches(_ element: AXUIElement, _ name: String, _ expected: String) -> [String: Any] {
        let (status, value) = read(element, name)
        let text = value as? String ?? (value as? URL)?.absoluteString
        return ["error": status.rawValue, "comparison": status == .success && text != nil ? (text == expected ? "equal" : "different") : "unreadable"]
    }
    static func reference(_ element: AXUIElement, _ name: String) throws -> ([String: Any], AXUIElement?) {
        let (status, value) = read(element, name), target = Self.element(value)
        return (["error": status.rawValue, "id": try target.map { try id($0) } as Any? ?? NSNull(),
                 "type": target == nil ? (value == nil ? "absent" : "other") : "element"], target)
    }
    static func list(_ element: AXUIElement, _ name: String, limit: Int) throws -> ([String: Any], [AXUIElement]) {
        try require(AXUIElementSetMessagingTimeout(element, 0.15) == .success, "cannot bound AX object read")
        var count = 0
        let countStatus = AXUIElementGetAttributeValueCount(element, name as CFString, &count)
        guard countStatus == .success else {
            return (["count_error": countStatus.rawValue, "read_error": NSNull(), "count": NSNull(), "ids": [String](), "truncated": false], [])
        }
        try require(count >= 0, "negative AX child count")
        if count == 0 { return (["count_error": countStatus.rawValue, "read_error": 0, "count": 0, "ids": [String](), "truncated": false], []) }
        var values: CFArray?
        let status = AXUIElementCopyAttributeValues(element, name as CFString, 0, min(count, limit), &values)
        let children = values as? [AXUIElement] ?? []
        return (["count_error": countStatus.rawValue, "read_error": status.rawValue,
                 "count": count, "ids": try children.map { try id($0) }, "truncated": count > limit], children)
    }
    static func boolean(_ element: AXUIElement, _ name: String) -> [String: Any] {
        let (status, value) = read(element, name)
        return ["error": status.rawValue, "value": (value as? Bool) as Any? ?? NSNull()]
    }
    static func state(_ pid: pid_t, _ executable: String) throws -> [String: Any] {
        guard let app = NSRunningApplication(processIdentifier: pid) else { throw Stop.refusal("owned process absent") }
        let path = app.executableURL?.resolvingSymlinksInPath().path ?? ""
        let row: [String: Any] = ["at_ms": now(), "pid": Int(pid), "executable": path == executable ? executable : "unmatched",
            "active": app.isActive, "frontmost_pid": Int(NSWorkspace.shared.frontmostApplication?.processIdentifier ?? 0),
            "terminated": app.isTerminated, "regular": app.activationPolicy == .regular]
        try require(path == executable && !app.isTerminated && app.activationPolicy == .regular, "owned process identity changed")
        return row
    }
    static func active(_ row: [String: Any], _ pid: pid_t) -> Bool {
        row["active"] as? Bool == true && row["frontmost_pid"] as? Int == Int(pid)
    }
    static func phase(_ label: String, _ app: AXUIElement, _ pid: pid_t, _ executable: String) throws -> [String: Any] {
        let before = try state(pid, executable); try require(active(before, pid), "owned Chrome is not foreground")
        var phase: [String: Any] = ["label": label, "started_at_ms": now(), "state_before": before, "nodes": [[String: Any]](), "complete": false]
        var roots = [String: Any](), queue = [(AXUIElement, Int)]()
        for (key, attribute) in [("focused_window", kAXFocusedWindowAttribute), ("main_window", kAXMainWindowAttribute), ("focused_ui", kAXFocusedUIElementAttribute)] {
            let (raw, target) = try reference(app, attribute); roots[key] = raw
            if let target { queue.append((target, 0)) }
        }
        let (windowRaw, windows) = try list(app, kAXWindowsAttribute, limit: 8)
        roots["windows"] = windowRaw; queue.append(contentsOf: windows.map { ($0, 0) }); phase["roots"] = roots
        let phaseIndex = (receipt["phases"] as! [[String: Any]]).count
        var phases = receipt["phases"] as! [[String: Any]]; phases.append(phase); receipt["phases"] = phases; flush()
        var rows = [[String: Any]](), seen = Set<String>()
        while !queue.isEmpty {
            let (item, depth) = queue.removeFirst(), identity = try id(item)
            if seen.contains(identity) { continue }; seen.insert(identity)
            try require(rows.count < 384 && depth <= 20 && now() < 20000, "bounded AX discovery exhausted")
            try require(AXUIElementSetMessagingTimeout(item, 0.15) == .success, "cannot bound AX object read")
            var actual: pid_t = 0; let pidStatus = AXUIElementGetPid(item, &actual)
            var row: [String: Any] = ["id": identity, "pid": Int(actual), "pid_error": pidStatus.rawValue, "at_ms": now()]
            if pidStatus != .success || actual != pid {
                row["foreign_reference_not_read"] = true; rows.append(row)
            } else {
                let observedRole = role(item); row["role"] = observedRole
                let roleName = observedRole["value"] as? String ?? ""
                if observedRole["error"] as? Int32 != 0 || roleName.isEmpty {
                    row["children_not_read"] = "unknown role refused before traversal"; rows.append(row); phase["nodes"] = rows
                    var retained = receipt["phases"] as! [[String: Any]]; retained[phaseIndex] = phase; receipt["phases"] = retained; flush()
                    throw Stop.refusal("AX role unavailable; scope traversal refused")
                }
                for (key, attribute) in [("parent", kAXParentAttribute), ("window", kAXWindowAttribute), ("top_level", kAXTopLevelUIElementAttribute)] {
                    let (raw, target) = try reference(item, attribute); row[key] = raw
                    // Application parents are outside the selected owned UI surface.
                    if roleName != "AXApplication", let target { queue.append((target, depth + 1)) }
                }
                if roleName == "AXWindow" {
                    row["minimized"] = boolean(item, kAXMinimizedAttribute)
                    row["main"] = boolean(item, kAXMainAttribute)
                    row["focused"] = boolean(item, kAXFocusedAttribute)
                }
                if roleName == "AXTextField" {
                    let title = matches(item, kAXTitleAttribute, "Find"), description = matches(item, kAXDescriptionAttribute, "Find")
                    row["find_name"] = title["comparison"] as? String == "equal" || description["comparison"] as? String == "equal"
                    row["name_matches"] = ["title": title, "description": description]
                    if row["find_name"] as? Bool == true {
                        let (status, value) = read(item, kAXValueAttribute), text = value as? String
                        row["field_value"] = ["error": status.rawValue, "empty": text?.isEmpty as Any? ?? NSNull(), "length": text?.utf16.count as Any? ?? NSNull()]
                    }
                }
                if roleName == "AXWebArea" {
                    row["owned_url"] = matches(item, kAXURLAttribute, pageURL)
                    row["children_not_read"] = "web content excluded"
                } else if roleName == "AXApplication" {
                    row["children_not_read"] = "application menus and unrelated UI excluded"
                } else {
                    let (raw, children) = try list(item, kAXChildrenAttribute, limit: 64)
                    if raw["count_error"] as? Int32 == AXError.attributeUnsupported.rawValue && leafRoles.contains(roleName) { row["leaf_children_unsupported"] = true }
                    row["children"] = raw; queue.append(contentsOf: children.map { ($0, depth + 1) })
                }
                rows.append(row)
            }
            phase["nodes"] = rows
            var retained = receipt["phases"] as! [[String: Any]]; retained[phaseIndex] = phase; receipt["phases"] = retained
            // Retain the actual chain before any later unsupported relationship can fail.
            flush()
        }
        phase["state_after"] = try state(pid, executable)
        try require(active(phase["state_after"] as! [String: Any], pid), "owned Chrome lost foreground")
        phase["completed_at_ms"] = now(); phase["complete"] = true
        var retained = receipt["phases"] as! [[String: Any]]; retained[phaseIndex] = phase; receipt["phases"] = retained; flush()
        return phase
    }
    static func referenced(_ identity: String) throws -> AXUIElement {
        try require(identity.hasPrefix("ax-"), "invalid scope reference")
        guard let index = Int(identity.dropFirst(3)), references.indices.contains(index) else { throw Stop.refusal("unknown scope reference") }
        return references[index]
    }
    static func sameReference(_ element: AXUIElement, _ attribute: String, _ expected: String) throws {
        let (raw, target) = try reference(element, attribute)
        try require(raw["error"] as? Int32 == 0 && target != nil && raw["id"] as? String == expected, "current AX recipient reference changed")
    }
    static func verifyChain(_ identities: [String], _ pid: pid_t) throws {
        try require(!identities.isEmpty && identities.count <= 24 && Set(identities).count == identities.count, "invalid recipient chain")
        for (offset, identity) in identities.enumerated() {
            let item = try referenced(identity)
            var actual: pid_t = 0
            try require(AXUIElementSetMessagingTimeout(item, 0.15) == .success, "cannot bound recipient read")
            try require(AXUIElementGetPid(item, &actual) == .success && actual == pid, "recipient chain ownership changed")
            let observedRole = role(item)
            try require(observedRole["error"] as? Int32 == 0 && observedRole["value"] is String, "recipient chain role unavailable")
            if offset + 1 < identities.count {
                let parentID = identities[offset + 1], parent = try referenced(parentID)
                try sameReference(item, kAXParentAttribute, parentID)
                let (raw, _) = try list(parent, kAXChildrenAttribute, limit: 64)
                let ids = raw["ids"] as? [String] ?? []
                try require(raw["count_error"] as? Int32 == 0 && raw["read_error"] as? Int32 == 0 && raw["truncated"] as? Bool == false && raw["count"] as? Int == ids.count && ids.contains(identity), "current reciprocal recipient edge unavailable")
            }
        }
    }
    static func recipient(_ app: AXUIElement, _ pid: pid_t, _ executable: String, _ before: [String: Any], _ scope: [String: Any]) throws {
        guard let browser = scope["browser_window_id"] as? String, let web = scope["page_web_area_id"] as? String,
              let focused = scope["focused_ui_id"] as? String, let pageChain = scope["page_chain"] as? [String],
              let focusChain = scope["focused_chain"] as? [String],
              let roots = before["roots"] as? [String: Any], let oldWindows = roots["windows"] as? [String: Any],
              let oldIDs = oldWindows["ids"] as? [String] else { throw Stop.refusal("invalid recipient authorization") }
        try require(pageChain.first == web && pageChain.last == browser && focusChain.first == focused && focusChain.last == browser, "recipient chain endpoints differ")
        try sameReference(app, kAXFocusedWindowAttribute, browser)
        try sameReference(app, kAXMainWindowAttribute, browser)
        try sameReference(app, kAXFocusedUIElementAttribute, focused)
        let (windows, _) = try list(app, kAXWindowsAttribute, limit: 8)
        try require(windows["count_error"] as? Int32 == 0 && windows["read_error"] as? Int32 == 0 && windows["truncated"] as? Bool == false && windows["ids"] as? [String] == oldIDs && windows["count"] as? Int == oldIDs.count, "current window roster changed")
        try verifyChain(pageChain, pid); try verifyChain(focusChain, pid)
        let window = try referenced(browser), page = try referenced(web)
        try require(role(window)["value"] as? String == "AXWindow" && role(page)["value"] as? String == "AXWebArea", "recipient page/window role changed")
        let minimized = boolean(window, kAXMinimizedAttribute), url = matches(page, kAXURLAttribute, pageURL)
        try require(minimized["error"] as? Int32 == 0 && minimized["value"] as? Bool == false && url["comparison"] as? String == "equal", "recipient page/window identity changed")
        try sameReference(page, kAXWindowAttribute, browser)
        let current = try state(pid, executable)
        try require(active(current, pid), "recipient lost foreground")
        // Recheck recipient roots last, after the bounded reciprocal edge reads.
        try sameReference(app, kAXFocusedWindowAttribute, browser); try sameReference(app, kAXMainWindowAttribute, browser)
        try sameReference(app, kAXFocusedUIElementAttribute, focused)
        receipt["recipient_guard"] = ["scope": scope, "state": current, "at_ms": now(), "verified": true]
        flush()
    }
    static func main() {
        do {
            let env = ProcessInfo.processInfo.environment, args = CommandLine.arguments
            try require(env["GITHUB_ACTIONS"] == "true" && env["RUNNER_ENVIRONMENT"] == "github-hosted", "ephemeral hosted only")
            receipt["trusted"] = AXIsProcessTrusted()
            if args.count == 2 && args[1] == "preflight" {
                receipt["status"] = receipt["trusted"] as? Bool == true ? "eligible" : "inability"
                receipt["reason"] = "AXIsProcessTrusted only; no permission request or native action"
            } else {
                try require(args.count == 5, "expected owned PID, executable, exact page URL, and receipt path")
                guard let pid = pid_t(args[1]), pid > 1 else { throw Stop.refusal("invalid owned PID") }
                let executable = URL(fileURLWithPath: args[2]).resolvingSymlinksInPath().path
                let destination = URL(fileURLWithPath: args[4]).standardizedFileURL
                let allowed = URL(fileURLWithPath: env["GITHUB_WORKSPACE"] ?? "").appendingPathComponent("native-chrome-ax-discovery-evidence").resolvingSymlinksInPath()
                try require(destination.deletingLastPathComponent().resolvingSymlinksInPath() == allowed && destination.lastPathComponent == "native-ax.json", "receipt path outside owned evidence directory")
                output = destination; pageURL = args[3]; receipt["pid"] = Int(pid); receipt["executable"] = executable; receipt["page_url"] = pageURL; flush()
                try require(receipt["trusted"] as? Bool == true, "AX trust unavailable; no prompt requested")
                guard let app = NSRunningApplication(processIdentifier: pid) else { throw Stop.refusal("owned Chrome absent") }
                receipt["before_activation"] = try state(pid, executable); flush()
                receipt["activation_returned"] = app.activate(options: [.activateIgnoringOtherApps])
                let deadline = now() + 3000
                while !active(try state(pid, executable), pid) && now() < deadline { RunLoop.current.run(until: Date(timeIntervalSinceNow: 0.05)) }
                let axApp = AXUIElementCreateApplication(pid)
                try require(AXUIElementSetMessagingTimeout(axApp, 0.15) == .success, "cannot bound AX calls")
                let beforePhase = try phase("before_cmd_f", axApp, pid, executable)
                // The pinned parent validates the full redacted graph and rereads CDP
                // before releasing this one-action handshake. EOF always means no action.
                FileHandle.standardOutput.write(Data("AX_SCOPE_READY\n".utf8))
                guard let line = readLine(), line.utf8.count <= 16384,
                      let bytes = line.data(using: .utf8), let authorization = try JSONSerialization.jsonObject(with: bytes) as? [String: Any],
                      authorization["command"] as? String == "allow_single_cmd_f",
                      let scope = authorization["scope"] as? [String: Any] else { throw Stop.refusal("CDP/AX scope authorization absent") }
                receipt["authorization"] = ["scope": scope, "at_ms": now()]; flush()
                try recipient(axApp, pid, executable, beforePhase, scope)
                guard let source = CGEventSource(stateID: .privateState),
                      let down = CGEvent(keyboardEventSource: source, virtualKey: 3, keyDown: true),
                      let up = CGEvent(keyboardEventSource: source, virtualKey: 3, keyDown: false) else { throw Stop.refusal("native Cmd-F unavailable") }
                down.flags = .maskCommand; up.flags = .maskCommand
                let before = now(); down.postToPid(pid); up.postToPid(pid)
                receipt["events"] = [["pid": Int(pid), "code": 3, "command": true, "unicode": "", "before_ms": before, "after_ms": now()]]; flush()
                RunLoop.current.run(until: Date(timeIntervalSinceNow: 1))
                _ = try phase("after_cmd_f", axApp, pid, executable)
                receipt["completed"] = true; receipt["status"] = "observed"
            }
        } catch Stop.refusal(let reason) { receipt["status"] = "inability"; receipt["reason"] = reason
        } catch { receipt["status"] = "inability"; receipt["reason"] = "native receipt or authorization failure" }
        receipt["completed_at_ms"] = now(); flush()
        let bytes = try! JSONSerialization.data(withJSONObject: receipt, options: [.sortedKeys, .prettyPrinted])
        FileHandle.standardOutput.write(bytes); FileHandle.standardOutput.write(Data("\n".utf8))
    }
}
