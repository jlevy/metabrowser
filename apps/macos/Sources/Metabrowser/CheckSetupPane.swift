import AppKit
import ShellCore
import SwiftUI

/// The last `metab --doctor --json` run and the selection captured for it. Changing
/// Setup during a run never relabels an older result with another executable.
@Observable final class CheckSetupModel {
    var header: [String] = []
    var setup: RuntimeSetup?
    var launchSpec: LaunchSpec?
    var isRunning = false
    var answer: DoctorAnswer?
    var hasRuntime: Bool { setup != nil }
    var doctorReport: DoctorReport? {
        if case .report(let report) = answer { return report }
        return nil
    }
    var showsRawReport = false
    private var run: Task<Void, Never>?
    private var generation = 0

    /// Runtime withholding invalidates the result synchronously, including while a
    /// choice is already validating and therefore owns the next runtime decision.
    func withholdUnless(_ eligible: RuntimeSetup?, app: AppIdentity) {
        guard setup != eligible else { return }
        invalidate(app: app, setup: eligible)
    }

    private func invalidate(app: AppIdentity, setup: RuntimeSetup? = nil) {
        generation += 1
        run?.cancel()
        run = nil
        isRunning = false
        answer = nil
        self.setup = setup
        launchSpec = nil
        header = DoctorRun.header(app: app, setup: setup)
    }

    /// Eligibility is checked both before spawning and after the await. A cancelled
    /// command's late answer cannot replace a newer run, even for the same runtime.
    func refresh(
        app: AppIdentity, inherited: [String: String], appBundle: String,
        eligible: @escaping () -> RuntimeSetup?,
        execute: @escaping (LaunchSpec, Duration) async -> CommandResult = CommandRunner.live
    ) {
        let setup = eligible()
        let command = setup.map { DoctorRun.spec(setup: $0, inherited: inherited, appBundle: appBundle) }
        if self.setup != setup || launchSpec != command { invalidate(app: app) }
        header = DoctorRun.header(app: app, setup: setup)
        self.setup = setup
        launchSpec = command
        guard run == nil, let command else { return }
        isRunning = true
        generation += 1
        let current = generation
        run = Task { [weak self] in
            guard let self, !Task.isCancelled, generation == current else { return }
            let before = eligible()
            guard before == setup else {
                invalidate(app: app, setup: before)
                return
            }
            guard !Task.isCancelled, generation == current else { return }
            let result = await execute(command, DoctorRun.timeout)
            guard !Task.isCancelled, generation == current else { return }
            let after = eligible()
            guard after == setup else {
                invalidate(app: app, setup: after)
                return
            }
            // The eligibility check can itself withhold the runtime and cancel us.
            guard !Task.isCancelled, generation == current else { return }
            answer = DoctorRun.answer(result)
            if case .unreadable(let reason, _) = answer {
                AppLog.app.error("metab doctor --json \(reason, privacy: .public)")
            }
            isRunning = false
            run = nil
        }
    }

    /// The complete selectable report, including the invocation and safe launch context.
    var text: String? {
        let context = launchSpec.map { DoctorRun.context(spec: $0) } ?? []
        return answer.map { DoctorRun.text(header: header + context, answer: $0) }
    }
}

struct CheckSetupActions {
    var refresh: () -> Void
}

/// Structured doctor checks, with a selectable raw report for copying or inspecting a
/// failed command's output. Both presentations use the same `DoctorAnswer`.
struct CheckSetupView: View {
    let model: CheckSetupModel
    let runtime: RuntimeModel
    let actions: CheckSetupActions
    let openSetup: () -> Void

