// The demo spike's native host: the gate's window, held open and driven over stdin.
//
//   webkit-driver drive about:blank WIDTHxHEIGHT light|dark
//
// explorations/gui-demo/backends/macos/host.mjs starts it. The window holds the app's web
// view class built from the app's configuration, as every mode here does, and is shown,
// sized to the scenario, and kept above other windows. Commands arrive one JSON object a
// line on stdin, each with an `id`, and each is answered by one line on stdout with the
// same `id`: `{"id", "ok": true, "value"}` or `{"id", "ok": false, "error"}`. The first line
// out, before any command, is `{"event": "ready", ...}`. Closing stdin ends the process.
//
// Input is in-process: each event is an NSEvent made here and handed to the web view (a
// press, a release, or a move) or to the window (a key), so WebKit makes trusted DOM events
// from it. Nothing is posted to the system's event stream, so no Accessibility grant is
// needed, the real pointer never moves, and the app never takes focus: the window says it
// is key (`DriveWindow`), which is all WebKit asks before it hands a page a move. The
// camera is `WKWebView.takeSnapshot`, which needs no Screen Recording grant and sees the
// web content alone: no title bar, no system cursor.
import AppKit
import ImageIO
import ShellViews
import UniformTypeIdentifiers
import WebKit

/// An image handed to a background queue to encode. A CGImage is immutable, so sharing one
/// across threads is safe.
nonisolated struct FrameImage: @unchecked Sendable {
    let image: CGImage
}

/// Writes captured frames on a background queue, so encoding never holds up the next
/// snapshot or the page.
nonisolated final class FrameWriter: @unchecked Sendable {
    private let queue = DispatchQueue(label: "gui-demo.frames", qos: .userInitiated, attributes: .concurrent)
    private let group = DispatchGroup()
    private let lock = NSLock()
    private var errors: [String] = []

    func write(_ frame: FrameImage, to url: URL, type: UTType, quality: Double) {
        queue.async(group: group) {
            guard let destination = CGImageDestinationCreateWithURL(url as CFURL, type.identifier as CFString, 1, nil)
            else {
                self.note("cannot create \(url.path)")
                return
            }
            let options: [CFString: Any] = type == .jpeg ? [kCGImageDestinationLossyCompressionQuality: quality] : [:]
            CGImageDestinationAddImage(destination, frame.image, options as CFDictionary)
            if !CGImageDestinationFinalize(destination) {
                self.note("cannot write \(url.path)")
            }
        }
    }

    private func note(_ error: String) {
        lock.withLock { errors.append(error) }
    }

    /// Waits for every write to finish and returns the errors.
    func finish() async -> [String] {
        await withCheckedContinuation { continuation in
            group.notify(queue: .global()) { continuation.resume() }
        }
        return lock.withLock { errors }
    }
}

/// The snapshot camera's state while it films.
final class Film {
    let directory: URL
    let type: UTType
    let quality: Double
    let interval: Double
    let afterScreenUpdates: Bool
    let writer = FrameWriter()
    var running = true
    var frames: [[String: Any]] = []
    var snapshots = 0
    var latencies: [Double] = []
    var finished: CheckedContinuation<Void, Never>?
    var stopped = false

    init(directory: URL, type: UTType, quality: Double, fps: Double, afterScreenUpdates: Bool) {
        self.directory = directory
        self.type = type
        self.quality = quality
        interval = 1 / fps
        self.afterScreenUpdates = afterScreenUpdates
    }
}

/// The drive host's window. It says it is key and main whatever the app's state, and takes
/// only the input the host gives it.
///
/// WebKit hands a page a pointer move with no button down only while the page is active
/// (`WebFrame::handleMouseEvent`; otherwise only the scrollbars see it), and it makes the
/// page active while the window is key (`PageClientImpl::isViewWindowActive`). A window is
/// really key only while its app is active, and an app started from a terminal or an agent
/// is refused activation; taking it with the deprecated call works, but steals the person's
/// focus for the length of a take and loses it when they click away. Claiming key needs
/// neither, so a take runs beside whatever the person is doing, and the person's real
/// pointer or keyboard over the window is dropped, so it never reaches a take.
final class DriveWindow: NSWindow {
    /// True while the host hands this window an event of its own.
    var injecting = false
    /// Real input events the window dropped, which the take's receipt reports.
    var dropped = 0

