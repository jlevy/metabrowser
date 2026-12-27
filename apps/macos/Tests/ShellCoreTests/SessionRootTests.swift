import Foundation
import Testing
@testable import ShellCore

private let repository = URL(string: "https://github.com/jlevy/tbd")!

@Suite struct SessionRootTests {
    /// A folder is keyed by its path as the saved session and `OpenTarget` spell it, without
    /// a trailing slash, so a root read from either finds its session; a repository's is its
    /// URL, which no path can equal.
    @Test func aFolderIsKeyedByItsPathAndARepositoryByItsURL() {
        let folder = URL(filePath: "/tmp/notes", directoryHint: .isDirectory)
        #expect(SessionRoot.folder(folder).key == "/tmp/notes")
        #expect(SessionRoot.folder(URL(filePath: "/tmp/notes/")).key == "/tmp/notes")
        #expect(SessionRoot.folder(URL(filePath: "/", directoryHint: .isDirectory)).key == "/")
        #expect(SessionRoot.repository(repository).key == "https://github.com/jlevy/tbd")
        #expect(SessionRoot.folder(URL(filePath: "/jlevy/tbd", directoryHint: .isDirectory)).key != SessionRoot.repository(repository).key)
    }

    /// Every link into one repository resolves to its canonical root, whatever it selects,
    /// so they share one key and one session.
    @Test func everyLinkIntoARepositoryFindsItsOneSession() throws {
        let answers = [
            #"{"kind": "pull-request", "is_root": false, "root": "https://github.com/jlevy/tbd", "page": "/pull/12", "handoff": ["https://github.com/jlevy/tbd/pull/12"], "refusal": null}"#,
            #"{"kind": "file", "is_root": false, "root": "https://github.com/jlevy/tbd", "page": null, "handoff": ["https://github.com/jlevy/tbd/blob/a/b/README.md"], "refusal": null}"#,
            #"{"kind": "folder", "is_root": false, "root": "https://github.com/jlevy/tbd", "page": "/view/", "handoff": ["https://github.com/jlevy/tbd/tree/main"], "refusal": null}"#,
        ]
        var keys = Set<String>()
        for json in answers {
            guard case .plan(let plan) = PresentDryRun.answer(CommandResult(status: 0, output: [json])) else {
                Issue.record("expected a repository plan for \(json)")
                continue
            }
            keys.insert(SessionRoot.repository(plan.repository).key)
        }
        #expect(keys == ["https://github.com/jlevy/tbd"])
    }

