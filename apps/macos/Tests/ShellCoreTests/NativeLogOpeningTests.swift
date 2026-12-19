import Foundation
import Testing
@testable import Metabrowser
@testable import ShellCore

struct NativeLogOpeningTests {
    /// The menu and failure view hand the server's log file to the app's open flow,
    /// rather than the served folder, including before a server could launch.
    @Test func openingAServerLogHandsItsFileToTheApp() {
        let root = URL(filePath: "/served/folder", directoryHint: .isDirectory)
        let setup = RuntimeSetup(
            runtime: Runtime(executable: "/selected/metab", version: MetabRequirement.minimum, source: .chosen),
            tools: ToolPaths())
        let session = FolderSession(root: .folder(root), setup: setup, gate: LaunchGate(), accepted: { nil })
        var opened: [URL] = []
        session.onOpenLog = { opened.append($0) }
        session.openLog()
        #expect(opened == [ServerLog.url(for: root, in: AppIdentity.current.logsDirectory())])
        #expect(opened.first != root)
    }
}
