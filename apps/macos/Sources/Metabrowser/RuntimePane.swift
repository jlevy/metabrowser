import AppKit
import ShellCore
import SwiftUI

/// What Settings > Setup shows: the `metab` in use, the tools handed to it, and what
/// discovery looked at. The Plugins pane reads `setup` too.
@Observable final class RuntimeModel {
    var setup: RuntimeSetup?
    var tried: [CandidateOutcome] = []
    var isSearching = false
    /// A file chosen with Choose metab… is being checked.
    var isChoosing = false
    /// A search found nothing, and the app is locating the directory to watch.
    var isPreparingGuide = false
    var notice: String?
    /// Discovery status, once a search found no usable metab.
    var guide: SetupGuide?
}

struct RuntimeActions {
    /// Refresh: runtime discovery again.
    var refresh: () -> Void
    var choose: () -> Void
    var openLogsFolder: () -> Void
}

/// Settings > Setup.
struct RuntimeView: View {
    let model: RuntimeModel
    let actions: RuntimeActions

    var body: some View {
        ScrollView(.vertical) {
            VStack(alignment: .leading, spacing: 14) {
                if let setup = model.setup {
                    found(setup)
                } else if let guide = model.guide {
                    SetupGuideView(guide: guide)
                } else {
                    activity(RuntimeActivity(
                        isSearching: model.isSearching, isChoosing: model.isChoosing,
                        isPreparingGuide: model.isPreparingGuide))
                }
                if let notice = model.notice {
                    Text(notice).foregroundStyle(.orange).textSelection(.enabled)
                        .fixedSize(horizontal: false, vertical: true)
                }
                HStack {
                    // Disabled while a search runs, which a press would only wait for.
                    Button("Refresh", action: actions.refresh).disabled(model.isSearching)
                    Button("Choose metab…", action: actions.choose)
                }
                // The pane is the one scroll owner, including long discovery results.
                if !model.tried.isEmpty {
                    VStack(alignment: .leading, spacing: 4) {
                        Text("Places looked").foregroundStyle(.secondary)
                        ForEach(Array(model.tried.enumerated()), id: \.offset) { _, candidate in
                            VStack(alignment: .leading, spacing: 2) {
                                PathText(path: candidate.path, font: .monospacedSystemFont(ofSize: 11, weight: .regular))
                                Text(Self.describe(candidate.result))
                                    .font(.caption).foregroundStyle(.secondary).textSelection(.enabled)
                                    .fixedSize(horizontal: false, vertical: true)
                            }
                        }
                        .accessibilityLabel("Places looked")
                    }
                }
                Divider()
                HStack {
                    Button("Open Logs Folder", action: actions.openLogsFolder)
                    Link("Installation and troubleshooting on GitHub", destination: ProjectLinks.installationGuide)
                }
                Divider()
                WindowPreferencesView()
            }
            .padding(20)
            .frame(maxWidth: .infinity, alignment: .leading)
        }
    }

    private func found(_ setup: RuntimeSetup) -> some View {
        Grid(alignment: .leadingFirstTextBaseline, horizontalSpacing: 12, verticalSpacing: 6) {
            GridRow {
                Text("Runtime").foregroundStyle(.secondary)
                Text("metab \(setup.runtime.version)").bold()
            }
            GridRow {
                Text("Path").foregroundStyle(.secondary)
                PathText(path: setup.runtime.executable)
            }
            GridRow {
                Text("Found").foregroundStyle(.secondary)
                Text(setup.runtime.source.label)
            }
            GridRow {
                Text("git").foregroundStyle(.secondary)
                if let path = setup.tools.git { PathText(path: path) }
                else { Text("not found") }
            }
            GridRow {
                Text("gh").foregroundStyle(.secondary)
                if let path = setup.tools.gh { PathText(path: path) }
                else {
                    Text("not found (private GitHub access and fresh pull request data need it)")
                        .fixedSize(horizontal: false, vertical: true)
                }
            }
        }
    }

    /// What is running before runtime discovery has produced a result.
    @ViewBuilder private func activity(_ activity: RuntimeActivity) -> some View {
        switch activity {
        case .searching: working("Looking for the metab command-line tool…")
        case .checkingChoice: working("Checking the chosen metab…")
        case .preparingGuide: working("Checking where metab is installed…")
        case .idle: Text("No metab is selected. Refresh looks for one, and Choose metab… picks one.")
        }
    }

    private func working(_ text: String) -> some View {
        HStack(spacing: 8) {
            ProgressView().controlSize(.small)
            Text(text)
        }
    }

    /// Setup and the no-runtime diagnostic report describe the same discovery outcomes.
    static func placesLooked(_ tried: [CandidateOutcome]) -> String {
        tried.map { "\(DoctorRun.display($0.path)) — \(DoctorRun.display(describe($0.result)))" }.joined(separator: "\n")
    }

    static func describe(_ result: CandidateResult) -> String {
        switch result {
        case .valid(let version): "metab \(version)"
        case .missing: "not found"
        case .tooOld(let version):
            "metab \(version), \(MetabRequirement.flagShortfall(version) ?? "older than \(MetabRequirement.minimum)")"
        case .rejected(let reason): reason
        case .untrusted(let reason): "not run: \(reason)"
        }
    }
}
