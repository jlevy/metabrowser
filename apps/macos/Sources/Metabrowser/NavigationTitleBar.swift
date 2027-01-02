import AppKit
import ShellCore
import ShellViews

/// Owns the leading row's width so the chooser and right-aligned URL controls can shrink together.
final class NavigationTitleBar: NSView, NSViewToolTipOwner {
    static let copyToolTip = "Copy local URL"
    static let copiedToolTip = "Copied"
    static let openInBrowserToolTip = "Open in default browser"
    /// Compact maximum width for the unified right-aligned URL + arrow button so long URLs
    /// abbreviate cleanly while leaving generous draggable title-bar space in the center.
    static let maxURLButtonWidth: CGFloat = 260
    /// Fixed maximum slot width reserved for the repository chooser before Back/Forward.
    /// Keeping the slot width independent of the repository name's character count keeps
    /// Back and Forward stationary across folders while long names truncate with an
    /// ellipsis inside the slot and short names leave draggable title-bar space before Back.
    static let maxChooserSlotWidth: CGFloat = 160
    /// Minimum text width required to keep the local origin visible with middle truncation
    /// before falling back to the path-only form at very narrow window widths.
    private static let originVisibleMinimumTextWidth: CGFloat = 150
    private static let arrowWidth: CGFloat = 27
    private static let controlGap: CGFloat = 5
    /// Rounded-square copy-link button sized to `NativeChromeStyle.titleBarControlHeight`
    /// (`22 × 22 pt`), leaving `4 pt` horizontal hover padding around the `14 pt` `link`
    /// SF Symbol ink.
    private static let copyWidth: CGFloat = NativeChromeStyle.titleBarControlHeight
    /// Adjacent non-overlapping frame gap between `copy` and `openInBrowser`: combined with
    /// `copy`'s `4 pt` trailing margin, `NavigationURLButton.leadingPadding` (`2 pt`), and
    /// `NSTextFieldCell`'s `3 pt` leading inset, this gives `9 pt` link-to-URL ink spacing
    /// so the link icon reads as paired with the URL.
    private static let pairGap: CGFloat = 0

    private enum DisabledToolTipSlot: Int {
        case back = 1
        case forward = 2
        case copy = 3
        case openInBrowser = 4
    }

    let chooser: TitleBarTitleView
    let back = NavigationArrow(.back)
    let forward = NavigationArrow(.forward)
    let copy = NavigationIconButton()
    /// The mark beside the title. AppKit moves both views into a companion window in
    /// fullscreen, where querying the window's title-bar accessories raises an exception.
    private let trailingView: NSView
    let openInBrowser = NavigationURLButton()
    private let linkIcon = NSImage(systemSymbolName: "link", accessibilityDescription: nil)
    private let copiedIcon = NSImage(systemSymbolName: "checkmark", accessibilityDescription: nil)
    private let backHint = NavigationKeycap("[")
    private let forwardHint = NavigationKeycap("]")
    private var currentURL: URL?
    private var hintsVisible = false
    private var copyFeedback: Task<Void, Never>?
    private var disabledToolTipTags: [NSView.ToolTipTag: DisabledToolTipSlot] = [:]
    var usesSystemFont = false {
        didSet {
            guard usesSystemFont != oldValue else { return }
            chooser.usesSystemFont = usesSystemFont
            openInBrowser.addressFont = addressFont
            needsLayout = true
            updateAddressText()
        }
    }

    private var addressFont: NSFont {
        let size: CGFloat = 13
        return usesSystemFont ? .systemFont(ofSize: size) : NativeInterfaceFont.font(ofSize: size)
    }

    init(trailingView: NSView) {
        self.trailingView = trailingView
        chooser = TitleBarTitleView(trailingView: trailingView)
        super.init(frame: NSRect(x: 0, y: 0, width: 0, height: 32))
        chooser.sizesToTitle = false

        copy.image = linkIcon
        copy.toolTip = Self.copyToolTip
        copy.setAccessibilityLabel(Self.copyToolTip)
        copy.setAccessibilityHelp("Copies the current internal Metabrowser server URL")

        openInBrowser.addressFont = addressFont
        openInBrowser.toolTip = Self.openInBrowserToolTip
        openInBrowser.setAccessibilityLabel(Self.openInBrowserToolTip)
        openInBrowser.setAccessibilityHelp("Opens the current page in your default browser")

        for view in [chooser, back, forward, copy, openInBrowser, backHint, forwardHint] {
            addSubview(view)
        }
        update(FolderNavigationState(url: nil, back: false, forward: false))
    }

