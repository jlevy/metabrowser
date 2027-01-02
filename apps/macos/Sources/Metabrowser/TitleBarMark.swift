import AppKit
import ShellCore
import ShellViews

/// The app icon's mark at the title bar's trailing end: a dropdown menu sharing the
/// project items (`ProjectMenuItem`) with the Help menu. AppKit keeps a trailing accessory
/// at the window's trailing edge in the title bar's row, in full screen too
/// (`TitleBarMarkLayout`).
final class TitleBarMarkController: NSTitlebarAccessoryViewController {
    let button = TitleBarMarkButton()

    init() {
        super.init(nibName: nil, bundle: nil)
        layoutAttribute = .trailing
    }

    @available(*, unavailable)
    required init?(coder: NSCoder) { fatalError("unused") }

    override func loadView() { view = button }
}

/// The mark as a pop-up menu button: a gentle highlight while the pointer is over it or
/// its menu is open, the pointing hand, and a click that opens the shared project menu.
/// A press that moves a few points becomes a window drag instead, as on the rest of the
/// title bar, so a click never moves the window and a drag never opens the menu.
///
/// What each event means is `TitleBarPressInteraction`'s, tested in `ShellCore`; this view
/// feeds it AppKit's events and carries out the effects it returns, through `makeMenu`,
/// `presentMenu`, and `dragWindow`.
final class TitleBarMarkButton: NSView {
    private let mark = TitleBarMarkImageView()
    private(set) var hoverPlateController: ChromeHoverPlateController!
    private var interaction = TitleBarPressInteraction() {
        didSet {
            if interaction.isHovered != oldValue.isHovered || interaction.isPressed != oldValue.isPressed {
                syncHoverPlate(animated: true)
            }
        }
    }
    /// While the project dropdown menu is open, keeping the highlight lit as the folder
    /// chooser does (`TitleBarTitleView`).
    private(set) var isMenuOpen = false {
        didSet {
            if isMenuOpen != oldValue { syncHoverPlate(animated: true) }
        }
    }
    /// The press a drag starts from.
    private var pressEvent: NSEvent?
    /// Builds the dropdown menu from the shared project items (`MainMenu.projectMenu`).
    var makeMenu: () -> NSMenu = { MainMenu.projectMenu() }
    /// Shows the dropdown menu under the mark.
    var presentMenu: (NSMenu, NSPoint, NSView) -> Void = { menu, point, view in
        menu.popUp(positioning: nil, at: point, in: view)
    }
    /// Drags the window from a mouse-down event, as the title bar does.
    var dragWindow: (NSEvent) -> Void = { $0.window?.performDrag(with: $0) }

    /// While the pointer is over the highlight's area, in a key window.
    var isHovered: Bool { interaction.isHovered }
    /// While a press that may still open the menu is held.
    var isPressed: Bool { interaction.isPressed }
    var chromeControlState: NativeChromeStyle.ControlState {
        NativeChromeStyle.controlState(
            enabled: true, hovered: isHovered, pressed: isPressed, menuOpen: isMenuOpen)
    }
    var showsPointingHandCursor: Bool { NativeChromeStyle.showsPointingHandCursor(enabled: true) }
    var hoverPlate: ChromeHoverPlate { hoverPlateController.plate }

    init() {
        let layout = TitleBarMarkLayout(markAspectRatio: TitleBarMarkImageView.aspectRatio, barHeight: 32)
        super.init(frame: NSRect(x: 0, y: 0, width: layout.width, height: 32))
        addSubview(mark)
        hoverPlateController = ChromeHoverPlateController(
            in: self, cornerRadius: TitleBarMarkLayout.highlightCornerRadius)
        hoverPlateController.setFrame(layout.highlight)
        focusRingType = .none
        syncHoverPlate(animated: false)
        toolTip = ProjectLinks.markMenuLabel
        setAccessibilityElement(true)
        setAccessibilityRole(.popUpButton)
        setAccessibilityLabel(ProjectLinks.markMenuLabel)
        setAccessibilityHelp("Opens the Metabrowser menu.")
    }

    @available(*, unavailable)
    required init?(coder: NSCoder) { fatalError("unused") }

    var placement: TitleBarMarkLayout {
        TitleBarMarkLayout(
            markAspectRatio: TitleBarMarkImageView.aspectRatio, barHeight: bounds.height,
            rightToLeft: userInterfaceLayoutDirection == .rightToLeft)
    }

