// Run the Values transition probe in an offscreen, nonactivating WKWebView. The probe
// arrives on stdin; only its JSON result is printed. This never opens the installed app.
import AppKit
import WebKit

@MainActor
final class ValuesProbe: NSObject, WKNavigationDelegate {
    let source: String
    let panel: NSPanel
    let webView: WKWebView

    init(source: String) {
        self.source = source
        panel = NSPanel(
            contentRect: NSRect(x: -10000, y: -10000, width: 1280, height: 900),
            styleMask: [.borderless, .nonactivatingPanel], backing: .buffered, defer: false
        )
        webView = WKWebView(frame: NSRect(x: 0, y: 0, width: 1280, height: 900))
        super.init()
        panel.contentView = webView
        panel.orderBack(nil)
        webView.navigationDelegate = self
    }

    func webView(_ webView: WKWebView, didFinish navigation: WKNavigation!) {
        Task {
            do {
                let value = try await webView.callAsyncJavaScript(source, arguments: [:], in: nil, contentWorld: .page)
                let data = try JSONSerialization.data(withJSONObject: value ?? NSNull(), options: [.sortedKeys])
                FileHandle.standardOutput.write(data)
                FileHandle.standardOutput.write(Data("\n".utf8))
                exit(0)
            } catch {
                self.fail(String(describing: error))
            }
        }
    }

    func webView(_ webView: WKWebView, didFailProvisionalNavigation navigation: WKNavigation!, withError error: Error) {
        fail(String(describing: error))
    }

    func fail(_ message: String) {
        FileHandle.standardError.write(Data((message + "\n").utf8))
        exit(1)
    }
}

MainActor.assumeIsolated {
    let app = NSApplication.shared
    app.setActivationPolicy(.prohibited)
    let source = String(data: FileHandle.standardInput.readDataToEndOfFile(), encoding: .utf8)!
    let probe = ValuesProbe(source: source)
    probe.webView.load(URLRequest(url: URL(string: CommandLine.arguments[1])!))
    DispatchQueue.main.asyncAfter(deadline: .now() + 30) {
        probe.fail("the offscreen WebKit Values probe timed out")
    }
    app.run()
}