    @available(*, unavailable)
    required init?(coder: NSCoder) { fatalError("unused") }

    func arrow(_ direction: HistoryDirection) -> NavigationArrow { direction == .back ? back : forward }

    nonisolated private static let windowGeometryNotifications: [Notification.Name] = [
        NSWindow.didResizeNotification,
        NSWindow.didEndLiveResizeNotification,
        NSWindow.didChangeScreenNotification,
    ]

    private func removeWindowGeometryObservers() {
        let center = NotificationCenter.default
        for name in Self.windowGeometryNotifications {
            center.removeObserver(self, name: name, object: nil)
        }
    }

    override func viewWillMove(toWindow newWindow: NSWindow?) {
        super.viewWillMove(toWindow: newWindow)
        removeWindowGeometryObservers()
    }

    override func viewDidMoveToWindow() {
        super.viewDidMoveToWindow()
        if let window {
            let center = NotificationCenter.default
            for name in Self.windowGeometryNotifications {
                center.addObserver(
                    self, selector: #selector(hostWindowGeometryChanged(_:)), name: name, object: window)
            }
        }
        refit()
    }

    deinit {
        let center = NotificationCenter.default
        for name in Self.windowGeometryNotifications {
            center.removeObserver(self, name: name, object: nil)
        }
    }

    @objc private func hostWindowGeometryChanged(_ notification: Notification) {
        refit()
    }

    override func resize(withOldSuperviewSize oldSize: NSSize) {
        super.resize(withOldSuperviewSize: oldSize)
        refit()
    }

    private func trailingWidth(in window: NSWindow, isRTL: Bool) -> CGFloat {
        let base = trailingView.frame.width
        guard trailingView.window === window, !trailingView.frame.isEmpty else { return base }
        let markRect = trailingView.convert(trailingView.bounds, to: nil)
        let inset = isRTL ? markRect.minX : window.frame.width - markRect.maxX
        // Include the trailing margin only when AppKit has laid out `trailingView` near
        // the current window's trailing edge (ignoring stale positions while growing).
        guard inset >= 0, inset <= 32 else { return base }
        return max(base, base + inset)
    }

    private func maxFitWidth(in window: NSWindow) -> CGFloat {
        let own = convert(bounds, to: nil)
        let zoom = window.standardWindowButton(.zoomButton).map { $0.convert($0.bounds, to: nil) }
        let isRTL = userInterfaceLayoutDirection == .rightToLeft
        let leading: CGFloat
        if isRTL {
            leading = window.frame.width - min(own.maxX, zoom?.minX ?? own.maxX)
        } else {
            leading = max(own.minX, zoom?.maxX ?? 0)
        }
        let trailing = trailingWidth(in: window, isRTL: isRTL)
        // Keep a narrow margin beside the trailing mark; the open space between the
        // navigation arrows and the right-aligned URL pill serves as the main drag target.
        return floor(max(0, window.frame.width - leading - trailing - 10))
    }

    private var effectiveLayoutWidth: CGFloat {
        guard let window else { return bounds.width }
        let maxWidth = maxFitWidth(in: window)
        return maxWidth > 0 ? min(bounds.width, maxWidth) : bounds.width
    }

    func refit() {
        guard let window else { return }
        let width = maxFitWidth(in: window)
        if abs(width - frame.width) >= 1 { setFrameSize(NSSize(width: width, height: frame.height)) }
        needsLayout = true
    }

    override func hitTest(_ point: NSPoint) -> NSView? {
        let hit = super.hitTest(point)
        guard hit === self else { return hit }
        let local = convert(point, from: superview)
        return disabledToolTipText(at: local) != nil ? self : nil
    }

    override func layout() {
        super.layout()
        let controlHeight = NativeChromeStyle.titleBarControlHeight
        // AppKit gives both title-bar accessories the full title-bar height.
        let controlY = bounds.midY - controlHeight / 2
        let layoutWidth = effectiveLayoutWidth
        let metrics = horizontalMetrics(forWidth: layoutWidth)
        let rtl = userInterfaceLayoutDirection == .rightToLeft
        func position(_ view: NSView, at x: CGFloat, y: CGFloat, width: CGFloat, height: CGFloat) {
            view.frame = NSRect(x: rtl ? bounds.width - x - width : x, y: y, width: width, height: height)
        }
        // Size the chooser view tightly to its visible title + chevron (clamped to the
        // reserved slot) so empty space before Back stays outside `TitleBarTitleView`
        // (`mouseDownCanMoveWindow == false`) and acts as draggable title bar.
        let chooserWidth = chooser.preferredWidth(maxWidth: metrics.chooserSlotWidth)
        position(chooser, at: 0, y: controlY, width: chooserWidth, height: controlHeight)
        chooser.layoutSubtreeIfNeeded()
        let backX = metrics.chooserSlotWidth + Self.controlGap
        let forwardX = backX + Self.arrowWidth + Self.controlGap
        position(back, at: backX, y: controlY, width: Self.arrowWidth, height: controlHeight)
        position(forward, at: forwardX, y: controlY, width: Self.arrowWidth, height: controlHeight)

        let presentation = resolveAddressPresentation(availableForURL: metrics.availableForURL)
        let urlButtonWidth = min(metrics.availableForURL, min(Self.maxURLButtonWidth, presentation.preferredWidth))
        let openX = layoutWidth - urlButtonWidth
        let copyX = max(metrics.trailingFloor, openX - Self.pairGap - Self.copyWidth)
        position(copy, at: copyX, y: controlY, width: Self.copyWidth, height: controlHeight)
        position(openInBrowser, at: openX, y: controlY, width: urlButtonWidth, height: controlHeight)

        let hintSize: CGFloat = 14
        let hintY = controlY - 3
        position(backHint, at: backX + Self.arrowWidth - hintSize, y: hintY, width: hintSize, height: hintSize)
        position(forwardHint, at: forwardX + Self.arrowWidth - hintSize, y: hintY, width: hintSize, height: hintSize)
        applyAddressPresentation(presentation)
        openInBrowser.layoutSubtreeIfNeeded()
        refreshDisabledToolTips()
    }

    func update(_ state: FolderNavigationState, interactive: Bool = true) {
        if currentURL?.absoluteString != state.url?.absoluteString {
            resetTransientUI(clearHints: false)
            currentURL = state.url
            needsLayout = true
        }
        back.isEnabled = interactive && state.back
        forward.isEnabled = interactive && state.forward
        copy.isEnabled = interactive && currentURL != nil
        openInBrowser.isEnabled = copy.isEnabled
        updateAddressText()
        showHints(hintsVisible)
        refreshDisabledToolTips()
    }

    func resetTransientUI(clearHints: Bool = true) {
        copyFeedback?.cancel()
        copyFeedback = nil
        copy.image = linkIcon
        copy.toolTip = Self.copyToolTip
        if clearHints { showHints(false) }
    }

    func showHints(_ visible: Bool) {
        hintsVisible = visible
        backHint.isHidden = !visible || !back.isEnabled
        forwardHint.isHidden = !visible || !forward.isEnabled
    }

    func showCopied() {
        copyFeedback?.cancel()
        copy.image = copiedIcon
        copy.toolTip = Self.copiedToolTip
        NSAccessibility.post(
            element: NSApplication.shared, notification: .announcementRequested,
            userInfo: [.announcement: "URL copied", .priority: NSAccessibilityPriorityLevel.medium.rawValue])
        copyFeedback = Task { [weak self] in
            try? await Task.sleep(for: .milliseconds(1200))
            guard !Task.isCancelled, let self else { return }
            copy.image = linkIcon
            copy.toolTip = Self.copyToolTip
            copyFeedback = nil
        }
    }

    /// Registers pure AppKit tooltip rects on the bar for disabled navigation buttons,
    /// since AppKit suppresses `NSButton.toolTip` while `isEnabled == false`.
    private func refreshDisabledToolTips() {
        removeAllToolTips()
        disabledToolTipTags.removeAll(keepingCapacity: true)
        let slots: [(NSButton, DisabledToolTipSlot)] = [
            (back, .back),
            (forward, .forward),
            (copy, .copy),
            (openInBrowser, .openInBrowser),
        ]
        for (button, slot) in slots where !button.isEnabled && !button.frame.isEmpty {
            let tag = addToolTip(button.frame, owner: self, userData: nil)
            disabledToolTipTags[tag] = slot
        }
    }

    func view(
        _ view: NSView,
        stringForToolTip tag: NSView.ToolTipTag,
        point: NSPoint,
        userData data: UnsafeMutableRawPointer?
    ) -> String {
        disabledToolTipText(for: tag) ?? ""
    }

    func disabledToolTipText(for tag: NSView.ToolTipTag) -> String? {
        guard let slot = disabledToolTipTags[tag] else { return nil }
        return switch slot {
        case .back: NavigationArrow.toolTipText(for: .back, enabled: false)
        case .forward: NavigationArrow.toolTipText(for: .forward, enabled: false)
        case .copy: Self.copyToolTip
        case .openInBrowser: Self.openInBrowserToolTip
        }
    }

    func disabledToolTipText(at point: NSPoint) -> String? {
        let slots: [(NSButton, DisabledToolTipSlot)] = [
            (back, .back),
            (forward, .forward),
            (copy, .copy),
            (openInBrowser, .openInBrowser),
        ]
        for (button, slot) in slots where !button.isEnabled && button.frame.contains(point) {
            return switch slot {
            case .back: NavigationArrow.toolTipText(for: .back, enabled: false)
            case .forward: NavigationArrow.toolTipText(for: .forward, enabled: false)
            case .copy: Self.copyToolTip
            case .openInBrowser: Self.openInBrowserToolTip
            }
        }
        return nil
    }

    private struct AddressPresentation {
        let displayText: String
        let preferredWidth: CGFloat
        let fullURL: String?
        let fitsFull: Bool
    }

    private struct HorizontalMetrics {
        let chooserSlotWidth: CGFloat
        let trailingFloor: CGFloat
        let availableForURL: CGFloat
    }

    private func horizontalMetrics(forWidth totalWidth: CGFloat) -> HorizontalMetrics {
        let urlMinimumWidth = NavigationURLButton.chromeWidth + 65
        let trailingMinimumWidth = Self.copyWidth + Self.pairGap + urlMinimumWidth
        let chooserSlotWidth = floor(max(0, min(
            Self.maxChooserSlotWidth, 126 + (totalWidth - 310) * 0.21,
            totalWidth - 2 * Self.arrowWidth - 3 * Self.controlGap - trailingMinimumWidth)))
        let trailingFloor = chooserSlotWidth + 2 * Self.arrowWidth + 3 * Self.controlGap
        let availableForURL = max(0, totalWidth - trailingFloor - Self.copyWidth - Self.pairGap)
        return HorizontalMetrics(
            chooserSlotWidth: chooserSlotWidth, trailingFloor: trailingFloor, availableForURL: availableForURL)
    }

    private func availableURLWidthForCurrentBounds() -> CGFloat {
        horizontalMetrics(forWidth: effectiveLayoutWidth).availableForURL
    }

    private func resolveAddressPresentation(availableForURL: CGFloat) -> AddressPresentation {
        guard let url = currentURL else {
            return AddressPresentation(
                displayText: "",
                preferredWidth: openInBrowser.preferredWidth(for: ""),
                fullURL: nil,
                fitsFull: true)
        }
        let full = url.absoluteString
        let fullTextWidth = openInBrowser.measuredTextWidth(for: full)
        let maxButtonWidth = min(availableForURL, Self.maxURLButtonWidth)
        let maxTextWidth = max(0, maxButtonWidth - NavigationURLButton.chromeWidth)
        let fitsFull = fullTextWidth <= maxTextWidth
        let showFull = fitsFull || maxTextWidth >= Self.originVisibleMinimumTextWidth
        let displayText = showFull ? full : compactPath(of: url)
        return AddressPresentation(
            displayText: displayText,
            preferredWidth: openInBrowser.preferredWidth(for: displayText),
            fullURL: full,
            fitsFull: fitsFull)
    }

    private func applyAddressPresentation(_ presentation: AddressPresentation) {
        guard let full = presentation.fullURL else {
            openInBrowser.displayText = ""
            openInBrowser.toolTip = Self.openInBrowserToolTip
            openInBrowser.setAccessibilityLabel(Self.openInBrowserToolTip)
            openInBrowser.setAccessibilityHelp("Opens the current page in your default browser")
            return
        }
        openInBrowser.displayText = presentation.displayText
        openInBrowser.toolTip = presentation.fitsFull
            ? Self.openInBrowserToolTip
            : "\(Self.openInBrowserToolTip)\n\(full)"
        openInBrowser.setAccessibilityLabel("\(Self.openInBrowserToolTip): \(full)")
        openInBrowser.setAccessibilityHelp(presentation.fitsFull ? nil : full)
    }

    private func updateAddressText() {
        applyAddressPresentation(resolveAddressPresentation(availableForURL: availableURLWidthForCurrentBounds()))
    }

    private func compactPath(of url: URL) -> String {
        guard let parts = URLComponents(url: url, resolvingAgainstBaseURL: false) else {
            return url.absoluteString
        }
        let path = parts.percentEncodedPath.isEmpty ? "/" : parts.percentEncodedPath
        return path + (parts.percentEncodedQuery.map { "?" + $0 } ?? "")
            + (parts.percentEncodedFragment.map { "#" + $0 } ?? "")
    }

    /// Whether non-text window chrome owns focus (as opposed to an `NSText` / `NSTextView`
    /// field editor such as the Find bar), so window-level navigation shortcuts (`⌘←`,
    /// `⌘→`, `[`, `]`) remain active even when focus is outside the web view.
    func ownsFocus(in hostWindow: NSWindow) -> Bool {
        if hostWindow.firstResponder === hostWindow { return true }
        guard let view = hostWindow.firstResponder as? NSView else { return false }
        return !(view is NSText)
    }
}

final class NavigationArrow: ChromeButton {
    let direction: HistoryDirection
    var openHistory: (() -> Void)?
    var isHostWindowKey: (() -> Bool)?
    var nextTrackingEvent: ((Date) -> NSEvent?)?