    override var isKeyWindow: Bool { true }
    override var isMainWindow: Bool { true }

    override func sendEvent(_ event: NSEvent) {
        let input: Set<NSEvent.EventType> = [
            .mouseMoved, .leftMouseDown, .leftMouseUp, .leftMouseDragged, .rightMouseDown, .rightMouseUp,
            .rightMouseDragged, .otherMouseDown, .otherMouseUp, .otherMouseDragged, .scrollWheel, .keyDown, .keyUp,
            .flagsChanged, .mouseEntered, .mouseExited, .magnify, .swipe, .rotate, .gesture, .pressure,
        ]
        if input.contains(event.type), !injecting {
            dropped += 1
            return
        }
        super.sendEvent(event)
    }

    func inject(_ event: NSEvent) {
        injecting = true
        defer { injecting = false }
        sendEvent(event)
    }
}

/// Milliseconds since the Unix epoch on the wall clock, the page's `Date.now()` clock.
func wallMs() -> Double { Date().timeIntervalSince1970 * 1000 }

/// WebKit's own entry for a pointer move, from its testing interface (WKWebViewMac.mm):
/// WKWebView has no `mouseMoved(with:)` of its own, since its moves arrive through a
/// tracking area's observer, so a move handed to the view by the public method goes
/// nowhere.
let simulateMouseMove = Selector(("_simulateMouseMove:"))

extension Driver {
    /// Shows the window for a scenario and starts reading commands. Called in place of a
    /// load: a drive host loads only what a command names.
    func startDrive() {
        guard let window, let webView else { return }
        if arguments.count > 1 {
            window.appearance = NSAppearance(named: arguments[1] == "dark" ? .darkAqua : .aqua)
        }
        guard webView.responds(to: simulateMouseMove) else {
            fail("this WebKit has no _simulateMouseMove:, which the drive host's pointer moves need")
        }
        emit([
            "event": "ready", "engine": engineFacts(), "scale": window.backingScaleFactor,
            "pid": ProcessInfo.processInfo.processIdentifier,
        ])
        Thread.detachNewThread { [weak self] in
            while let line = readLine() {
                Task { @MainActor in await self?.command(line) }
            }
            Task { @MainActor in exit(0) }
        }
    }

    /// Tells the web view its window became key and main, as AppKit does when one does, so
    /// WebKit reads `isKeyWindow` again, finds the claim, and makes the page active. A new
    /// document's page starts from what WebKit last read, so each load is followed by this.
    func announceKey() {
        guard let window else { return }
        NotificationCenter.default.post(name: NSWindow.didBecomeKeyNotification, object: window)
        NotificationCenter.default.post(name: NSWindow.didBecomeMainNotification, object: window)
    }

    /// The size a drive host's window is opened at: the scenario's, from `WIDTHxHEIGHT`.
    var driveSize: NSSize {
        let parts = (arguments.first ?? "").split(separator: "x").compactMap { Double($0) }
        return parts.count == 2 ? NSSize(width: parts[0], height: parts[1]) : contentSize
    }

    func command(_ line: String) async {
        guard let data = line.data(using: .utf8),
              let message = (try? JSONSerialization.jsonObject(with: data)) as? [String: Any]
        else {
            emit(["ok": false, "error": "not a JSON object: \(line.prefix(200))"])
            return
        }
        let id = message["id"] ?? NSNull()
        do {
            let value = try await perform(message)
            emit(["id": id, "ok": true, "value": value ?? NSNull()])
        } catch {
            emit(["id": id, "ok": false, "error": String(describing: error)])
        }
    }

