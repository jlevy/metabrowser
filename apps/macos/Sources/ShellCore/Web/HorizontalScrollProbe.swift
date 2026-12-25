import CoreGraphics
import WebKit

/// Inspects scrollable horizontal ancestors under the pointer in `WKContentWorld.defaultClient`
/// so two-finger trackpad swipes never hijack horizontal scrolling inside wide code blocks,
/// split diffs, CSV tables, or containers opting out via `overscroll-behavior-x`.
///
/// Runs strictly in the app's isolated client content world on demand when a scroll gesture
/// begins: zero page visibility, zero eager startup bytes, and outside the `metab` contract.
///
/// Tradeoff for embedded viewers: opaque `<embed>` elements (PDF preview) and sandboxed
/// opaque-origin `<iframe>` elements (HTML preview) cannot be inspected across their frame
/// boundary, so probing over them returns `.none`. That preserves swipe-Back over PDF and
/// HTML previews at the cost of not detecting internal horizontal scroll inside those frames.
public enum HorizontalScrollProbe {
    /// CSS viewport point `(x, y)` converted from an AppKit point inside `webView`.
    public static func cssPoint(
        from viewPoint: CGPoint,
        boundsHeight: CGFloat,
        isFlipped: Bool,
        pageZoom: Double
    ) -> CGPoint {
        let zoom = max(pageZoom, 0.01)
        let topDownY = isFlipped ? viewPoint.y : (boundsHeight - viewPoint.y)
        return CGPoint(x: viewPoint.x / zoom, y: topDownY / zoom)
    }

    static let script = """
        const epsilon = 1;
        let canScrollLeft = false;
        let canScrollRight = false;
        let blocksOverscroll = false;
        let start = document.elementFromPoint(x, y);
        let depth = 0;
        while (start && start.shadowRoot && depth < 16) {
            const nested = start.shadowRoot.elementFromPoint(x, y);
            if (!nested || nested === start) break;
            start = nested;
            depth += 1;
        }
        const docRoot = document.scrollingElement || document.documentElement;
        const checkElement = (el, isRoot) => {
            if (!el) return;
            const style = getComputedStyle(el);
            if (style.overscrollBehaviorX === "none" || style.overscrollBehaviorX === "contain") {
                blocksOverscroll = true;
            }
            let overflowX = style.overflowX;
            // CSS Overflow §3.3: `body`'s overflow propagates to the viewport when `html`
            // keeps default `overflow-x: visible`.
            if (isRoot && el === document.documentElement && document.body && overflowX === "visible") {
                overflowX = getComputedStyle(document.body).overflowX;
            }
            const scrollable = isRoot
                ? overflowX !== "hidden" && overflowX !== "clip"
                : overflowX === "auto" || overflowX === "scroll" || overflowX === "overlay";
            if (!scrollable) return;
            const maxScroll = el.scrollWidth - el.clientWidth;
            if (maxScroll <= epsilon) return;
            if (style.direction === "rtl") {
                // On macOS WebKit, RTL `scrollLeft` spans `[-maxScroll, 0]` with `0` at the
                // right edge; checking `direction === "rtl"` unconditionally avoids inverting
                // boundaries during positive rubber-band bounce at the right edge.
                if (el.scrollLeft > -maxScroll + epsilon) canScrollLeft = true;
                if (el.scrollLeft < -epsilon) canScrollRight = true;
            } else {
                if (el.scrollLeft > epsilon) canScrollLeft = true;
                if (el.scrollLeft < maxScroll - epsilon) canScrollRight = true;
            }
        };
        const visited = new Set();
        for (let el = start; el && el !== docRoot && !visited.has(el); ) {
            visited.add(el);
            checkElement(el, false);
            if (el.assignedSlot) {
                el = el.assignedSlot;
            } else if (el.parentElement) {
                el = el.parentElement;
            } else {
                const root = el.getRootNode && el.getRootNode();
                el = root instanceof ShadowRoot ? root.host : null;
            }
        }
        checkElement(docRoot, true);
        if (document.body && document.body !== docRoot) {
            const bodyOverscroll = getComputedStyle(document.body).overscrollBehaviorX;
            if (bodyOverscroll === "none" || bodyOverscroll === "contain") {
                blocksOverscroll = true;
            }
        }
        return { canScrollLeft, canScrollRight, blocksOverscroll };
        """

    private static func parse(_ result: Result<Any, any Error>) -> HorizontalScrollBoundary {
        guard case .success(let value) = result,
              let dict = value as? [String: Any],
              let left = dict["canScrollLeft"] as? Bool,
              let right = dict["canScrollRight"] as? Bool,
              let blocks = dict["blocksOverscroll"] as? Bool
        else { return .blocked }
        return HorizontalScrollBoundary(
            canScrollLeft: left, canScrollRight: right, blocksOverscroll: blocks)
    }

    /// Dispatches the horizontal scroll boundary probe synchronously to WebKit IPC before
    /// returning so a `.began` probe runs ahead of `super.scrollWheel(with:)`.
    /// Fails safe to `.blocked` while pinch-magnified or if evaluation fails.
    public static func probe(
        at viewPoint: CGPoint,
        in webView: WKWebView,
        completion: @escaping @MainActor (HorizontalScrollBoundary) -> Void
    ) {
        // While pinch-magnified, two-finger horizontal dragging pans WebKit's visual viewport
        // even when DOM containers report zero overflow.
        guard webView.magnification <= 1.001 else {
            completion(.blocked)
            return
        }
        let point = cssPoint(
            from: viewPoint,
            boundsHeight: webView.bounds.height,
            isFlipped: webView.isFlipped,
            pageZoom: webView.pageZoom)
        guard point.x.isFinite, point.y.isFinite else {
            completion(.blocked)
            return
        }
        webView.callAsyncJavaScript(
            Self.script,
            arguments: ["x": Double(point.x), "y": Double(point.y)],
            in: nil,
            in: .defaultClient
        ) { result in
            MainActor.assumeIsolated {
                completion(Self.parse(result))
            }
        }
    }

    /// Queries the horizontal scroll boundary at `viewPoint` (in `webView`'s coordinate space).
    /// Fails safe to `.blocked` while pinch-magnified or if evaluation fails.
    public static func probe(at viewPoint: CGPoint, in webView: WKWebView) async -> HorizontalScrollBoundary {
        await withCheckedContinuation { continuation in
            probe(at: viewPoint, in: webView) { boundary in
                continuation.resume(returning: boundary)
            }
        }
    }
}