    static func toolTipText(for direction: HistoryDirection, enabled: Bool) -> String {
        let isBack = direction == .back
        let title = isBack ? "Back" : "Forward"
        let arrow = isBack ? "←" : "→"
        let bracket = isBack ? "[" : "]"
        let base = "\(title) (⌘\(arrow) or ⌘\(bracket))"
        return enabled ? "\(base) · Hold for history" : base
    }

    override var isEnabled: Bool {
        didSet { updateToolTip() }
    }

    override func hitTest(_ point: NSPoint) -> NSView? {
        // Yield hit testing while disabled so `NavigationTitleBar`'s native `NSViewToolTipOwner`
        // rect shows the shortcut tooltip even when history cannot step in this direction.
        isEnabled ? super.hitTest(point) : nil
    }

    private func updateToolTip() {
        let tip = Self.toolTipText(for: direction, enabled: isEnabled)
        toolTip = tip
        setAccessibilityHelp(tip)
    }

    init(_ direction: HistoryDirection) {
        self.direction = direction
        super.init(frame: .zero)
        let isBack = direction == .back
        let title = isBack ? "Back" : "Forward"
        image = isBack
            ? NSImage(systemSymbolName: "chevron.backward", accessibilityDescription: nil)
            : NSImage(systemSymbolName: "chevron.forward", accessibilityDescription: nil)
        imagePosition = .imageOnly
        setAccessibilityLabel(title)
        updateToolTip()
        setAccessibilityCustomActions([
            NSAccessibilityCustomAction(name: "Show Menu") { [weak self] in
                self?.accessibilityPerformShowMenu() ?? false
            }
        ])
        syncChromeState(animated: false)
    }

