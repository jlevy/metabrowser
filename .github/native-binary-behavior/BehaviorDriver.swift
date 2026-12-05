import AppKit
import ApplicationServices
import Foundation
import WebKit

func emit(_ object: [String: Any]) {
    guard let data = try? JSONSerialization.data(withJSONObject: object, options: [.sortedKeys]) else { exit(2) }
    FileHandle.standardOutput.write(data)
    FileHandle.standardOutput.write(Data("\n".utf8))
}

func fail(_ message: String) -> Never {
    emit(["schema": "native-binary-behavior/v1", "error": message])
    exit(2)
}

@MainActor
final class BehaviorDriver: NSObject, NSApplicationDelegate, WKNavigationDelegate {
    let url: URL
    let script: String
    let output: URL
    let finder = PageFind()
    var window: NSWindow!
    var web: WKWebView!
    var foreground: ForegroundExperiment!
    var decisions: [[String: Any]] = []
    var cases: [[String: Any]] = []
    var finished = false
    var started = 0
    var loaded = 0
    var record: [String: Any] = ["schema": "native-binary-behavior/v1", "diagnostic_only": true]

    init(url: URL, script: String, output: URL) {
        self.url = url
        self.script = script
        self.output = output
    }

    func persist() {
        record["cases"] = cases
        record["navigation"] = ["decisions": decisions, "started": started, "finished": loaded]
        guard let data = try? JSONSerialization.data(withJSONObject: record, options: [.sortedKeys, .prettyPrinted]) else { fail("record encoding") }
        do { try data.write(to: output, options: .atomic) } catch { fail("record write: \(error)") }
    }

    func finish(_ error: String? = nil) {
        guard !finished else { return }
        finished = true
        record["error"] = error.map { $0 as Any } ?? NSNull()
        if let foreground { record["foreground_experiment"] = foreground.finish() }
        record["completed"] = error == nil
        persist()
        emit(record)
        NSApp.terminate(nil)
    }

    func applicationDidFinishLaunching(_ notification: Notification) {
        let configuration = WKWebViewConfiguration()
        configuration.websiteDataStore = .nonPersistent()
        configuration.userContentController.addUserScript(WKUserScript(source: script, injectionTime: .atDocumentStart, forMainFrameOnly: true))
        web = WKWebView(frame: NSRect(x: 0, y: 0, width: 1200, height: 820), configuration: configuration)
        let selector = Selector(("_setWindowOcclusionDetectionEnabled:"))
        let disableOcclusion = web.responds(to: selector)
        if disableOcclusion { web.setValue(false, forKey: "windowOcclusionDetectionEnabled") }
        web.navigationDelegate = self
        window = NSWindow(contentRect: NSRect(x: 0, y: 0, width: 1200, height: 820), styleMask: [.titled, .closable], backing: .buffered, defer: false)
        window.contentView = web
        window.level = .floating
        window.title = "Hosted native Find behavior pilot"
        if let screen = NSScreen.main { window.setFrameTopLeftPoint(NSPoint(x: screen.visibleFrame.minX, y: screen.visibleFrame.maxY)) }
        foreground = ForegroundExperiment(window: window)
        window.makeKeyAndOrderFront(nil)
        foreground.requestActivation()
        record["engine"] = ["name": "WKWebView", "webkit_bundle_version": Bundle(for: WKWebView.self).infoDictionary?["CFBundleVersion"] as? String ?? "unknown",
                            "macos": ProcessInfo.processInfo.operatingSystemVersionString,
                            "web_view_class": String(describing: type(of: web!)), "occlusion_detection_disabled": disableOcclusion]
        record["api"] = "production PageFind.search -> WKWebView.find"
        record["page_url"] = url.absoluteString
        persist()
        DispatchQueue.main.asyncAfter(deadline: .now() + 60) { [self] in finish("bounded pilot timeout") }
        foreground.afterCommonSettle { [self] in web.load(URLRequest(url: url)) }
    }