    @Test func aRepositoryIsNamedByItsRepositoryUntilItsServerAnswers() {
        let identity = SessionRoot.repository(repository).identity()
        #expect(identity == FolderIdentity(
            shortName: "tbd", fullName: "github.com/jlevy/tbd", kind: .mirror, kindLabel: "Cloud mirror",
            title: "tbd • Metabrowser"))
        // A mirror's title opens no path menu.
        #expect(!WindowTitle(identity).hasPathMenu)
        #expect(SessionRoot.folder(URL(filePath: "/tmp/notes")).identity(home: "/tmp/account").kind == .folder)
    }

    /// One value gives a session its gate and its port walk (A12), and the lanes' walks
    /// never meet, nor does any repository lane reach 8443 (B7). Cold clones take a lane of
    /// their own (`cloningRepositories`) so they never block already-cached mirrors.
    @Test func aRepositoryWalksPortsNoFolderWalks() {
        let lanes = LaunchLane.allCases
        #expect(lanes == [.folders, .repositories, .cloningRepositories])
        for (i, first) in lanes.enumerated() {
            for second in lanes[(i + 1)...] {
                #expect(!first.ports.overlaps(second.ports), "\(first) overlaps \(second)")
            }
        }
        #expect(LaunchLane.folders.ports == 8411..<8443)
        #expect(LaunchLane.repositories.ports == 8475..<8507)
        #expect(LaunchLane.cloningRepositories.ports == 8507..<8539)
        #expect(!LaunchLane.repositories.ports.contains(8443))
        #expect(!LaunchLane.cloningRepositories.ports.contains(8443))
        let folder = SessionRoot.folder(URL(filePath: "/tmp/notes"))
        let repo = SessionRoot.repository(repository)
        #expect(folder.lane == .folders)
        #expect(folder.lane(cloning: true) == .folders)
        #expect(repo.lane == .repositories)
        #expect(repo.lane(cloning: false) == .repositories)
        #expect(repo.lane(cloning: true) == .cloningRepositories)
        #expect(LaunchLane.folders.basePort == CLIServeLaunch.defaultBasePort)
        #expect(LaunchLane.repositories.basePort == CLIServeLaunch.repositoryBasePort)
        #expect(LaunchLane.cloningRepositories.basePort == CLIServeLaunch.cloningRepositoryBasePort)
    }

    @Test func savedRootKeysRoundTripToSessionRoot() {
        #expect(SessionRoot.fromSavedRoot("/tmp/notes") == .folder(URL(filePath: "/tmp/notes", directoryHint: .isDirectory)))
        #expect(SessionRoot.fromSavedRoot(repository.absoluteString) == .repository(repository))
        #expect(SessionRoot.fromSavedRoot("https://github.com/jlevy/tbd/pull/12") == nil)
        #expect(SessionRoot.fromSavedRoot("https://example.com/jlevy/tbd") == nil)
        #expect(SessionRoot.fromSavedRoot("relative/path") == nil)
    }

    @Test func aRepositoryLogNeverSharesAFoldersName() {
        let repositoryLog = ServerLog.fileName(for: repository)
        #expect(repositoryLog.hasPrefix("tbd-"))
        #expect(repositoryLog != ServerLog.fileName(for: URL(filePath: "/jlevy/tbd")))
        // A folder's log keeps the name it had before repositories had logs: the digest of
        // its path, pinned by value.
        #expect(ServerLog.fileName(for: URL(filePath: "/tmp/notes")) == "notes-8fcb83ec.log")
    }
}

@Suite struct RepositoryLaunchTests {
    private let setup = RuntimeSetup(
        runtime: Runtime(executable: "/opt/metab", version: "0.12.1", source: .localBin), tools: ToolPaths())

    /// The server is started on the repository's URL, never on a link into it, which the
    /// ready server opens instead (`SourceLink`, bead mb-30xb), and not on the cache's path
    /// for it nor the URL's path (`/jlevy/tbd`, which `root.path` would give); it runs in
    /// the home folder.
    @Test func aRepositoryServerIsStartedOnTheRepositoryInTheHomeFolder() {
        let root = SessionRoot.repository(repository)
        let launch = CLIServeLaunch(basePort: root.lane.basePort)
        let spec = launch.spec(serving: root.url, with: setup, inherited: [:], logURL: nil, home: "/tmp/account")
        #expect(spec.arguments == [
            "serve", repository.absoluteString, "--no-open", "--exit-on-eof", "--host", "127.0.0.1",
            "--port", String(CLIServeLaunch.repositoryBasePort),
        ])
        #expect(spec.workingDirectory == "/tmp/account")
    }

    @Test func aFolderServerIsUnchanged() {
        let spec = CLIServeLaunch().spec(
            serving: URL(filePath: "/tmp/notes/"), with: setup, inherited: [:], logURL: nil, home: "/tmp/account")
        #expect(Array(spec.arguments.prefix(2)) == ["serve", "/tmp/notes/"])
        #expect(spec.workingDirectory == "/tmp/notes/")
    }

    /// `metab URL` prints its normalized root, which the announcement parser reads past.
    @Test func aRepositoryServersAnnouncementIsRead() {
        let found = CLIServeLaunch.parseServingLine(
            "Serving https://github.com/jlevy/metabrowser at http://127.0.0.1:8443/pull/517  [dev build: +1656 commits, dcf2bcfa8]")
        #expect(found?.origin.absoluteString == "http://127.0.0.1:8443")
        #expect(found?.entryURL.absoluteString == "http://127.0.0.1:8443/pull/517")
        #expect(CLIServeLaunch.unservableReason(repository) == nil)
    }
}
