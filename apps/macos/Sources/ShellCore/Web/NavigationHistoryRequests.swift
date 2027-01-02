import CoreFoundation
import WebKit

public final class NavigationHistoryRequests: NSObject, WKScriptMessageHandler {
    public static let action = "navigation-history"
    public static let handlerName = "metabrowserNavigation"
    public static let commandArrowHandlerName = "metabrowserCommandArrow"
    /// Isolated app content world for Command-Left / Command-Right equivalence outside
    /// editable elements, unreachable by page scripts.
    public static var commandArrowWorld: WKContentWorld { .defaultClient }

    public enum Direction: String, Sendable {
        case back, forward
    }

    public struct Label {
        public let url: String
        public let title: String
        public let icon: String?
        public let context: String?
    }

    public enum Request {
        case state(String)
        case history(Direction, url: String)
        case commandArrow(Direction)
        case historySettled(url: String)
        case reveal(Bool, url: String)
        case label(Label)
        case interfaceFont(Bool, url: String)
    }

    static let commandArrowScript = """
        (() => {
            const nonTextInputs = new Set([
                "button", "checkbox", "color", "file", "hidden",
                "image", "radio", "range", "reset", "submit",
            ]);
            const isEditable = (node) => {
                let el = node instanceof Element ? node : null;
                while (el) {
                    if (el instanceof HTMLElement && el.isContentEditable) return true;
                    if (el instanceof HTMLTextAreaElement) return !el.disabled;
                    if (el instanceof HTMLInputElement) {
                        const type = (el.type || "text").toLowerCase();
                        if (!nonTextInputs.has(type)) return !el.disabled;
                    }
                    const shadowActive = el.shadowRoot?.activeElement;
                    if (shadowActive && shadowActive !== el) {
                        el = shadowActive;
                        continue;
                    }
                    break;
                }
                return false;
            };
            window.addEventListener("keydown", (event) => {
                if (!event.isTrusted || event.defaultPrevented || event.repeat || event.isComposing) return;
                if (!event.metaKey || event.ctrlKey || event.altKey || event.shiftKey) return;
                if (event.key !== "ArrowLeft" && event.key !== "ArrowRight") return;
                if (isEditable(document.activeElement) || isEditable(event.target)) return;
                event.preventDefault();
                window.webkit.messageHandlers.\(commandArrowHandlerName).postMessage({
                    direction: event.key === "ArrowLeft" ? "back" : "forward",
                });
            }, false);
            const notifyHistorySettled = (event) => {
                if (!event.isTrusted) return;
                const post = () => {
                    window.webkit.messageHandlers.\(commandArrowHandlerName).postMessage({
                        kind: "history-settled",
                        url: location.href,
                    });
                };
                if (typeof queueMicrotask === "function") {
                    queueMicrotask(post);
                } else {
                    Promise.resolve().then(post);
                }
            };
            window.addEventListener("popstate", notifyHistorySettled, { passive: true });
            window.addEventListener("hashchange", notifyHistorySettled, { passive: true });
        })();
        """

    private let onRequest: (WKWebView, WKFrameInfo, Request) -> Void

    public init(onRequest: @escaping (WKWebView, WKFrameInfo, Request) -> Void) {
        self.onRequest = onRequest
    }

    func install(in configuration: WKWebViewConfiguration) {
        let controller = configuration.userContentController
        controller.add(self, name: Self.handlerName)
        controller.addUserScript(WKUserScript(
            source: Self.commandArrowScript,
            injectionTime: .atDocumentStart,
            forMainFrameOnly: true,
            in: Self.commandArrowWorld))
        controller.add(self, contentWorld: Self.commandArrowWorld, name: Self.commandArrowHandlerName)
    }

    public func userContentController(_ controller: WKUserContentController, didReceive message: WKScriptMessage) {
        guard let view = message.webView else { return }
        if message.name == Self.commandArrowHandlerName {
            guard let fields = message.body as? [String: Any] else { return }
            if let kind = fields["kind"] as? String, kind == "history-settled" {
                guard let url = fields["url"] as? String, !url.isEmpty, url.utf8.count <= 65_536 else { return }
                onRequest(view, message.frameInfo, .historySettled(url: url))
                return
            }
            guard let direction = (fields["direction"] as? String).flatMap(Direction.init(rawValue:))
            else { return }
            onRequest(view, message.frameInfo, .commandArrow(direction))
            return
        }
        guard let request = Self.request(from: message.body) else { return }
        onRequest(view, message.frameInfo, request)
    }

    static func request(from body: Any) -> Request? {
        guard let fields = body as? [String: Any], let kind = fields["kind"] as? String else { return nil }
        guard let url = fields["url"] as? String, !url.isEmpty, url.utf8.count <= 65_536 else { return nil }
        switch kind {
        case "state":
            return .state(url)
        case "history":
            guard let direction = (fields["direction"] as? String).flatMap(Direction.init(rawValue:)) else {
                return nil
            }
            return .history(direction, url: url)
        case "reveal":
            guard let flag = fields["visible"] as? NSNumber, CFGetTypeID(flag) == CFBooleanGetTypeID() else {
                return nil
            }
            return .reveal(flag.boolValue, url: url)
        case "interface-font":
            guard let font = fields["font"] as? String, font == "kpress" || font == "system" else { return nil }
            return .interfaceFont(font == "system", url: url)
        case "label":
            guard let title = fields["title"] as? String, !title.isEmpty, title.utf8.count <= 512
            else { return nil }
            let icon = (fields["icon"] as? String).flatMap { $0.utf8.count <= 32 ? $0 : nil }
            let context = (fields["context"] as? String).flatMap { $0.utf8.count <= 512 ? $0 : nil }
            return .label(Label(url: url, title: title, icon: icon, context: context))
        default:
            return nil
        }
    }

    public static func allows(_ frame: WKFrameInfo, under policy: NavigationPolicy) -> Bool {
        let origin = frame.securityOrigin
        return policy.isAppDocument(
            scheme: origin.protocol, host: origin.host, port: origin.port, isMainFrame: frame.isMainFrame)
    }
}
