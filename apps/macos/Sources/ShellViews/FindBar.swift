import AppKit
import ShellCore

/// The find bar a window shows above its page (Edit > Find, mb-jkbp): a search field,
/// Previous and Next, a "Not Found" note, and Done, laid out as Safari's is. It only
/// reports what the reader does; the window runs each search through `PageFind`.
///
/// In the field, typing searches as it goes, Return finds the next match, Shift-Return
/// the previous one, and Escape closes the bar, as Done does.
@MainActor public final class FindBar: NSView, NSSearchFieldDelegate {
    public let field = NSSearchField()
    public let previousButton = ChromeButton()
    public let nextButton = ChromeButton()
    private let note = NSTextField(labelWithString: "")
    public let doneButton = ChromePushButton(title: "Done", target: nil, action: nil)

    /// The field's text changed: search for it from the current match.
    public var onSearch: ((String) -> Void)?
    /// Previous or Next, from the buttons or the field's Return.
    public var onStep: ((PageFind.Step) -> Void)?
    /// Done, or Escape in the field.
    public var onClose: (() -> Void)?

    public init() {
        super.init(frame: NSRect(x: 0, y: 0, width: 600, height: 34))
        field.placeholderString = "Find on Page"
        field.delegate = self
        field.sendsSearchStringImmediately = true
        field.setAccessibilityLabel("Find on Page")

        for (button, symbol, label, action) in [
            (previousButton, "chevron.left", "Previous", #selector(previousClicked(_:))),
            (nextButton, "chevron.right", "Next", #selector(nextClicked(_:))),
        ] {
            button.image = NSImage(systemSymbolName: symbol, accessibilityDescription: label)
            button.imagePosition = .imageOnly
            button.toolTip = label
            button.setAccessibilityLabel(label)
            button.minimumIntrinsicSize = NSSize(width: 24, height: NativeChromeStyle.titleBarControlHeight)
            button.target = self
            button.action = action
        }

        let steps = NSStackView(views: [previousButton, nextButton])
        steps.orientation = .horizontal
        steps.spacing = 2

        note.textColor = .secondaryLabelColor
        note.font = .systemFont(ofSize: NSFont.smallSystemFontSize)

        doneButton.target = self
        doneButton.action = #selector(doneClicked(_:))
        doneButton.bezelStyle = .rounded
        doneButton.controlSize = .small

        let row = NSStackView(views: [field, steps, note, NSView(), doneButton])
        row.orientation = .horizontal
        row.spacing = 8
        row.edgeInsets = NSEdgeInsets(top: 5, left: 10, bottom: 5, right: 10)
        row.translatesAutoresizingMaskIntoConstraints = false
        field.widthAnchor.constraint(equalToConstant: 260).isActive = true
        let separator = NSBox()
        separator.boxType = .separator
        separator.translatesAutoresizingMaskIntoConstraints = false
        addSubview(row)
        addSubview(separator)
        NSLayoutConstraint.activate([
            row.leadingAnchor.constraint(equalTo: leadingAnchor),
            row.trailingAnchor.constraint(equalTo: trailingAnchor),
            row.topAnchor.constraint(equalTo: topAnchor),
            row.bottomAnchor.constraint(equalTo: separator.topAnchor),
            separator.leadingAnchor.constraint(equalTo: leadingAnchor),
            separator.trailingAnchor.constraint(equalTo: trailingAnchor),
            separator.bottomAnchor.constraint(equalTo: bottomAnchor),
        ])
    }

    @available(*, unavailable)
    public required init?(coder: NSCoder) { fatalError("unused") }

    /// Say whether the last search found anything: nil clears the note.
    public func show(found: Bool?) {
        note.stringValue = found == false ? "Not Found" : ""
    }

    @objc private func previousClicked(_ sender: Any?) { onStep?(.previous) }

    @objc private func nextClicked(_ sender: Any?) { onStep?(.next) }

    @objc private func doneClicked(_ sender: Any?) { onClose?() }

    public func controlTextDidChange(_ notification: Notification) {
        onSearch?(field.stringValue)
    }

    public func control(_ control: NSControl, textView: NSTextView, doCommandBy selector: Selector) -> Bool {
        switch selector {
        case #selector(NSResponder.insertNewline(_:)):
            let shift = NSApp.currentEvent?.modifierFlags.contains(.shift) ?? false
            onStep?(shift ? .previous : .next)
            return true
        case #selector(NSResponder.cancelOperation(_:)):
            onClose?()
            return true
        default:
            return false
        }
    }
}