    var body: some View {
        VStack(alignment: .leading, spacing: 12) {
            let textReport = usesTextReport ? reportText : nil
            let command = commandToCopy
            if let text = textReport {
                // The report already includes the selected runtime and invocation. One
                // scroller gives its text the whole body, even in a short window.
                ReportTextView(text: text).reportBorder()
            } else {
                ScrollView(.vertical) {
                    VStack(alignment: .leading, spacing: 12) {
                        Text("Check Setup runs metab doctor --json to inspect this app's runtime, tools, and configuration.")
                            .fixedSize(horizontal: false, vertical: true)
                        invocation(command: command)
                        verdict
                        if case .report(let report) = model.answer {
                            if !report.rows.isEmpty {
                                Divider().padding(.top, 4)
                            }
                            ForEach(Array(report.rows.enumerated()), id: \.offset) { index, row in
                                if index > 0 { Divider() }
                                DoctorCheckRow(row: row)
                            }
                        }
                    }
                    .padding(10)
                    .frame(maxWidth: .infinity, alignment: .leading)
                }
                .accessibilityLabel("Setup checks")
                .reportBorder()
            }
            HStack {
                // It rereads Setup too, so a runtime chosen since the last run is checked.
                NativePushButton(title: "Run Doctor Again", action: actions.refresh).disabled(model.isRunning)
                NativePushButton(title: "Copy Report") {
                    if let text = reportText { Self.copy(text) }
                }
                .disabled(reportText == nil || model.isRunning)
                if case .report = model.answer {
                    NativePushButton(
                        title: model.showsRawReport ? "Show Checks" : "Raw Report",
                        sizingTitles: ["Show Checks", "Raw Report"]
                    ) {
                        model.showsRawReport.toggle()
                    }
                }
                if model.isRunning { ProgressView().controlSize(.small) }
                Spacer()
                ExternalLink("Setup Help", destination: ProjectLinks.setupHelp, font: SettingsTypography.bodyNSFont)
            }
            HStack {
                NativePushButton(title: "Open CLI Setup", action: openSetup)
                if let command {
                    NativePushButton(title: "Copy Command") { Self.copy(command) }
                }
            }
            Text(
                "Give the report and the failing operation to an agent. Review it before sharing: "
                    + "it may contain local paths, account names, or private diagnostic output."
            )
            .font(SettingsTypography.body).foregroundStyle(.secondary)
            .fixedSize(horizontal: false, vertical: true)
        }
        .textSelection(.enabled)
        .padding(20)
        .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .topLeading)
    }

    private var usesTextReport: Bool {
        if !model.hasRuntime || model.showsRawReport { return true }
        if case .unreadable = model.answer { return true }
        return false
    }

    /// A recovery report uses discovery already in memory. It never invents a selected
    /// executable or runs an old candidate merely to produce something to copy.
    var reportText: String? {
        if model.hasRuntime { return model.text }
        var lines = model.header + [
            "Selected metab: none; no executable path or version is selected.",
            "Doctor: not run (no usable metab is selected).",
        ]
        if runtime.tried.isEmpty {
            lines.append("No runtime discovery outcomes are available yet.")
        } else {
            lines += ["Places looked:", CLISetupView.placesLooked(runtime.tried)]
        }
        if let notice = runtime.notice { lines.append("Runtime notice: \(DoctorRun.display(notice))") }
        lines += ["Open CLI Setup to find or choose a usable metab, then run Doctor.", "Setup help: \(ProjectLinks.setupHelp.absoluteString)"]
        return lines.joined(separator: "\n") + "\n"
    }

    /// Both report modes use the same footer action and exact safe payload. Keeping
    /// one Copy Command declaration makes duplicate controls impossible during a run.
    var commandToCopy: String? {
        guard model.hasRuntime, let spec = model.launchSpec else { return nil }
        return DoctorRun.copyableCommand(spec: spec)
    }

    @ViewBuilder private func invocation(command: String?) -> some View {
        if let setup = model.setup {
            VStack(alignment: .leading, spacing: 4) {
                Text("Selected CLI: metab \(setup.runtime.version)").font(SettingsTypography.body).bold()
                PathText(path: setup.runtime.executable, font: SettingsTypography.monospacedNSFont)
            }
        }
        if model.launchSpec != nil {
            if let command {
                Text(command)
                    .font(SettingsTypography.monospaced)
                    .fixedSize(horizontal: false, vertical: true)
                    .frame(maxWidth: .infinity, alignment: .leading)
            } else {
                Text("This path contains invisible characters; rerun from the original launch environment.")
                    .font(SettingsTypography.body).foregroundStyle(.secondary)
            }
            Text("Uses the app's tool paths and environment; a terminal rerun may use different settings.")
                .font(SettingsTypography.body).foregroundStyle(.secondary)
                .fixedSize(horizontal: false, vertical: true)
        }
    }

    @ViewBuilder private var verdict: some View {
        if !model.hasRuntime {
            Label("No usable metab is selected; Doctor has not run.", systemImage: "info.circle")
                .fixedSize(horizontal: false, vertical: true)
            NativePushButton(title: "Open CLI Setup", action: openSetup)
        } else if model.isRunning {
            Text("Running metab doctor…").foregroundStyle(.secondary)
        } else {
            switch model.answer {
            case .none:
                Text("Run Doctor to check the selected CLI.").foregroundStyle(.secondary)
            case .unreadable(let reason, _):
                Label {
                    Text("Doctor could not produce a readable report: \(reason).")
                } icon: {
                    Image(systemName: "xmark.octagon.fill").foregroundStyle(.red)
                }
                .font(SettingsTypography.heading)
                .fixedSize(horizontal: false, vertical: true)
            case .report(let report):
                let state: DoctorReport.State = report.ok ? .ok : .problem
                VStack(alignment: .leading, spacing: 4) {
                    Label {
                        Text(report.ok ? "Doctor found no blocking setup problems." : "Doctor found setup problems.")
                    } icon: {
                        state.image.foregroundStyle(state.color)
                    }
                    .font(SettingsTypography.heading)
                    if let attention = Self.attention(report) {
                        Text(attention).foregroundStyle(.secondary).fixedSize(horizontal: false, vertical: true)
                    }
                    if !report.hasChecks {
                        Label {
                            Text(DoctorRun.noChecks).foregroundStyle(.secondary)
                        } icon: {
                            Image(systemName: "exclamationmark.triangle.fill").foregroundStyle(.orange)
                        }
                        .fixedSize(horizontal: false, vertical: true)
                    }
                }
            }
        }
    }

    static func attention(_ report: DoctorReport) -> String? {
        let rows = report.attentionRows
        guard !rows.isEmpty else { return nil }
        return "Needs a look: " + rows.map { "\($0.title) (\($0.state.label))" }.joined(separator: ", ") + "."
    }

    static func copy(_ text: String) {
        NSPasteboard.general.clearContents()
        NSPasteboard.general.setString(text, forType: .string)
    }
}

