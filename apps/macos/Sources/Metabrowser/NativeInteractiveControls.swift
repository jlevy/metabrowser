import AppKit
import ShellCore
import SwiftUI

/// Leak-free AppKit cursor-rect overlay for native SwiftUI controls (such as `Toggle` and
/// `DisclosureGroup`) that do not wrap `ChromeButton` or `ChromePushButton`.
///
/// Uses AppKit's `resetCursorRects()` and `.cursorUpdate` tracking areas rather than
/// `NSCursor.push()`/`pop()`, so pointer exits, view removal, window deactivation, and
/// `.disabled(true)` transitions can never leak a stuck pointing-hand cursor.
final class PointerCursorView: NSView {
    private var trackingArea: NSTrackingArea?

    var isCursorEnabled = true {
        didSet {
            guard isCursorEnabled != oldValue else { return }
            window?.invalidateCursorRects(for: self)
        }
    }

    var showsPointingHandCursor: Bool {
        NativeChromeStyle.showsPointingHandCursor(enabled: isCursorEnabled)
    }

    override func hitTest(_ point: NSPoint) -> NSView? { nil }

    override func resetCursorRects() {
        super.resetCursorRects()
        if showsPointingHandCursor {
            addCursorRect(bounds, cursor: .pointingHand)
        }
    }

    override func updateTrackingAreas() {
        super.updateTrackingAreas()
        if let trackingArea { removeTrackingArea(trackingArea) }
        let area = NSTrackingArea(
            rect: bounds,
            options: [.cursorUpdate, .activeInKeyWindow, .inVisibleRect],
            owner: self,
            userInfo: nil)
        addTrackingArea(area)
        trackingArea = area
    }

    override func cursorUpdate(with event: NSEvent) {
        if showsPointingHandCursor {
            NSCursor.pointingHand.set()
        } else {
            NSCursor.arrow.set()
        }
    }

    override func viewDidMoveToWindow() {
        super.viewDidMoveToWindow()
        window?.invalidateCursorRects(for: self)
    }
}

private struct PointerCursorOverlay: NSViewRepresentable {
    @Environment(\.isEnabled) private var isEnabled

    func makeNSView(context: Context) -> PointerCursorView {
        let view = PointerCursorView(frame: .zero)
        view.isCursorEnabled = isEnabled
        return view
    }

    func updateNSView(_ view: PointerCursorView, context: Context) {
        view.isCursorEnabled = isEnabled
    }
}

extension View {
    /// Applies a leak-free pointing-hand cursor while enabled (and standard arrow cursor
    /// while disabled) to a native SwiftUI interactive control.
    func nativePointerCursor() -> some View {
        overlay(PointerCursorOverlay().allowsHitTesting(false))
    }
}
