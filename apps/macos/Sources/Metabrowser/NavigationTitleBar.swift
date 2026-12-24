import AppKit
import ShellCore

/// Owns the leading row's width so the chooser and address can shrink together.
final class NavigationTitleBar: NSView {
    let chooser: TitleBarTitleView
    let back = NavigationArrow(.back)
    let forward = NavigationArrow(.forward)
    let copy = NSButton()
    /// The mark beside the title. AppKit moves both views into a companion window in
    /// fullscreen, where querying the window's title-bar accessories raises an exception.
    private let trailingView: NSView
    let openInBrowser = NSButton()
    private let address = NSTextField(labelWithString: "")
    private let field = NSBox()
    private let linkIcon = NSImage(systemSymbolName: "link", accessibilityDescription: nil)
    private let copiedIcon = NSImage(systemSymbolName: "checkmark", accessibilityDescription: nil)
    private let backHint = NavigationKeycap("[")
    private let forwardHint = NavigationKeycap("]")
    private var currentURL: URL?
    private var hintsVisible = false
    private var copyFeedback: Task<Void, Never>?
    var usesSystemFont = false {
        didSet {
            guard usesSystemFont != oldValue else { return }
            chooser.usesSystemFont = usesSystemFont
            address.font = addressFont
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
        field.boxType = .custom
        field.cornerRadius = 6
        field.borderWidth = 0.5
        field.borderColor = .separatorColor
        field.fillColor = .quaternarySystemFill
        field.setAccessibilityElement(false)

        copy.image = linkIcon
        copy.imagePosition = .imageOnly
        copy.toolTip = "Internal Metabrowser server URL · Click to copy"
        copy.setAccessibilityLabel("Copy internal Metabrowser server URL")
        openInBrowser.image = NSImage(systemSymbolName: "arrow.up.right", accessibilityDescription: nil)
        openInBrowser.imagePosition = .imageOnly
        openInBrowser.toolTip = "Open in default browser"
        openInBrowser.setAccessibilityLabel("Open in default browser")
        for button in [copy, openInBrowser] {
            button.setButtonType(.momentaryChange)
            button.bezelStyle = .accessoryBarAction
            button.isBordered = false
        }

        address.setAccessibilityLabel("Internal Metabrowser server URL")
        address.textColor = .secondaryLabelColor
        address.font = addressFont
        address.lineBreakMode = .byTruncatingMiddle
        address.usesSingleLineMode = true
        address.maximumNumberOfLines = 1
        for view in [chooser, back, forward, field, copy, openInBrowser, address, backHint, forwardHint] {
            addSubview(view)
        }
        update(FolderNavigationState(url: nil, back: false, forward: false))
    }

    @available(*, unavailable)
    required init?(coder: NSCoder) { fatalError("unused") }

    func arrow(_ direction: HistoryDirection) -> NavigationArrow { direction == .back ? back : forward }

    override func viewDidMoveToWindow() {
        super.viewDidMoveToWindow()
        refit()
    }

    func refit() {
        guard let window else { return }
        let own = convert(bounds, to: nil)
        let zoom = window.standardWindowButton(.zoomButton).map { $0.convert($0.bounds, to: nil) }
        let isRTL = userInterfaceLayoutDirection == .rightToLeft
        let leading: CGFloat
        if isRTL {
            leading = window.frame.width - min(own.maxX, zoom?.minX ?? own.maxX)
        } else {
            leading = max(own.minX, zoom?.maxX ?? 0)
        }
        let trailing = trailingView.frame.width
        // The gap after the field serves as a window drag target beside the project mark.
        let width = floor(max(0, window.frame.width - leading - trailing - 30))
        if abs(width - frame.width) >= 1 { setFrameSize(NSSize(width: width, height: frame.height)) }
        needsLayout = true
    }

    override func layout() {
        super.layout()
        let controlHeight: CGFloat = 22
        let chooserHeight: CGFloat = 28
        // AppKit gives both title-bar accessories the full title-bar height.
        let controlY = bounds.midY - controlHeight / 2
        let arrowWidth: CGFloat = 27
        let controlGap: CGFloat = 5
        let iconWidth: CGFloat = 23
        let iconGap: CGFloat = 4
        let addressInset = 1 + 2 * (iconWidth + iconGap)
        let addressTrailingInset: CGFloat = 3
        let fieldMinimumWidth = addressInset + 65 + addressTrailingInset
        let chooserWidth = max(0, min(
            174, 126 + (bounds.width - 310) * 0.21,
            bounds.width - 2 * arrowWidth - 3 * controlGap - fieldMinimumWidth))
        let rtl = userInterfaceLayoutDirection == .rightToLeft
        func position(_ view: NSView, at x: CGFloat, y: CGFloat, width: CGFloat, height: CGFloat) {
            view.frame = NSRect(x: rtl ? bounds.width - x - width : x, y: y, width: width, height: height)
        }
        position(chooser, at: 0, y: bounds.midY - chooserHeight / 2, width: chooserWidth, height: chooserHeight)
        let backX = chooserWidth + controlGap
        let forwardX = backX + arrowWidth + controlGap
        position(back, at: backX, y: controlY, width: arrowWidth, height: controlHeight)
        position(forward, at: forwardX, y: controlY, width: arrowWidth, height: controlHeight)
        let fieldX = forwardX + arrowWidth + controlGap
        let fieldWidth = max(0, bounds.width - fieldX)
        position(field, at: fieldX, y: controlY, width: fieldWidth, height: controlHeight)
        position(copy, at: fieldX + 1, y: controlY, width: iconWidth, height: controlHeight)
        position(openInBrowser, at: fieldX + 1 + iconWidth + iconGap, y: controlY,
                 width: iconWidth, height: controlHeight)
        let textHeight = min(controlHeight, ceil(address.cell?.cellSize.height ?? controlHeight))
        position(
            address, at: fieldX + addressInset, y: bounds.midY - textHeight / 2,
            width: max(0, fieldWidth - addressInset - addressTrailingInset), height: textHeight)
        let hintSize: CGFloat = 14
        let hintY = controlY - 3
        position(backHint, at: backX + arrowWidth - hintSize, y: hintY, width: hintSize, height: hintSize)
        position(forwardHint, at: forwardX + arrowWidth - hintSize, y: hintY, width: hintSize, height: hintSize)
        updateAddressText()
    }

    func update(_ state: FolderNavigationState, interactive: Bool = true) {
        if currentURL?.absoluteString != state.url?.absoluteString {
            resetTransientUI(clearHints: false)
            currentURL = state.url
        }
        back.isEnabled = interactive && state.back
        forward.isEnabled = interactive && state.forward
        copy.isEnabled = interactive && currentURL != nil
        openInBrowser.isEnabled = copy.isEnabled
        updateAddressText()
        showHints(hintsVisible)
    }

    func resetTransientUI(clearHints: Bool = true) {
        copyFeedback?.cancel()
        copyFeedback = nil
        copy.image = linkIcon
        back.cancelPulse()
        forward.cancelPulse()
        if clearHints { showHints(false) }
    }

    func pulse(_ direction: HistoryDirection) {
        arrow(direction).pulse()
    }

    func showHints(_ visible: Bool) {
        hintsVisible = visible
        backHint.isHidden = !visible || !back.isEnabled
        forwardHint.isHidden = !visible || !forward.isEnabled
    }

    func showCopied() {
        copyFeedback?.cancel()
        copy.image = copiedIcon
        NSAccessibility.post(
            element: NSApplication.shared, notification: .announcementRequested,
            userInfo: [.announcement: "URL copied", .priority: NSAccessibilityPriorityLevel.medium.rawValue])
        copyFeedback = Task { [weak self] in
            try? await Task.sleep(for: .milliseconds(1200))
            guard !Task.isCancelled, let self else { return }
            copy.image = linkIcon
            copyFeedback = nil
        }
    }

    private func updateAddressText() {
        guard let url = currentURL else {
            address.stringValue = ""
            address.toolTip = nil
            address.setAccessibilityHelp(nil)
            return
        }
        let full = url.absoluteString
        let width = (full as NSString).size(withAttributes: [.font: addressFont]).width
        let available = address.cell?.titleRect(forBounds: address.bounds).width ?? address.bounds.width
        let fits = width <= available
        address.stringValue = fits ? full : compactPath(of: url)
        address.toolTip = fits ? nil : full
        address.setAccessibilityHelp(fits ? nil : full)
    }

    private func compactPath(of url: URL) -> String {
        guard let parts = URLComponents(url: url, resolvingAgainstBaseURL: false) else {
            return url.absoluteString
        }
        let path = parts.percentEncodedPath.isEmpty ? "/" : parts.percentEncodedPath
        return path + (parts.percentEncodedQuery.map { "?" + $0 } ?? "")
            + (parts.percentEncodedFragment.map { "#" + $0 } ?? "")
    }

    func ownsFocus(in hostWindow: NSWindow) -> Bool {
        if hostWindow.firstResponder === hostWindow { return true }
        guard let view = hostWindow.firstResponder as? NSView, !(view is NSTextView) else { return false }
        return view.isDescendant(of: self)
    }
}

final class NavigationArrow: NSButton {
    let direction: HistoryDirection
    var openHistory: (() -> Void)?
    var isHostWindowKey: (() -> Bool)?
    private var pulseTask: Task<Void, Never>?
    private(set) var isPulsing = false

