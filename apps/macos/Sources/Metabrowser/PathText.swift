import AppKit
import ShellCore
import SwiftUI

/// A path value keeps its filename visible without making the pane wider. AppKit keeps
/// the complete visible string for selection, Edit > Copy, the help tag, and accessibility.
/// Invisible characters use the same safe display as Doctor's copied context.
struct PathText: NSViewRepresentable {
    let path: String
    var font: NSFont = .systemFont(ofSize: NSFont.systemFontSize)

    func makeNSView(context: Context) -> NSTextField {
        let field = NSTextField(labelWithString: "")
        field.isSelectable = true
        field.lineBreakMode = .byTruncatingMiddle
        field.maximumNumberOfLines = 1
        field.cell?.usesSingleLineMode = true
        field.setContentCompressionResistancePriority(.defaultLow, for: .horizontal)
        field.setContentHuggingPriority(.defaultLow, for: .horizontal)
        updateNSView(field, context: context)
        return field
    }

    func updateNSView(_ field: NSTextField, context: Context) {
        let shown = DoctorRun.display(path)
        if field.stringValue != shown { field.stringValue = shown }
        field.font = font
        field.toolTip = shown
        field.setAccessibilityValue(shown)
    }

    func sizeThatFits(_ proposal: ProposedViewSize, nsView field: NSTextField, context: Context) -> CGSize? {
        CGSize(width: proposal.width ?? 0, height: field.intrinsicContentSize.height)
    }

    /// Formats a file URL path for display without a trailing slash (except `/`).
    static func displayPath(_ url: URL) -> String {
        let path = url.path(percentEncoded: false)
        return path.count > 1 && path.hasSuffix("/") ? String(path.dropLast()) : path
    }
}

extension NSTextField {
    /// Single-line informational AppKit label that stays mouse-selectable for copying
    /// (`docs/design-system.md`, "Text Selection").
    static func selectableLabel(_ string: String = "") -> NSTextField {
        let field = NSTextField(labelWithString: string)
        field.isSelectable = true
        return field
    }

    /// Wrapping informational AppKit label that stays mouse-selectable for copying
    /// (`docs/design-system.md`, "Text Selection").
    static func selectableWrappingLabel(_ string: String = "") -> NSTextField {
        let field = NSTextField(wrappingLabelWithString: string)
        field.isSelectable = true
        return field
    }
}