    @available(*, unavailable)
    required init?(coder: NSCoder) { fatalError("unused") }

    override func isAccessibilitySelectorAllowed(_ selector: Selector) -> Bool {
        if selector == #selector(accessibilityPerformShowMenu) { return isEnabled }
        return super.isAccessibilitySelectorAllowed(selector)
    }

    override func accessibilityPerformShowMenu() -> Bool {
        guard isEnabled else { return false }
        let runLoop = CFRunLoopGetMain()
        CFRunLoopPerformBlock(runLoop, CFRunLoopMode.defaultMode.rawValue) { [weak self] in
            MainActor.assumeIsolated { self?.openHistory?() }
        }
        CFRunLoopWakeUp(runLoop)
        return true
    }

    override func rightMouseDown(with event: NSEvent) {
        guard isEnabled else { return }
        clearHover()
        openHistory?()
    }

    override func mouseDown(with event: NSEvent) {
        guard isEnabled else { return }
        if event.modifierFlags.contains(.control) {
            clearHover()
            openHistory?()
            return
        }
        highlight(true)
        defer {
            if isHighlighted { highlight(false) }
        }
        let deadline = Date(timeIntervalSinceNow: 0.42)
        while isEnabled, isHostWindowKey?() ?? (window?.isKeyWindow == true) {
            let next = if let nextTrackingEvent {
                nextTrackingEvent(deadline)
            } else {
                window?.nextEvent(
                    matching: [.leftMouseDragged, .leftMouseUp], until: deadline, inMode: .eventTracking, dequeue: true)
            }
            guard let next else {
                highlight(false)
                clearHover()
                openHistory?()
                return
            }
            let inside = bounds.contains(convert(next.locationInWindow, from: nil))
            if next.type == .leftMouseUp {
                if inside { sendAction(action, to: target) }
                return
            }
            if !inside { return }
        }
    }
}

private final class NavigationKeycap: NSTextField {
    init(_ key: String) {
        super.init(frame: .zero)
        stringValue = key
        isEditable = false
        isSelectable = false
        isBordered = false
        drawsBackground = false
        font = .systemFont(ofSize: 10, weight: .bold)
        alignment = .center
        wantsLayer = true
        layer?.cornerRadius = 3
        layer?.borderWidth = 1
        setAccessibilityElement(false)
        updateColors()
    }