/// Explanations wrap in their own vertical space; path values keep one selectable line.
/// Status always has a word as well as its native semantic color.
struct DoctorCheckRow: View {
    let row: DoctorReport.Row

    var body: some View {
        VStack(alignment: .leading, spacing: 6) {
            HStack(alignment: .firstTextBaseline) {
                Text(row.title).bold()
                Spacer()
                Label {
                    Text(row.state.label).foregroundStyle(.secondary)
                } icon: {
                    row.state.image.foregroundStyle(row.state.color)
                }
            }
            Text(row.summary)
                .fixedSize(horizontal: false, vertical: true)
            if row.id == "github", row.state == .warning {
                Text(
                    "Local folders and Git history work fine without gh. Install and sign in to gh only for GitHub pull requests, issues, private repositories, and cloud mirrors."
                )
                .font(SettingsTypography.body).foregroundStyle(.secondary)
                .fixedSize(horizontal: false, vertical: true)
            }
            ForEach(Array(row.details.enumerated()), id: \.offset) { _, detail in
                if Self.isPath(detail) {
                    HStack(alignment: .firstTextBaseline, spacing: 6) {
                        Text("\(detail.name):").font(SettingsTypography.body).foregroundStyle(.secondary)
                        PathText(path: detail.value, font: SettingsTypography.bodyNSFont)
                    }
                } else {
                    Text("\(detail.name): \(detail.value)")
                        .font(SettingsTypography.body).foregroundStyle(.secondary)
                        .fixedSize(horizontal: false, vertical: true)
                }
            }
            if let remedy = row.remedy {
                Text(remedy.text).font(SettingsTypography.body)
                    .fixedSize(horizontal: false, vertical: true)
                if let command = remedy.command {
                    HStack(alignment: .top) {
                        Text(command).font(SettingsTypography.monospaced)
                            .fixedSize(horizontal: false, vertical: true)
                        Spacer()
                        NativePushButton(title: "Copy Fix") { CheckSetupView.copy(command) }
                    }
                }
                if let url = remedy.url { ExternalLink("Open Help", destination: url) }
            }
        }
        .textSelection(.enabled)
        .frame(maxWidth: .infinity, alignment: .leading)
        .accessibilityElement(children: .contain)
    }

    /// The doctor's named path fields, excluding its unavailable-value explanations.
    static func isPath(_ detail: DoctorReport.Detail) -> Bool {
        ["executable", "directory", "original directory", "active directory"].contains(detail.name)
            && (detail.value.hasPrefix("/") || detail.value.hasPrefix("~/"))
    }
}

private extension DoctorReport.State {
    var color: Color {
        switch self {
        case .ok: .green
        case .info: .secondary
        case .warning: .orange
        case .problem: .red
        case .other: .secondary
        }
    }

    var image: Image {
        switch self {
        case .ok: Image(systemName: "checkmark.circle.fill")
        case .info: Image(systemName: "info.circle")
        case .warning: Image(systemName: "exclamationmark.triangle.fill")
        case .problem: Image(systemName: "xmark.octagon.fill")
        case .other: Image(systemName: "questionmark.circle")
        }
    }
}

extension View {
    fileprivate func reportBorder() -> some View {
        clipShape(RoundedRectangle(cornerRadius: 6))
            .overlay(RoundedRectangle(cornerRadius: 6).strokeBorder(Color(nsColor: .separatorColor)))
    }
}

/// The report as one block of monospaced text in a read-only, selectable `NSTextView`: it
/// wraps at the pane's width and scrolls, a line that wraps continues under its own
/// indent, and a selection copies as plain text. An `https` address in it is a link.
struct ReportTextView: NSViewRepresentable {
    let text: String