    func perform(_ message: [String: Any]) async throws -> Any? {
        guard let webView, let window else { throw Failure(description: "no window") }
        let op = message["op"] as? String ?? ""
        switch op {
        case "addScript":
            let source = message["source"] as? String ?? ""
            webView.configuration.userContentController.addUserScript(
                WKUserScript(source: source, injectionTime: .atDocumentStart, forMainFrameOnly: true))
            return nil
        case "navigate":
            guard let url = URL(string: message["url"] as? String ?? "") else { throw Failure(description: "no url") }
            var origin = URLComponents()
            origin.scheme = url.scheme
            origin.host = url.host(percentEncoded: false)
            origin.port = url.port
            policy.origin = origin.url
            // Answered once the document has loaded, so no script is run in the one it replaces.
            await withCheckedContinuation { continuation in
                navigated = continuation
                webView.load(URLRequest(url: url))
            }
            announceKey()
            return nil
        case "eval":
            // JSON across the boundary, so a value arrives as the page made it: WebKit's own
            // conversion turns a whole number into a double and drops undefined in arrays.
            let expression = message["expression"] as? String ?? "undefined"
            let value = try await webView.callAsyncJavaScript(
                "const value = await (\(expression)); return value === undefined ? null : JSON.stringify(value);",
                arguments: [:], in: nil, contentWorld: .page)
            return value as? String
        case "mouse":
            try mouse(message, in: window, webView: webView)
            return nil
        case "wheel":
            try wheel(message, webView: webView)
            return nil
        case "key":
            try key(message, in: window)
            return nil
        case "screenshot":
            let image = try await webView.takeSnapshot(configuration: nil)
            guard let tiff = image.tiffRepresentation, let bitmap = NSBitmapImageRep(data: tiff),
                  let png = bitmap.representation(using: .png, properties: [:])
            else { throw Failure(description: "the snapshot did not encode") }
            return png.base64EncodedString()
        case "state":
            return [
                "app_active": NSApp.isActive, "dropped": (window as? DriveWindow)?.dropped ?? 0,
                "first_responder": window.firstResponder.map { String(describing: type(of: $0)) } ?? "",
                "occlusion_visible": window.occlusionState.contains(.visible),
            ]
        case "film":
            return try startFilm(message, webView: webView)
        case "stopFilm":
            return await stopFilm()
        default:
            throw Failure(description: "unknown op \(op)")
        }
    }

    // MARK: Input

    /// A press, release, or move of the left button at a point in the page's CSS pixels,
    /// which are the web view's points at the app's page zoom of 1.
    func mouse(_ message: [String: Any], in window: NSWindow, webView: WKWebView) throws {
        let x = message["x"] as? Double ?? 0
        let y = message["y"] as? Double ?? 0
        let point = webView.convert(NSPoint(x: x, y: y), to: nil)
        let kind: NSEvent.EventType
        switch message["type"] as? String {
        case "down": kind = .leftMouseDown
        case "up": kind = .leftMouseUp
        default: kind = buttonDown ? .leftMouseDragged : .mouseMoved
        }
        if kind == .leftMouseDown { buttonDown = true }
        if kind == .leftMouseUp { buttonDown = false }
        eventNumber += 1
        guard let event = NSEvent.mouseEvent(
            with: kind, location: point, modifierFlags: [], timestamp: ProcessInfo.processInfo.systemUptime,
            windowNumber: window.windowNumber, context: nil, eventNumber: eventNumber,
            clickCount: kind == .mouseMoved || kind == .leftMouseDragged ? 0 : 1,
            pressure: kind == .leftMouseDown || kind == .leftMouseDragged ? 1 : 0)
        else { throw Failure(description: "could not make a mouse event") }
        // Straight to the web view: AppKit treats a press in a window of an app that is not
        // active as the click that activates it, and does not pass it on.
        switch kind {
        case .leftMouseDown: webView.mouseDown(with: event)
        case .leftMouseUp: webView.mouseUp(with: event)
        case .leftMouseDragged: webView.mouseDragged(with: event)
        default: webView.perform(simulateMouseMove, with: event)
        }
    }

    /// A wheel turn of `deltaY` CSS pixels over a point, as a trackpad's pixel scroll.
    func wheel(_ message: [String: Any], webView: WKWebView) throws {
        let x = message["x"] as? Double ?? 0
        let y = message["y"] as? Double ?? 0
        let deltaY = message["deltaY"] as? Double ?? 0
        guard let window = webView.window,
              let cg = CGEvent(
                  scrollWheelEvent2Source: nil, units: .pixel, wheelCount: 1, wheel1: Int32(-deltaY.rounded()),
                  wheel2: 0, wheel3: 0)
        else { throw Failure(description: "could not make a wheel event") }
        // A CGEvent's location is global, with the origin at the top left of the main screen.
        let inWindow = webView.convert(NSPoint(x: x, y: y), to: nil)
        let onScreen = window.convertPoint(toScreen: inWindow)
        let height = NSScreen.screens.first?.frame.height ?? 0
        cg.location = CGPoint(x: onScreen.x, y: height - onScreen.y)
        guard let event = NSEvent(cgEvent: cg) else { throw Failure(description: "could not wrap a wheel event") }
        webView.scrollWheel(with: event)
    }