    @available(*, unavailable)
    required init?(coder: NSCoder) { fatalError("unused") }

    override func hitTest(_ point: NSPoint) -> NSView? { nil }

    override func viewDidChangeEffectiveAppearance() {
        super.viewDidChangeEffectiveAppearance()
        updateColors()
    }

    private func updateColors() {
        let dark = effectiveAppearance.bestMatch(from: [.aqua, .darkAqua]) == .darkAqua
        textColor = dark ? .white : NSColor(white: 0.12, alpha: 1)
        layer?.backgroundColor = dark
            ? NSColor(srgbRed: 0.30, green: 0.26, blue: 0.12, alpha: 1).cgColor
            : NSColor(srgbRed: 0.99, green: 0.94, blue: 0.70, alpha: 1).cgColor
        layer?.borderColor = dark
            ? NSColor(srgbRed: 0.67, green: 0.57, blue: 0.24, alpha: 1).cgColor
            : NSColor(srgbRed: 0.77, green: 0.69, blue: 0.25, alpha: 1).cgColor
    }
}

/// Frameless title-bar icon button inheriting the shared `ChromeButton` rounded hover
/// plate, smooth transition, ink strengthening, and pointing-hand cursor.
final class NavigationIconButton: ChromeButton {
    init() {
        super.init(frame: .zero)
        imagePosition = .imageOnly
    }