    static let font = SettingsTypography.monospacedNSFont

    func makeNSView(context: Context) -> NSScrollView {
        let scroll = NSTextView.scrollableTextView()
        scroll.hasVerticalScroller = true
        scroll.autohidesScrollers = true
        scroll.borderType = .noBorder
        guard let view = scroll.documentView as? NSTextView else { return scroll }
        view.isEditable = false
        view.isSelectable = true
        // Plain text: a copy is the text alone, as a bug report wants it.
        view.isRichText = false
        view.textContainerInset = NSSize(width: 6, height: 8)
        view.backgroundColor = .textBackgroundColor
        view.setAccessibilityLabel("Setup report")
        view.textStorage?.setAttributedString(Self.styled(text))
        return scroll
    }

    /// A report the same as the one shown is left alone, selection and scroll included. A
    /// new one replaces it where the old one was scrolled to, and a selection stays on the
    /// same text, where it is still in the report: a rerun usually changes only a value or
    /// two, such as free space, and a reader copying a part should not lose it.
    func updateNSView(_ scroll: NSScrollView, context: Context) {
        guard let view = scroll.documentView as? NSTextView, view.string != text else { return }
        // Worked out before the text changes: `string` is the text storage's own, which
        // changes with it.
        let kept = Self.moved(view.selectedRange(), from: view.string as NSString, to: text as NSString)
        view.textStorage?.setAttributedString(Self.styled(text))
        // Laid out at once: TextKit 2 otherwise lays the new text out a moment later from an
        // estimate and moves the scroll (measured: 120 pt down became 94).
        if let layout = view.textLayoutManager { layout.ensureLayout(for: layout.documentRange) }
        if let kept { view.setSelectedRange(kept) }
    }

    /// Where `selected` in `old` is in `new`. A selection within the text the two share at
    /// the start, or at the end, keeps its characters there, so a short one such as `ok`
    /// stays on its own check when a line above it changes; one the change runs through
    /// goes to the occurrence of its text nearest where it was, or nowhere if it is gone.
    static func moved(_ selected: NSRange, from old: NSString, to new: NSString) -> NSRange? {
        guard selected.length > 0, NSMaxRange(selected) <= old.length else { return nil }
        let shorter = min(old.length, new.length)
        var prefix = 0
        while prefix < shorter, old.character(at: prefix) == new.character(at: prefix) { prefix += 1 }
        var suffix = 0
        while suffix < shorter - prefix,
            old.character(at: old.length - 1 - suffix) == new.character(at: new.length - 1 - suffix)
        {
            suffix += 1
        }
        if NSMaxRange(selected) <= prefix { return selected }
        if selected.location >= old.length - suffix {
            return NSRange(location: selected.location + new.length - old.length, length: selected.length)
        }
        return range(of: old.substring(with: selected), in: new, near: selected.location)
    }

    /// Where `part` is in `text`, the occurrence nearest `location`, or nil if it is gone.
    static func range(of part: String, in text: NSString, near location: Int) -> NSRange? {
        var nearest: NSRange?
        var search = NSRange(location: 0, length: text.length)
        while true {
            let found = text.range(of: part, options: [], range: search)
            guard found.location != NSNotFound else { break }
            if nearest.map({ abs($0.location - location) > abs(found.location - location) }) ?? true {
                nearest = found
            }
            let next = found.location + 1
            guard next < text.length else { break }
            search = NSRange(location: next, length: text.length - next)
        }
        return nearest
    }

    /// `text` in the report's font and the text color, each line indented under itself
    /// where it wraps, and each `https` address a link.
    static func styled(_ text: String) -> NSAttributedString {
        let styled = NSMutableAttributedString(
            string: text, attributes: [.font: font, .foregroundColor: NSColor.textColor])
        let space = (" " as NSString).size(withAttributes: [.font: font]).width
        let whole = text as NSString
        var start = 0
        while start < whole.length {
            let line = whole.lineRange(for: NSRange(location: start, length: 0))
            let leading = whole.substring(with: line).prefix(while: { $0 == " " }).count
            let paragraph = NSMutableParagraphStyle()
            paragraph.headIndent = CGFloat(leading + 4) * space
            paragraph.lineBreakMode = .byWordWrapping
            styled.addAttribute(.paragraphStyle, value: paragraph, range: line)
            start = NSMaxRange(line)
        }
        if let links = try? NSDataDetector(types: NSTextCheckingResult.CheckingType.link.rawValue) {
            for match in links.matches(in: text, range: NSRange(location: 0, length: whole.length)) {
                guard let url = match.url, url.scheme == "https" else { continue }
                styled.addAttribute(.link, value: url, range: match.range)
            }
        }
        return styled
    }
}