    func pulse() {
        pulseTask?.cancel()
        isPulsing = true
        contentTintColor = .controlAccentColor
        highlight(true)
        pulseTask = Task { [weak self] in
            try? await Task.sleep(for: .milliseconds(140))
            guard !Task.isCancelled, let self else { return }
            self.isPulsing = false
            self.contentTintColor = nil
            self.highlight(false)
            self.pulseTask = nil
        }
    }

    func cancelPulse() {
        pulseTask?.cancel()
        pulseTask = nil
        isPulsing = false
        contentTintColor = nil
        highlight(false)
    }

    init(_ direction: HistoryDirection) {
        self.direction = direction
        super.init(frame: .zero)
        let isBack = direction == .back
        let title = isBack ? "Back" : "Forward"
        let key = isBack ? "[" : "]"
        image = isBack
            ? NSImage(systemSymbolName: "chevron.backward", accessibilityDescription: nil)
            : NSImage(systemSymbolName: "chevron.forward", accessibilityDescription: nil)
        imagePosition = .imageOnly
        bezelStyle = .accessoryBarAction
        setButtonType(.momentaryChange)
        toolTip = "\(title) (⌘\(key) or \(key)) · Hold for history"
        setAccessibilityLabel(title)
        setAccessibilityHelp(toolTip)
        setAccessibilityCustomActions([
            NSAccessibilityCustomAction(name: "Show Menu") { [weak self] in
                self?.accessibilityPerformShowMenu() ?? false
            }
        ])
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
        if isEnabled { openHistory?() }
    }

    override func mouseDown(with event: NSEvent) {
        guard isEnabled else { return }
        if event.modifierFlags.contains(.control) {
            openHistory?()
            return
        }
        window?.makeFirstResponder(self)
        highlight(true)
        defer { highlight(false) }
        let deadline = Date(timeIntervalSinceNow: 0.42)
        while isEnabled, isHostWindowKey?() ?? (window?.isKeyWindow == true) {
            guard let next = window?.nextEvent(
                matching: [.leftMouseDragged, .leftMouseUp], until: deadline, inMode: .eventTracking, dequeue: true)
            else {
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