    override func layout() {
        super.layout()
        let layout = placement
        mark.frame = layout.mark
        hoverPlateController.setFrame(layout.highlight)
        updateTrackingAreas()
        window?.invalidateCursorRects(for: self)
    }

    // MARK: - Hover

    private func syncHoverPlate(animated: Bool) {
        hoverPlateController.apply(
            state: chromeControlState, appearance: effectiveAppearance, animated: animated)
    }

    override func viewDidChangeEffectiveAppearance() {
        super.viewDidChangeEffectiveAppearance()
        hoverPlateController.refreshAppearance(effectiveAppearance)
    }

    override func resetCursorRects() {
        super.resetCursorRects()
        hoverPlateController.addCursorRect(in: self, rect: placement.highlight, interactive: true)
    }

    override func updateTrackingAreas() {
        super.updateTrackingAreas()
        hoverPlateController.updateTrackingArea(in: self, rect: placement.highlight, interactive: true)
    }

    override func mouseEntered(with event: NSEvent) { interaction.pointerEntered() }
    override func mouseExited(with event: NSEvent) { interaction.pointerExited() }
    override func cursorUpdate(with event: NSEvent) { hoverPlateController.updateCursor(interactive: true) }

    /// The tracking area stops reporting when the window resigns key, so the highlight
    /// would stay lit; it goes out then, and when the app resigns active, and a press held
    /// meanwhile opens nothing.
    @objc private func deactivated(_ notification: Notification) {
        interaction.deactivated()
        pressEvent = nil
    }

    override func viewWillMove(toWindow newWindow: NSWindow?) {
        super.viewWillMove(toWindow: newWindow)
        NotificationCenter.default.removeObserver(self)
        interaction.deactivated()
        pressEvent = nil
    }

