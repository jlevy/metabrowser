import CoreGraphics
import WebKit

/// Inspects scrollable horizontal ancestors under the pointer in `WKContentWorld.defaultClient`
/// so two-finger trackpad swipes never hijack horizontal scrolling inside wide code blocks,
/// split diffs, CSV tables, or containers opting out via `overscroll-behavior-x`.
///
/// Runs strictly in the app's isolated client content world on demand when a scroll gesture
/// begins: zero page visibility, zero eager startup bytes, and outside the `metab` contract.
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
        const start = document.elementFromPoint(x, y);
        const docRoot = document.scrollingElement || document.documentElement;
        const checkElement = (el, isRoot) => {
            if (!el) return;
            const style = getComputedStyle(el);
            if (style.overscrollBehaviorX === "none" || style.overscrollBehaviorX === "contain") {
                blocksOverscroll = true;
            }
            const overflowX = style.overflowX;
            const scrollable = isRoot
                ? overflowX !== "hidden" && overflowX !== "clip"
                : overflowX === "auto" || overflowX === "scroll" || overflowX === "overlay";
            if (!scrollable) return;
            const maxScroll = el.scrollWidth - el.clientWidth;
            if (maxScroll <= epsilon) return;
            if (style.direction === "rtl" && el.scrollLeft <= 0) {
                if (el.scrollLeft > -maxScroll + epsilon) canScrollLeft = true;
                if (el.scrollLeft < -epsilon) canScrollRight = true;
            } else {
                if (el.scrollLeft > epsilon) canScrollLeft = true;
                if (el.scrollLeft < maxScroll - epsilon) canScrollRight = true;
            }
        };
        for (let el = start; el && el !== docRoot; el = el.parentElement) {
            checkElement(el, false);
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

    /// Queries the horizontal scroll boundary at `viewPoint` (in `webView`'s coordinate space).
    /// Fails safe to `.blocked` if evaluation fails so an error never causes spurious navigation.
    public static func probe(at viewPoint: CGPoint, in webView: WKWebView) async -> HorizontalScrollBoundary {
        let point = cssPoint(
            from: viewPoint,
            boundsHeight: webView.bounds.height,
            isFlipped: webView.isFlipped,
            pageZoom: webView.pageZoom)
        guard point.x.isFinite, point.y.isFinite else { return .blocked }
        do {
            let result: Any? = try await webView.callAsyncJavaScript(
                Self.script,
                arguments: ["x": Double(point.x), "y": Double(point.y)],
                contentWorld: .defaultClient)
            guard let dict = result as? [String: Any],
                  let left = dict["canScrollLeft"] as? Bool,
                  let right = dict["canScrollRight"] as? Bool,
                  let blocks = dict["blocksOverscroll"] as? Bool
            else { return .blocked }
            return HorizontalScrollBoundary(
                canScrollLeft: left, canScrollRight: right, blocksOverscroll: blocks)
        } catch {
            return .blocked
        }
    }
}
