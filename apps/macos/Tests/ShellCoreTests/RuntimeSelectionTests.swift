import Foundation
import Testing
@testable import ShellCore

/// Refresh and Choose metab… overlapping, and a search that finds nothing (review
/// findings A4, C3, and A5 on #341). The app delegate used to apply every result as it
/// arrived and kept its own copy of the runtime beside the window's.
@Suite struct RuntimeSelectionTests {
    private let tools = ToolPaths(git: "/usr/bin/git")
    private var a: RuntimeSetup {
        RuntimeSetup(runtime: Runtime(executable: "/opt/a/metab", version: "0.12.0", source: .localBin), tools: tools)
    }
    private let folder = URL(filePath: "/tmp/notes", directoryHint: .isDirectory)

    private func settings() -> RuntimeSettings {
        let suite = "shellcore-selection-\(UUID().uuidString)"
        return RuntimeSettings(defaults: UserDefaults(suiteName: suite)!)
    }

    private func found(_ setup: RuntimeSetup?) -> DiscoveryReport {
        DiscoveryReport(setup: setup, tried: [])
    }

    @Test func anOlderSearchFinishingAfterAChoiceChangesNothing() {
        let saved = settings()
        let selection = RuntimeSelection(settings: saved, setup: nil)
        let search = selection.startSearch()
        let choice = selection.startChoice()
        #expect(!selection.isSearching)  // the choice overtook the search
        let chosen = selection.finishChoice(choice, path: "/opt/b/metab", result: .valid(version: "0.13.0")) { _ in tools }
        guard case .adopted(let b) = chosen else {
            Issue.record("expected the choice to be adopted, got \(chosen)")
            return
        }
        #expect(selection.finishSearch(search, with: found(a)) == .superseded)
        #expect(selection.setup == b)
        #expect(saved.load() == b)
        #expect(!selection.isSearching)
    }

    @Test func anOlderSearchThatFoundNothingKeepsTheChoice() {
        let selection = RuntimeSelection(settings: settings(), setup: nil)
        let search = selection.startSearch()
        let choice = selection.startChoice()
        _ = selection.finishChoice(choice, path: "/opt/b/metab", result: .valid(version: "0.13.0")) { _ in tools }
        #expect(selection.finishSearch(search, with: found(nil)) == .superseded)
        #expect(selection.setup?.runtime.executable == "/opt/b/metab")
    }

    @Test func aSearchStartedAfterAChoiceWinsOverIt() {
        let saved = settings()
        let selection = RuntimeSelection(settings: saved, setup: nil)
        let choice = selection.startChoice()
        let search = selection.startSearch()
        #expect(selection.finishSearch(search, with: found(a)) == .adopted(a))
        let late = selection.finishChoice(choice, path: "/opt/b/metab", result: .valid(version: "0.13.0")) { _ in tools }
        #expect(late == .superseded)
        #expect(selection.setup == a)
        #expect(saved.load() == a)
    }

    @Test func choosingARuntimeAddsTrustedToolDirectoriesWithoutLosingGit() {
        let saved = settings()
        let selection = RuntimeSelection(settings: saved, setup: a)
        let choice = selection.startChoice()
        let localBin = "/Volumes/Home/.local/bin"
        _ = selection.finishChoice(choice, path: "/opt/b/metab", result: .valid(version: MetabRequirement.minimum)) { retained in
            var resolved = retained ?? ToolPaths()
            resolved.extraToolDirs = [localBin]
            return resolved
        }
        #expect(selection.launchableSetup?.tools == ToolPaths(git: tools.git, extraToolDirs: [localBin]))
        #expect(saved.load() == selection.launchableSetup)
    }

    @Test func aChoiceExcludesUntrustedToolDirectoriesWhileRetainingPreviousGit() {
        let saved = settings()
        let selection = RuntimeSelection(settings: saved, setup: a)
        let localBin = "/Volumes/Home/.local/bin"
        let cargoBin = "/Volumes/Home/.cargo/bin"
        let executables: Set<String> = ["/usr/bin/git", "/opt/homebrew/bin/git"]
        let environment = DiscoveryEnvironment(
            home: "/Volumes/Home", environment: [:], saved: nil, shell: nil,
            isExecutable: { executables.contains($0) }, canonicalPath: { $0 },
            run: { _, _ in CommandResult(status: 0, output: []) },
            directoryRefusal: { path in
                if path == localBin { return "\(localBin) can be changed by its group" }
                return path == cargoBin ? nil : "\(path) does not exist"
            })
        let choice = selection.startChoice()
        _ = selection.finishChoice(choice, path: "/opt/b/metab", result: .valid(version: MetabRequirement.minimum)) {
            RuntimeDiscovery.resolveTools(in: environment, keeping: $0)
        }
        #expect(selection.setup?.tools.git == tools.git)
        #expect(selection.setup?.tools.directories == ["/usr/bin"])
        #expect(selection.setup?.tools.extraToolDirs == [cargoBin])
        #expect(saved.load() == selection.setup)
    }