    @available(*, unavailable)
    required init?(coder: NSCoder) { fatalError("unused") }

    override func hitTest(_ point: NSPoint) -> NSView? {
        // Yield hit testing while disabled so `NavigationTitleBar`'s native `NSViewToolTipOwner`
        // rect still displays the button's tooltip while the page is loading.
        isEnabled ? super.hitTest(point) : nil
    }
}

/// Unified right-aligned title-bar button showing the local server URL with a trailing
/// `arrow.up.right` glyph; hovering highlights the whole button as one click target to
/// open the page in the default browser via `ChromeButton`.
final class NavigationURLButton: ChromeButton {
    /// `NSTextFieldCell` adds `3 pt` of internal horizontal inset on each side (measured on
    /// macOS 26.5), and `arrow.up.right` at `11.5 pt` medium (`12 × 11 pt` image) has `2 pt`
    /// of sidebearing on each side. These constants yield `5 pt` symmetric hover margins on
    /// both ends and `5 pt` ink-to-ink spacing between the URL text and the trailing arrow.
    private static let leadingPadding: CGFloat = 2
    private static let arrowGap: CGFloat = 0
    private static let arrowWidth: CGFloat = 12
    private static let trailingPadding: CGFloat = 3
    private static let emptyWidth: CGFloat = NativeChromeStyle.titleBarControlHeight
    static let chromeWidth: CGFloat = leadingPadding + arrowGap + arrowWidth + trailingPadding