    /// A key down or up: `keyCode` is the Mac virtual key code, `characters` what the key
    /// types with the modifiers held, and `ignoring` what it types without them.
    func key(_ message: [String: Any], in window: NSWindow) throws {
        let down = message["type"] as? String != "up"
        let shift = message["shift"] as? Bool ?? false
        eventNumber += 1
        guard let event = NSEvent.keyEvent(
            with: down ? .keyDown : .keyUp, location: .zero, modifierFlags: shift ? [.shift] : [],
            timestamp: ProcessInfo.processInfo.systemUptime, windowNumber: window.windowNumber, context: nil,
            characters: message["characters"] as? String ?? "",
            charactersIgnoringModifiers: message["ignoring"] as? String ?? "", isARepeat: false,
            keyCode: UInt16(message["keyCode"] as? Int ?? 0))
        else { throw Failure(description: "could not make a key event") }
        // Through the window, which hands a key to its first responder, the web view.
        (window as? DriveWindow)?.inject(event)
    }

    // MARK: The snapshot camera

    func startFilm(_ message: [String: Any], webView: WKWebView) throws -> Any? {
        guard film == nil else { throw Failure(description: "already filming") }
        let directory = URL(fileURLWithPath: message["dir"] as? String ?? "frames")
        try FileManager.default.createDirectory(at: directory, withIntermediateDirectories: true)
        let png = message["format"] as? String == "png"
        let film = Film(
            directory: directory, type: png ? .png : .jpeg, quality: (message["quality"] as? Double ?? 90) / 100,
            fps: message["fps"] as? Double ?? 60, afterScreenUpdates: message["afterScreenUpdates"] as? Bool ?? true)
        self.film = film
        Task { @MainActor in await self.filmLoop(film, webView: webView) }
        return nil
    }

    /// Snapshots the page on a fixed cadence, or as fast as snapshots return when that is
    /// slower, and writes each one that differs from the one before. A frame is shown from
    /// when its snapshot returned: the page was in that state no later than then.
    func filmLoop(_ film: Film, webView: WKWebView) async {
        var previous: Data?
        var due = Date().timeIntervalSince1970
        let configuration = WKSnapshotConfiguration()
        configuration.afterScreenUpdates = film.afterScreenUpdates
        let suffix = film.type == .png ? "png" : "jpg"
        while film.running {
            let requested = wallMs()
            guard let image = try? await webView.takeSnapshot(configuration: configuration),
                  let cg = image.cgImage(forProposedRect: nil, context: nil, hints: nil)
            else { break }
            let returned = wallMs()
            film.snapshots += 1
            film.latencies.append(returned - requested)
            let pixels = cg.dataProvider?.data as Data?
            if pixels == nil || pixels != previous {
                previous = pixels
                let index = film.frames.count
                let name = String(format: "%06d.%@", index, suffix)
                film.writer.write(
                    FrameImage(image: cg), to: film.directory.appendingPathComponent(name), type: film.type,
                    quality: film.quality)
                film.frames.append([
                    "index": index, "wall_ms": returned, "requested_ms": requested, "file": name,
                    "width": cg.width, "height": cg.height,
                ])
            }
            due += film.interval
            let wait = due - Date().timeIntervalSince1970
            if wait > 0 {
                try? await Task.sleep(for: .seconds(wait))
            } else {
                due = Date().timeIntervalSince1970
            }
        }
        film.stopped = true
        film.finished?.resume()
        film.finished = nil
    }

    func stopFilm() async -> Any? {
        guard let film else { return nil }
        film.running = false
        if !film.stopped {
            await withCheckedContinuation { film.finished = $0 }
        }
        let errors = await film.writer.finish()
        self.film = nil
        let sorted = film.latencies.sorted()
        return [
            "frames": film.frames, "snapshots": film.snapshots, "errors": errors,
            "latency_ms": [
                "min": sorted.first ?? 0, "median": sorted.isEmpty ? 0 : sorted[sorted.count / 2],
                "max": sorted.last ?? 0,
            ],
        ]
    }
}