    @Test func aStaleRejectionIsNotReported() {
        let selection = RuntimeSelection(settings: settings(), setup: a)
        let choice = selection.startChoice()
        _ = selection.startChoice()
        #expect(selection.finishChoice(choice, path: "/bin/ls", result: .rejected("not metab")) { _ in tools } == .superseded)
    }

    @Test func aRejectedChoiceChangesNothing() {
        let saved = settings()
        let selection = RuntimeSelection(settings: saved, setup: a)
        let choice = selection.startChoice()
        let outcome = selection.finishChoice(choice, path: "/bin/ls", result: .rejected("not metab")) { _ in tools }
        #expect(outcome == .rejected(.rejected("not metab")))
        #expect(selection.setup == a)
        #expect(saved.load() == nil)
    }

    @Test func aChoiceKeepsTheToolsAlreadyFound() {
        let selection = RuntimeSelection(settings: settings(), setup: a)
        let choice = selection.startChoice()
        _ = selection.finishChoice(choice, path: "/opt/b/metab", result: .valid(version: "0.13.0")) { $0 ?? ToolPaths() }
        #expect(selection.setup?.tools == tools)
        #expect(selection.setup?.runtime.source == .chosen)
    }

    /// A5: the search found nothing, so the runtime is gone for launches too, and the
    /// next folder waits for one instead of starting the rejected `metab`.
    @Test func aSearchThatFindsNothingStopsNewFoldersUsingTheOldRuntime() {
        let selection = RuntimeSelection(settings: settings(), setup: a)
        #expect(selection.setupForOpening(folder) == a)
        let search = selection.startSearch()
        #expect(selection.finishSearch(search, with: found(nil)) == .notFound)
        #expect(selection.setup == nil)
        #expect(selection.setupForOpening(folder) == nil)
        #expect(selection.waitingFolders == [folder])
        let again = selection.startSearch()
        #expect(selection.finishSearch(again, with: found(a)) == .adopted(a))
        #expect(selection.takeWaitingFolders() == [folder])
        #expect(selection.waitingFolders.isEmpty)
    }

    /// C9 on #539: links that wait for a runtime are bounded as the link queue bounds
    /// them, and counted past that; a folder, which comes from the user, still waits.
    @Test func linksWaitingForARuntimeAreBounded() {
        let selection = RuntimeSelection(settings: settings(), setup: nil)
        _ = selection.startSearch()
        for n in 0..<LinkQueue.limit {
            #expect(selection.setupForOpening(URL(string: "https://github.com/o/r/pull/\(n)")!) == nil)
        }
        #expect(selection.setupForOpening(URL(string: "https://github.com/o/r/pull/0")!) == nil)  // waits once
        #expect(selection.droppedLinks == 0)
        #expect(selection.setupForOpening(URL(string: "https://github.com/o/r/pull/999")!) == nil)
        #expect(selection.waitingFolders.count == LinkQueue.limit)
        #expect(selection.setupForOpening(folder) == nil)
        #expect(selection.waitingFolders.count == LinkQueue.limit + 1)
        #expect(selection.takeDroppedLinks() == 1)
        #expect(selection.droppedLinks == 0)
    }

    @Test func aFolderAskedForTwiceWaitsOnce() {
        let selection = RuntimeSelection(settings: settings(), setup: nil)
        _ = selection.startSearch()
        #expect(selection.setupForOpening(folder) == nil)
        #expect(selection.setupForOpening(folder) == nil)
        #expect(selection.waitingFolders == [folder])
    }

    @Test func aSearchCountsAsRunningFromItsStart() {
        let selection = RuntimeSelection(settings: settings(), setup: nil)
        let search = selection.startSearch()
        #expect(selection.isSearching)
        _ = selection.finishSearch(search, with: found(nil))
        #expect(!selection.isSearching)
    }
}