    override func viewDidMoveToWindow() {
        super.viewDidMoveToWindow()
        guard let window else { return }
        let center = NotificationCenter.default
        center.addObserver(self, selector: #selector(deactivated(_:)), name: NSWindow.didResignKeyNotification, object: window)
        center.addObserver(
            self, selector: #selector(deactivated(_:)), name: NSApplication.didResignActiveNotification, object: NSApp)
        window.invalidateCursorRects(for: self)
        syncHoverPlate(animated: false)
    }

    // MARK: - Clicks

    /// Only the highlight's area is the button; the rest of the accessory is title bar.
    override func hitTest(_ point: NSPoint) -> NSView? {
        placement.highlight.contains(convert(point, from: superview)) ? self : nil
    }

    override var acceptsFirstResponder: Bool { false }
    override func becomeFirstResponder() -> Bool { false }
    override var mouseDownCanMoveWindow: Bool { false }
    /// A click in a window that is not key opens the menu at once, as the window buttons
    /// act on a first click.
    override func acceptsFirstMouse(for event: NSEvent?) -> Bool { true }

    override func mouseDown(with event: NSEvent) {
        if event.modifierFlags.contains(.control) {
            showMenu()
            return
        }
        pressEvent = event
        interaction.pressed(at: event.locationInWindow)
    }

    override func mouseDragged(with event: NSEvent) {
        guard let start = pressEvent, interaction.moved(to: event.locationInWindow) == .drag else { return }
        pressEvent = nil
        dragWindow(start)
    }

    override func mouseUp(with event: NSEvent) {
        pressEvent = nil
        let inside = placement.highlight.contains(convert(event.locationInWindow, from: nil))
        if interaction.released(inside: inside) == .open { showMenu() }
    }

    override func rightMouseDown(with event: NSEvent) {
        showMenu()
    }

    /// Opens the dropdown menu under the mark, trailing-aligned so the menu stays inside
    /// the window frame rather than extending past its trailing edge.
    func showMenu() {
        guard !isMenuOpen else { return }
        interaction.deactivated()
        pressEvent = nil
        let menu = makeMenu()
        isMenuOpen = true
        defer {
            isMenuOpen = false
            refreshHoverFromPointer()
        }
        let highlight = placement.highlight
        let isRTL = userInterfaceLayoutDirection == .rightToLeft
        let menuWidth = menu.size.width
        let x: CGFloat =
            if isRTL {
                menuWidth > 0 ? highlight.minX + menuWidth : highlight.minX
            } else if menuWidth > 0 {
                highlight.maxX - menuWidth
            } else {
                highlight.minX
            }
        let anchor = NSPoint(x: x, y: highlight.minY - 2)
        presentMenu(menu, anchor, self)
    }

    private func refreshHoverFromPointer() {
        guard let window, window.isKeyWindow else { return }
        let local = convert(window.mouseLocationOutsideOfEventStream, from: nil)
        if placement.highlight.contains(local) {
            interaction.pointerEntered()
        } else {
            interaction.pointerExited()
        }
    }

    // MARK: - Accessibility

    override func isAccessibilitySelectorAllowed(_ selector: Selector) -> Bool {
        if selector == #selector(accessibilityPerformShowMenu)
            || selector == #selector(accessibilityPerformPress)
        {
            return true
        }
        return super.isAccessibilitySelectorAllowed(selector)
    }

    override func accessibilityPerformPress() -> Bool {
        if interaction.accessibilityPressed() == .open {
            afterAccessibilityAction { $0.showMenu() }
        }
        return true
    }

    override func accessibilityPerformShowMenu() -> Bool {
        if interaction.accessibilityPressed() == .open {
            afterAccessibilityAction { $0.showMenu() }
        }
        return true
    }

    /// Opens the menu on the run loop's next turn in default mode so VoiceOver is not
    /// blocked inside the accessibility action while AppKit tracks the menu
    /// (`TitleBarTitleView.afterAccessibilityAction`).
    private func afterAccessibilityAction(_ body: @escaping (TitleBarMarkButton) -> Void) {
        let main = CFRunLoopGetMain()
        CFRunLoopPerformBlock(main, CFRunLoopMode.defaultMode.rawValue) { [weak self] in
            MainActor.assumeIsolated {
                if let self { body(self) }
            }
        }
        CFRunLoopWakeUp(main)
    }
}

/// The icon's mark alone, the citrine partial M and the amethyst B without the squircle,
/// rim, and panel they sit on in the app icon (`AppIconMark`). It is drawn from the icon
/// masters' own outlines at whatever size and scale the screen needs, so it is as crisp
/// at 1x as on a Retina screen. Both variants' icons draw the same mark.
///
/// An image view, so that AppKit dims it in an inactive window's title bar as it dims a
/// system title's proxy icon. The button around it is the accessibility element and takes
/// every click.
final class TitleBarMarkImageView: NSImageView {
    /// The mark's width for its height: its ink is 241.654 by 166.977 master units.
    static let aspectRatio = AppIconMark.ink.width / AppIconMark.ink.height
    /// The mark's outlines, in the master's units, in drawing order.
    private static let paths = AppIconMark.glyphs.compactMap { AppIconMark.path($0.path) }

    init() {
        super.init(frame: .zero)
        imageScaling = .scaleProportionallyUpOrDown
        isEditable = false
        unregisterDraggedTypes()
        setAccessibilityElement(false)
        cell?.setAccessibilityElement(false)
    }

    @available(*, unavailable)
    required init?(coder: NSCoder) { fatalError("unused") }

    override func hitTest(_ point: NSPoint) -> NSView? { nil }

    override func viewDidChangeEffectiveAppearance() {
        super.viewDidChangeEffectiveAppearance()
        updateImage()
    }

    override func setFrameSize(_ newSize: NSSize) {
        let changed = newSize != frame.size
        super.setFrameSize(newSize)
        if changed { updateImage() }
    }

    /// The mark, filling the view, in the title bar's fills for the view's appearance
    /// (`AppIconMark.titleBarFills`): the icon's own on a dark title bar, and deeper
    /// tints of the same hues on a light one.
    private func updateImage() {
        let size = bounds.size
        guard size.width > 0, size.height > 0 else {
            image = nil
            return
        }
        let dark = effectiveAppearance.bestMatch(from: [.aqua, .darkAqua]) == .darkAqua
        let colors = AppIconMark.titleBarFills(dark: dark).compactMap(AppIconMark.rgb).map {
            CGColor(srgbRed: $0.red, green: $0.green, blue: $0.blue, alpha: 1)
        }
        let paths = Self.paths, ink = AppIconMark.ink
        // Flipped, as the master's y runs down.
        image = NSImage(size: size, flipped: true) { rect in
            guard let context = NSGraphicsContext.current?.cgContext else { return false }
            let scale = min(rect.width / ink.width, rect.height / ink.height)
            context.scaleBy(x: scale, y: scale)
            context.translateBy(x: -ink.minX, y: -ink.minY)
            for (path, color) in zip(paths, colors) {
                context.addPath(path)
                context.setFillColor(color)
                context.fillPath()
            }
            return true
        }
    }
}