    func webView(_ webView: WKWebView, decidePolicyFor action: WKNavigationAction,
                 decisionHandler: @escaping @MainActor (WKNavigationActionPolicy) -> Void) {
        let allowed = action.targetFrame?.isMainFrame == true && action.request.url == url && decisions.isEmpty
        decisions.append(["url": action.request.url?.absoluteString ?? "missing", "allowed": allowed, "main_frame": action.targetFrame?.isMainFrame ?? false])
        persist()
        decisionHandler(allowed ? .allow : .cancel)
        if !allowed { finish("unexpected navigation") }
    }

    func webView(_ webView: WKWebView, didStartProvisionalNavigation navigation: WKNavigation!) { started += 1; persist() }
    func webView(_ webView: WKWebView, didFinish navigation: WKNavigation!) {
        loaded += 1
        guard loaded == 1 else { finish("duplicate navigation completion"); return }
        Task { @MainActor in
            do { try await runChecks() } catch { finish("page evaluation: \(error)") }
        }
    }
    func webView(_ webView: WKWebView, didFail navigation: WKNavigation!, withError error: any Error) { finish("navigation: \(error)") }
    func webView(_ webView: WKWebView, didFailProvisionalNavigation navigation: WKNavigation!, withError error: any Error) { finish("provisional navigation: \(error)") }
    func webViewWebContentProcessDidTerminate(_ webView: WKWebView) { finish("web process terminated") }

    func evaluate(_ body: String, arguments: [String: Any] = [:]) async throws -> Any? {
        try await web.callAsyncJavaScript(body, arguments: arguments, in: nil, contentWorld: .page)
    }

    func runChecks() async throws {
        record["initial_clock"] = try await evaluate("return __behaviorClock.snapshot();")
        guard let roster = try await evaluate("return __behaviorFixture.cases.map(x=>x.id);") as? [String] else { finish("fixture roster missing"); return }
        for id in roster {
            guard let prepared = try await evaluate("return await __behaviorFixture.prepare(id);", arguments: ["id": id]) as? [String: Any],
                  let needle = prepared["needle"] as? String else { finish("fixture preparation missing"); return }
            var row: [String: Any] = ["id": id, "prepared": prepared, "native_before": foreground.state("before_find")]
            // This is the unmodified production search implementation, not window.find.
            row["native_match_found"] = await finder.search(needle, in: web).map { $0 as Any } ?? NSNull()
            row["native_after"] = foreground.state("after_find")
            row["checkpoints"] = try await evaluate("return await __behaviorFixture.checkpoints();")
            cases.append(row)
            persist()
        }
        record["clock_rows"] = try await evaluate("return await __behaviorFixture.clockDone;")
        record["final_page"] = try await evaluate("return __behaviorFixture.export();")
        finish()
    }
}

@main
struct Main {
    @MainActor static func main() {
        let env = ProcessInfo.processInfo.environment
        guard env["GITHUB_ACTIONS"] == "true", env["RUNNER_ENVIRONMENT"] == "github-hosted",
              env["RUNNER_OS"] == "macOS", env["CI"] == "true" else { fail("hosted macOS only") }
        let arguments = CommandLine.arguments
        if arguments.count == 2, arguments[1] == "ax-preflight" {
            // The no-options API never asks for permission or changes TCC state.
            let trusted = AXIsProcessTrusted()
            emit(["schema": "chrome-find-eligibility/v1", "method": "AXIsProcessTrusted", "trusted": trusted,
                  "prompt_requested": false, "tcc_changed": false, "chrome_started": false,
                  "find_exercised": false, "status": "not_verified",
                  "reason": trusted ? "Chrome menu/query/result adapter is not established by this pilot" : "Accessibility permission unavailable"])
            return
        }
        guard arguments.count == 4, let url = URL(string: arguments[1]), url.scheme == "http", url.host == "127.0.0.1",
              url.path == "/fixture.html", url.query == nil, url.fragment == nil,
              let script = try? String(contentsOfFile: arguments[2], encoding: .utf8) else { fail("fixed loopback URL, script and output required") }
        let application = NSApplication.shared
        application.setActivationPolicy(.regular)
        let driver = BehaviorDriver(url: url, script: script, output: URL(fileURLWithPath: arguments[3]))
        application.delegate = driver
        application.run()
        withExtendedLifetime(driver) {}
    }
}