    let addressLabel = NSTextField(labelWithString: "")
    let arrowView = NSImageView()
    private let measureLabel: NSTextField = {
        let field = NSTextField(labelWithString: "")
        field.lineBreakMode = .byTruncatingMiddle
        field.usesSingleLineMode = true
        field.maximumNumberOfLines = 1
        return field
    }()

    var addressFont: NSFont = NativeInterfaceFont.font(ofSize: 13) {
        didSet {
            addressLabel.font = addressFont
            needsLayout = true
        }
    }

    var displayText: String {
        get { addressLabel.stringValue }
        set {
            addressLabel.stringValue = newValue
            needsLayout = true
        }
    }

    var availableTextWidth: CGFloat {
        max(0, bounds.width - Self.chromeWidth)
    }

    init() {
        super.init(frame: .zero)
        title = ""
        image = nil

        addressLabel.font = addressFont
        addressLabel.lineBreakMode = .byTruncatingMiddle
        addressLabel.usesSingleLineMode = true
        addressLabel.maximumNumberOfLines = 1
        addressLabel.setAccessibilityElement(false)
        addressLabel.cell?.setAccessibilityElement(false)

        arrowView.image = NSImage(systemSymbolName: "arrow.up.right", accessibilityDescription: nil)?
            .withSymbolConfiguration(.init(pointSize: 11.5, weight: .medium))
        arrowView.imageScaling = .scaleProportionallyDown
        arrowView.setAccessibilityElement(false)

        addSubview(addressLabel)
        addSubview(arrowView)
        syncChromeState(animated: false)
    }

    @available(*, unavailable)
    required init?(coder: NSCoder) { fatalError("unused") }

    func measuredTextWidth(for text: String) -> CGFloat {
        guard !text.isEmpty else { return 0 }
        measureLabel.font = addressFont
        measureLabel.stringValue = text
        return ceil(measureLabel.cell?.cellSize.width ?? 0)
    }

    func preferredWidth(for text: String) -> CGFloat {
        guard !text.isEmpty else { return Self.emptyWidth }
        return measuredTextWidth(for: text) + Self.chromeWidth
    }

    override func hitTest(_ point: NSPoint) -> NSView? {
        // Yield hit testing while disabled so `NavigationTitleBar`'s native `NSViewToolTipOwner`
        // rect still displays the button's tooltip while the page is loading.
        guard isEnabled else { return nil }
        return bounds.contains(convert(point, from: superview)) ? self : nil
    }

    override func layout() {
        super.layout()
        let rtl = userInterfaceLayoutDirection == .rightToLeft
        let hasText = !addressLabel.stringValue.isEmpty
        if !hasText {
            addressLabel.frame = .zero
            let arrowX = floor((bounds.width - Self.arrowWidth) / 2)
            arrowView.frame = NSRect(x: arrowX, y: floor((bounds.height - 14) / 2), width: Self.arrowWidth, height: 14)
            return
        }
        let textWidth = availableTextWidth
        let textHeight = min(bounds.height, ceil(addressLabel.cell?.cellSize.height ?? bounds.height))
        let textY = bounds.midY - textHeight / 2
        let arrowHeight: CGFloat = 14
        let arrowY = floor(bounds.midY - arrowHeight / 2)
        // Hug the trailing arrow so middle-truncated URLs never leave dead air before `↗`.
        addressLabel.alignment = rtl ? .left : .right
        if rtl {
            let arrowX = Self.trailingPadding
            arrowView.frame = NSRect(x: arrowX, y: arrowY, width: Self.arrowWidth, height: arrowHeight)
            addressLabel.frame = NSRect(
                x: arrowX + Self.arrowWidth + Self.arrowGap, y: textY,
                width: textWidth, height: textHeight)
        } else {
            let textX = Self.leadingPadding
            addressLabel.frame = NSRect(x: textX, y: textY, width: textWidth, height: textHeight)
            let arrowX = textX + textWidth + Self.arrowGap
            arrowView.frame = NSRect(x: arrowX, y: arrowY, width: Self.arrowWidth, height: arrowHeight)
        }
    }

    override func updateChromeAppearance(state: NativeChromeStyle.ControlState) {
        let ink = Self.inkColor(for: state)
        addressLabel.textColor = ink
        arrowView.contentTintColor = ink
    }
}
