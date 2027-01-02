import Foundation
import Testing
@testable import ShellCore

/// A fake machine: which files are executable, where symlinks point, and what each
/// command prints.
private struct Machine {
    var executables: Set<String> = []
    var directories: Set<String> = []
    var links: [String: String] = [:]
    var versions: [String: String] = [:]  // executable → `--version` output
    /// Executables built before `--exit-on-eof`, which reject it as click does.
    var predatingFlag: Set<String> = []
    var loginOutput: [String]? = nil
    var environment: [String: String] = [:]
    var saved: Runtime? = nil
    /// Why the app may not run a path it found (`ExecutableTrust`), by path; the rest pass.
    var refused: [String: String] = [:]
    /// Why a directory may not be appended to `PATH` (`ExecutableTrust.directoryRefusal`).
    var refusedDirectories: [String: String] = [:]

    func discovery(calls: Recorder<String>) -> DiscoveryEnvironment {
        let executables = executables
        let directories = directories
        let links = links
        let versions = versions
        let predatingFlag = predatingFlag
        let loginOutput = loginOutput
        let refused = refused
        let refusedDirectories = refusedDirectories
        return DiscoveryEnvironment(
            home: "/Volumes/Home", environment: environment, saved: saved, shell: "/bin/zsh",
            isExecutable: { executables.contains($0) || $0 == "/bin/zsh" },
            canonicalPath: { links[$0] ?? $0 },
            run: { spec, _ in
                calls.append(([spec.executable] + spec.arguments).joined(separator: " "))
                if spec.executable == "/bin/zsh" {
                    return CommandResult(status: loginOutput == nil ? 256 : 0, output: loginOutput ?? [])
                }
                if predatingFlag.contains(spec.executable), spec.arguments.contains("--color") {
                    return CommandResult(status: 2 << 8, output: clickUsageError)
                }
                guard let version = versions[spec.executable] else {
                    return CommandResult(status: 1 << 8, output: ["Traceback (most recent call last):"])
                }
                return CommandResult(status: 0, output: [version])
            },
            refusal: { refused[$0] },
            directoryRefusal: { path in
                if let reason = refusedDirectories[path] { return reason }
                return directories.contains(path) ? nil : "\(path) does not exist"
            })
    }
}

/// What a `metab` built before the flag prints, to stderr, in the app's minimal
/// environment for `--exit-on-eof --present --recent --version`, as measured on a
/// 0.12.1.dev38: click's usage error for an option it does not know, boxed, before the
/// eager `--version` runs. It then exits with status 2.
nonisolated private let clickUsageError = [
    "Usage: metab [OPTIONS] [ROOT]", "Try 'metab --help' for help.",
    "╭─ Error ──────────────────────────────────────────────────────────────────────╮",
    "│ No such option: --color                                                │",
    "╰──────────────────────────────────────────────────────────────────────────────╯",
]

private let homebrewTools: Set<String> = ["/opt/homebrew/bin/git", "/opt/homebrew/bin/gh"]

private func loginShellOutput(path: String) -> [String] {
    ["Last login: today", "", RuntimeDiscovery.beginMarker, "HOME=/Volumes/Home", "PATH=\(path)",
     "SHELL=/bin/zsh", "", RuntimeDiscovery.endMarker]
}

@Suite struct RuntimeDiscoveryTests {
    @Test func candidatesFollowTheDocumentedOrder() {
        var machine = Machine()
        machine.saved = Runtime(executable: "/opt/tools/metab", version: "0.11", source: .chosen)
        machine.environment = ["METABROWSER_METAB": "/srv/metab", "XDG_BIN_HOME": "/Volumes/Home/bin"]
        let candidates = RuntimeDiscovery.cheapCandidates(machine.discovery(calls: Recorder()))
        #expect(candidates.map(\.0) == [
            "/opt/tools/metab", "/srv/metab", "/Volumes/Home/.local/bin/metab", "/Volumes/Home/bin/metab",
            "/opt/homebrew/bin/metab", "/usr/local/bin/metab",
        ])
        #expect(candidates.map(\.1) == [.chosen, .environment, .localBin, .uvToolBin, .homebrew, .homebrew])
    }

    @Test func uvToolBinDirectoryFollowsUvsRule() {
        func directory(_ environment: [String: String]) -> String {
            var machine = Machine()
            machine.environment = environment
            return RuntimeDiscovery.uvToolBinDirectory(machine.discovery(calls: Recorder()))
        }
        #expect(directory([:]) == "/Volumes/Home/.local/bin")
        #expect(directory(["XDG_DATA_HOME": "/data/share"]) == "/data/bin")
        #expect(directory(["XDG_DATA_HOME": "/data/share", "XDG_BIN_HOME": "/xdg/bin"]) == "/xdg/bin")
        #expect(directory(["UV_TOOL_BIN_DIR": "/uv/bin", "XDG_BIN_HOME": "/xdg/bin"]) == "/uv/bin")
        #expect(directory(["UV_TOOL_BIN_DIR": "relative/bin"]) == "/Volumes/Home/.local/bin")
    }

    @Test func firstValidCandidateWinsAndTheShellIsNotConsulted() async {
        var machine = Machine()
        machine.executables = ["/Volumes/Home/.local/bin/metab", "/opt/homebrew/bin/metab"].reduce(into: homebrewTools) {
            $0.insert($1)
        }
        machine.versions = ["/Volumes/Home/.local/bin/metab": "metab \(MetabRequirement.minimum)"]
        let calls = Recorder<String>()
        let report = await RuntimeDiscovery.discover(machine.discovery(calls: calls))
        #expect(report.setup?.runtime == Runtime(
            executable: "/Volumes/Home/.local/bin/metab", version: MetabRequirement.minimum, source: .localBin))
        #expect(report.setup?.tools == ToolPaths(git: "/opt/homebrew/bin/git", gh: "/opt/homebrew/bin/gh"))
        #expect(!report.consultedLoginShell)
        #expect(calls.all == ["/Volumes/Home/.local/bin/metab --color never --version"])
    }

    @Test func brokenAndOlderCandidatesAreRecordedAndSkipped() async {
        var machine = Machine()
        machine.environment = ["METABROWSER_METAB": "/srv/metab"]
        machine.executables = homebrewTools.union(["/srv/metab", "/Volumes/Home/.local/bin/metab", "/opt/homebrew/bin/metab"])
        machine.versions = ["/Volumes/Home/.local/bin/metab": "metab 0.12.0", "/opt/homebrew/bin/metab": "metab \(MetabRequirement.minimum)"]
        let report = await RuntimeDiscovery.discover(machine.discovery(calls: Recorder()))
        #expect(report.setup?.runtime.executable == "/opt/homebrew/bin/metab")
        // ~/.local/bin is also uv's default tool directory, so it is tried once.
        #expect(report.tried.map(\.result) == [
            .rejected("did not respond to version check"),
            .tooOld(version: "0.12.0"), .valid(version: MetabRequirement.minimum),
        ])
    }

    @Test func oneInstallReachedTwoWaysIsTriedOnce() async {
        var machine = Machine()
        machine.environment = ["METABROWSER_METAB": "/Volumes/Home/.local/bin/metab"]
        machine.executables = homebrewTools.union(["/Volumes/Home/.local/bin/metab"])
        machine.links = ["/Volumes/Home/.local/bin/metab": "/Volumes/Home/.local/share/uv/tools/metabrowser/bin/metab"]
        let calls = Recorder<String>()
        let report = await RuntimeDiscovery.discover(machine.discovery(calls: calls))
        #expect(report.setup == nil)
        // One validation of a broken install: its probe fails other than on the flag, so
        // nothing more runs.
        #expect(calls.all.filter { $0.hasSuffix("--version") } == [
            "/Volumes/Home/.local/bin/metab --color never --version",
        ])
    }

    @Test func loginShellFindsWhatTheCheapLocationsMiss() async {
        var machine = Machine()
        machine.executables = ["/Volumes/Home/bin/metab", "/Volumes/Home/bin/gh", "/usr/bin/git"]
        machine.versions = ["/Volumes/Home/bin/metab": "metab \(MetabRequirement.minimum)"]
        machine.loginOutput = loginShellOutput(path: "/Volumes/Home/bin:/usr/bin:/bin")
        let calls = Recorder<String>()
        let report = await RuntimeDiscovery.discover(machine.discovery(calls: calls))
        #expect(report.consultedLoginShell)
        #expect(report.setup?.runtime == Runtime(
            executable: "/Volumes/Home/bin/metab", version: MetabRequirement.minimum, source: .loginShell))
        #expect(report.setup?.tools == ToolPaths(git: "/usr/bin/git", gh: "/Volumes/Home/bin/gh"))
        #expect(calls.all.contains { $0.hasPrefix("/bin/zsh -l -i -c ") })
    }

    @Test func missingGhAloneConsultsTheShellButKeepsTheRuntime() async {
        var machine = Machine()
        machine.executables = ["/Volumes/Home/.local/bin/metab", "/opt/homebrew/bin/git"]
        machine.versions = ["/Volumes/Home/.local/bin/metab": "metab \(MetabRequirement.minimum)"]
        machine.loginOutput = loginShellOutput(path: "/usr/bin:/bin")
        let report = await RuntimeDiscovery.discover(machine.discovery(calls: Recorder()))
        #expect(report.consultedLoginShell)
        #expect(report.setup?.runtime.source == .localBin)
        #expect(report.setup?.tools == ToolPaths(git: "/opt/homebrew/bin/git", gh: nil))
    }

    @Test func nothingFoundReportsEveryPlaceLooked() async {
        let report = await RuntimeDiscovery.discover(Machine().discovery(calls: Recorder()))
        #expect(report.setup == nil)
        #expect(report.tried.map(\.path) == [
            "/Volumes/Home/.local/bin/metab", "/opt/homebrew/bin/metab", "/usr/local/bin/metab",
        ])
        #expect(report.tried.allSatisfy { $0.result == .missing })
    }

    @Test func loginPathIsReadOnlyBetweenTheMarkers() {
        #expect(RuntimeDiscovery.parseLoginPath(["PATH=/evil"]) == nil)
        #expect(RuntimeDiscovery.parseLoginPath(
            ["PATH=/before", RuntimeDiscovery.beginMarker, "PATH=/a:relative:/b", RuntimeDiscovery.endMarker])
            == ["/a", "/b"])
        #expect(RuntimeDiscovery.parseLoginPath([RuntimeDiscovery.beginMarker, "PATH=/a"]) == nil)
    }

    @Test func versionIsReadFromTheMetabLine() {
        #expect(RuntimeDiscovery.parseVersion(["metab 0.12.0"]) == "0.12.0")
        #expect(RuntimeDiscovery.parseVersion(["warning: x", "metab 0.11.1.dev12+abc (+3 commits)"])
            == "0.11.1.dev12+abc (+3 commits)")
        #expect(RuntimeDiscovery.parseVersion(["metab"]) == nil)
        #expect(RuntimeDiscovery.parseVersion(["Python 3.14.9"]) == nil)
    }

    @Test func toolsPreferTheLoginPathThenHomebrewThenTheSystemGit() {
        let executables: Set<String> = ["/a/git", "/opt/homebrew/bin/git", "/usr/bin/git", "/opt/homebrew/bin/gh"]
        let found = { (path: [String]?) in
            RuntimeDiscovery.resolveTools(in: Machine(executables: executables).discovery(calls: Recorder()), loginPath: path)
        }
        #expect(found(["/a"]) == ToolPaths(git: "/a/git", gh: "/opt/homebrew/bin/gh"))
        #expect(found(nil) == ToolPaths(git: "/opt/homebrew/bin/git", gh: "/opt/homebrew/bin/gh"))
        let systemOnly = RuntimeDiscovery.resolveTools(
            in: Machine(executables: ["/usr/bin/git"]).discovery(calls: Recorder()))
        #expect(systemOnly == ToolPaths(git: "/usr/bin/git", gh: nil))
    }

    @Test func resolveToolsCollectsGenericTrustedUserAndLoginToolDirectories() {
        var machine = Machine(
            executables: ["/opt/homebrew/bin/git", "/opt/homebrew/bin/gh"],
            directories: [
                "/Volumes/Home/.local/bin",
                "/Volumes/Home/.cargo/bin",
                "/Volumes/Home/tools/bin",
                "/opt/homebrew/bin",
                "/usr/bin",
            ])
        machine.refusedDirectories["/srv/shared/bin"] = "/srv/shared/bin can be changed by its group"
        machine.refusedDirectories["/tmp/tools"] = "/tmp can be changed by every account"

        // Without a login shell, generic user-tool bin directories are still collected.
        let cheap = RuntimeDiscovery.resolveTools(in: machine.discovery(calls: Recorder()))
        #expect(cheap == ToolPaths(
            git: "/opt/homebrew/bin/git",
            gh: "/opt/homebrew/bin/gh",
            extraToolDirs: ["/Volumes/Home/.local/bin", "/Volumes/Home/.cargo/bin"]))

        // With a login shell PATH, trusted non-system/non-duplicate directories are appended in order,
        // while already-handled Homebrew/system paths, missing dirs, and untrusted dirs are excluded.
        let loginPath = [
            "/opt/homebrew/bin",
            "/usr/bin",
            "/bin",
            "/srv/shared/bin",
            "/tmp/tools",
            "/Volumes/Home/tools/bin/",
            "/Volumes/Home/.cargo/bin",
            "/Volumes/Home/missing/bin",
            "/Volumes/Home/tools/bin",
            "relative/bin",
        ]
        let withLogin = RuntimeDiscovery.resolveTools(
            in: machine.discovery(calls: Recorder()), loginPath: loginPath)
        #expect(withLogin == ToolPaths(
            git: "/opt/homebrew/bin/git",
            gh: "/opt/homebrew/bin/gh",
            extraToolDirs: [
                "/Volumes/Home/.local/bin",
                "/Volumes/Home/.cargo/bin",
                "/Volumes/Home/tools/bin",
            ]))
    }

    @Test func liveResolveToolsIncludesTrustedDirectoriesAndExcludesWritableLoginDirectories() throws {
        let home = try temporaryDirectory()
        defer { try? FileManager.default.removeItem(at: home) }
        let localBin = home.appending(path: ".local/bin").path(percentEncoded: false)
        let cargoBin = home.appending(path: ".cargo/bin").path(percentEncoded: false)
        let trustedLogin = home.appending(path: "custom-bin").path(percentEncoded: false)
        let groupWritable = home.appending(path: "group-bin").path(percentEncoded: false)
        let worldWritable = home.appending(path: "world-bin").path(percentEncoded: false)
        let regularFile = home.appending(path: "not-a-dir").path(percentEncoded: false)

        for path in [localBin, cargoBin, trustedLogin, groupWritable, worldWritable] {
            try FileManager.default.createDirectory(atPath: path, withIntermediateDirectories: true)
        }
        try "#!/bin/sh\n".write(toFile: regularFile, atomically: false, encoding: .utf8)
        #expect(chmod(localBin, 0o700) == 0)
        #expect(chmod(cargoBin, 0o755) == 0)
        #expect(chmod(trustedLogin, 0o755) == 0)
        #expect(chmod(groupWritable, 0o775) == 0)
        #expect(chmod(worldWritable, 0o777) == 0)
        #expect(chmod(regularFile, 0o755) == 0)

        let env = DiscoveryEnvironment(
            home: home.path(percentEncoded: false), environment: [:], saved: nil, shell: nil,
            isExecutable: { $0 == "/opt/homebrew/bin/git" },
            canonicalPath: FileChecks.canonicalPath,
            run: { _, _ in CommandResult(status: 0, output: []) })
        let tools = RuntimeDiscovery.resolveTools(
            in: env,
            loginPath: [
                "/opt/homebrew/bin", "/usr/bin", groupWritable, worldWritable, regularFile,
                home.appending(path: "missing").path(percentEncoded: false), trustedLogin,
            ])
        #expect(tools.git == "/opt/homebrew/bin/git")
        #expect(tools.extraToolDirs == [localBin, cargoBin, trustedLogin])
    }
}

@Suite struct ChildEnvironmentTests {
    private let inherited = [
        "HOME": "/Volumes/Home", "USER": "someone", "LANG": "en_US.UTF-8", "TMPDIR": "/var/tmp/",
        "PATH": "/Volumes/Home/.venv/bin:/usr/bin", "VIRTUAL_ENV": "/Volumes/Home/.venv",
        "PYTHONPATH": "/src", "PYTHONHOME": "/py", "UV_INDEX_URL": "https://mirror.invalid",
        "UV_PYTHON": "3.9", "NODE_OPTIONS": "--inspect", "SSH_AUTH_SOCK": "/tmp/agent",
    ]

    @Test func keepsIdentityLocaleAgentAndProxiesAndDropsEverythingElse() {
        var parent = inherited
        parent["HTTPS_PROXY"] = "http://proxy.invalid:3128"
        parent["no_proxy"] = "localhost,127.0.0.1"
        let built = ChildEnvironment.build(inherited: parent, toolDirectories: [])
        #expect(built == [
            "HOME": "/Volumes/Home", "USER": "someone", "LANG": "en_US.UTF-8", "TMPDIR": "/var/tmp/",
            "SSH_AUTH_SOCK": "/tmp/agent", "HTTPS_PROXY": "http://proxy.invalid:3128",
            "no_proxy": "localhost,127.0.0.1",
            "PATH": "/usr/bin:/bin:/usr/sbin:/sbin", "PYTHONNOUSERSITE": "1", "PYTHONUNBUFFERED": "1",
        ])
    }

    @Test func everyProxySpellingPassesThrough() {
        let names = ["HTTP_PROXY", "HTTPS_PROXY", "NO_PROXY", "ALL_PROXY"]
        for name in names + names.map({ $0.lowercased() }) {
            #expect(ChildEnvironment.build(inherited: [name: "x"], toolDirectories: [])[name] == "x")
        }
    }

    @Test func theEventLogsLocationAndOffSwitchPassThrough() {
        // `metabrowser.event_log` logs under METABROWSER_STATE_DIR, else XDG_STATE_HOME,
        // and METABROWSER_EVENT_LOG=0 turns it off.
        let parent = [
            "METABROWSER_STATE_DIR": "/Volumes/Home/state", "XDG_STATE_HOME": "/Volumes/Home/.state",
            "METABROWSER_EVENT_LOG": "0",
        ]
        let built = ChildEnvironment.build(inherited: parent, toolDirectories: [])
        for (name, value) in parent {
            #expect(built[name] == value)
        }
    }

    @Test func theConfigurationDirectoryPassesThrough() {
        // An app started with a scratch METABROWSER_CONFIG_DIR, as the hand checks start a
        // development build, hands it to every `metab` it runs, so its recent targets stay
        // out of the user's own list.
        let parent = ["METABROWSER_CONFIG_DIR": "/Volumes/Scratch/config", "XDG_CONFIG_HOME": "/Volumes/Home/.xdg"]
        let built = ChildEnvironment.build(inherited: parent, toolDirectories: [])
        #expect(built["METABROWSER_CONFIG_DIR"] == "/Volumes/Scratch/config")
        #expect(built["XDG_CONFIG_HOME"] == nil)
    }

    @Test func toolDirectoriesComeFirstOnAFixedPath() {
        let tools = ToolPaths(git: "/opt/homebrew/bin/git", gh: "/opt/homebrew/bin/gh")
        let built = ChildEnvironment.build(inherited: [:], toolDirectories: tools.directories + ["relative", "/a:b"])
        #expect(built["PATH"] == "/opt/homebrew/bin:/usr/bin:/bin:/usr/sbin:/sbin")
    }

    @Test func toolDirectoriesAreDistinctAndOrdered() {
        #expect(ToolPaths(git: "/usr/bin/git", gh: "/opt/homebrew/bin/gh").directories
            == ["/usr/bin", "/opt/homebrew/bin"])
        #expect(ToolPaths(
            git: "/usr/bin/git", gh: "/opt/homebrew/bin/gh",
            extraToolDirs: ["/Volumes/Home/.local/bin", "/Volumes/Home/.cargo/bin"]).directories
            == ["/usr/bin", "/opt/homebrew/bin"])
        #expect(ToolPaths().directories.isEmpty)
    }

    @Test func extraToolDirectoriesAppendAfterSystemPathToPreventShadowing() {
        let tools = ToolPaths(
            git: "/opt/homebrew/bin/git",
            gh: "/opt/homebrew/bin/gh",
            extraToolDirs: [
                "/Volumes/Home/.local/bin",
                "/Volumes/Home/.cargo/bin",
                "/Volumes/Home/tools/bin",
                "/opt/homebrew/bin",
                "/usr/bin",
                "relative",
                "/a:b",
            ])
        let built = ChildEnvironment.build(inherited: [:], tools: tools)
        #expect(built["PATH"] == [
            "/opt/homebrew/bin",
            "/usr/bin", "/bin", "/usr/sbin", "/sbin",
            "/Volumes/Home/.local/bin",
            "/Volumes/Home/.cargo/bin",
            "/Volumes/Home/tools/bin",
        ].joined(separator: ":"))

        // Server launch and doctor inherit the exact same safe precedence.
        let setup = RuntimeSetup(
            runtime: Runtime(executable: "/opt/metab", version: MetabRequirement.minimum, source: .localBin),
            tools: tools)
        let serverSpec = CLIServeLaunch().spec(
            serving: URL(filePath: "/tmp/notes", directoryHint: .isDirectory),
            with: setup, inherited: [:], logURL: nil)
        let doctorSpec = DoctorRun.spec(setup: setup, inherited: [:], appBundle: "/Applications/Metabrowser.app")
        let pluginSpec = PluginInventory.spec(setup: setup, inherited: [:])
        for spec in [serverSpec, doctorSpec, pluginSpec] {
            let entries = spec.environment["PATH"]?.split(separator: ":").map(String.init) ?? []
            #expect(entries == [
                "/opt/homebrew/bin",
                "/usr/bin", "/bin", "/usr/sbin", "/sbin",
                "/Volumes/Home/.local/bin",
                "/Volumes/Home/.cargo/bin",
                "/Volumes/Home/tools/bin",
            ])
        }
    }

    @Test func toolPathsDecodesLegacyJSONWithoutExtraToolDirs() throws {
        let minimal = Data(#"{"git":"/usr/bin/git","gh":"/opt/homebrew/bin/gh"}"#.utf8)
        let decodedMinimal = try JSONDecoder().decode(ToolPaths.self, from: minimal)
        #expect(decodedMinimal == ToolPaths(git: "/usr/bin/git", gh: "/opt/homebrew/bin/gh", extraToolDirs: []))

        let withLegacyFdu = Data(
            #"{"git":"/usr/bin/git","gh":"/opt/homebrew/bin/gh","fdu":"/Volumes/Home/.local/bin/fdu"}"#.utf8)
        let decodedLegacy = try JSONDecoder().decode(ToolPaths.self, from: withLegacyFdu)
        #expect(decodedLegacy == ToolPaths(git: "/usr/bin/git", gh: "/opt/homebrew/bin/gh", extraToolDirs: []))
    }
}

@Suite struct RuntimeSettingsTests {
    private func defaults() -> UserDefaults {
        let name = "shellcore-tests-\(UUID().uuidString)"
        let defaults = UserDefaults(suiteName: name)!
        defaults.removePersistentDomain(forName: name)
        return defaults
    }

    @Test func finderRechecksAnOlderSavedSetupBeforeListingPlugins() throws {
        let store = defaults()
        let saved = """
            {"runtime":{"executable":"/opt/metab","version":"\(MetabRequirement.minimum)","source":"localBin"},
             "tools":{"git":"/opt/homebrew/bin/git","gh":"/opt/homebrew/bin/gh"}}
            """
        store.set(Data(saved.utf8), forKey: RuntimeSettings.key)
        let settings = RuntimeSettings(defaults: store)
        let calls = Recorder<String>()
        let localBin = "/Volumes/Home/.local/bin"
        let cargoBin = "/Volumes/Home/.cargo/bin"
        var machine = Machine(executables: homebrewTools.union(["/opt/metab"]))
        let before = try #require(settings.usable(in: machine.discovery(calls: calls)))
        #expect(before.tools.extraToolDirs.isEmpty)
        machine.directories.insert(localBin)
        machine.directories.insert(cargoBin)
        let after = try #require(settings.usable(in: machine.discovery(calls: calls)))
        #expect(after.runtime == before.runtime)
        #expect(after.tools.git == before.tools.git)
        #expect(after.tools.extraToolDirs == [localBin, cargoBin])
        let inventory = PluginInventory.spec(setup: after, inherited: ["PATH": "/tmp/other"])
        let path = inventory.environment["PATH"]?.split(separator: ":").map(String.init)
        #expect(path == [
            "/opt/homebrew/bin", "/usr/bin", "/bin", "/usr/sbin", "/sbin", localBin, cargoBin,
        ])
        #expect(calls.all.isEmpty, "a saved setup needs no login shell or subprocess")
        machine.refusedDirectories[localBin] = "another account can change the directory"
        let refused = try #require(settings.usable(in: machine.discovery(calls: calls)))
        #expect(refused.tools.extraToolDirs == [cargoBin])
        #expect(!refused.tools.directories.contains(localBin))
    }

    @Test func savedSetupRoundTripsAndIsUsableOnlyWhileExecutable() {
        let settings = RuntimeSettings(defaults: defaults())
        #expect(settings.load() == nil)
        let setup = RuntimeSetup(
            runtime: Runtime(executable: "/opt/homebrew/bin/metab", version: "0.12.0", source: .homebrew),
            tools: ToolPaths(git: "/usr/bin/git"))
        settings.save(setup)
        #expect(settings.load() == setup)
        #expect(settings.usable(isExecutable: { _ in true }, refusal: { _ in nil }) == setup)
        #expect(settings.usable(isExecutable: { _ in false }, refusal: { _ in nil }) == nil)
        settings.clear()
        #expect(settings.load() == nil)
    }

    @Test func aRelativeSavedPathIsNeverUsable() {
        let settings = RuntimeSettings(defaults: defaults())
        settings.save(RuntimeSetup(
            runtime: Runtime(executable: "bin/metab", version: "0.12.0", source: .chosen), tools: ToolPaths()))
        #expect(settings.usable(isExecutable: { _ in true }) == nil)
    }
}

/// Discovery ran `metab --version` on every executable candidate it found, Homebrew's and
/// the login shell's `PATH` entries among them, with no check of who can change it (review
/// D1 on #363, mb-3o3h): another account that controls one of those places could put a
/// `metab` there that runs as this user at launch, whatever it prints. Only a file the
/// user chose in Settings is run without `ExecutableTrust`.
@Suite struct DiscoveryTrustTests {
    private let shared = "/opt/homebrew/bin is writable by its group"

    @Test func aCandidateAnotherAccountCanChangeNeverReachesTheCommandRunner() async {
        var machine = Machine()
        machine.executables = homebrewTools.union(["/opt/homebrew/bin/metab", "/srv/shared/metab"])
        machine.versions = ["/opt/homebrew/bin/metab": "metab \(MetabRequirement.minimum)", "/srv/shared/metab": "metab \(MetabRequirement.minimum)"]
        machine.loginOutput = loginShellOutput(path: "/srv/shared:/usr/bin")
        machine.refused = [
            "/opt/homebrew/bin/metab": shared,
            "/srv/shared/metab": "/srv/shared/metab belongs to another account (uid 502)",
        ]
        let calls = Recorder<String>()
        let report = await RuntimeDiscovery.discover(machine.discovery(calls: calls))
        #expect(report.setup == nil)
        #expect(calls.all.allSatisfy { $0.hasPrefix("/bin/zsh ") }, "\(calls.all)")
        #expect(report.tried.filter { $0.result != .missing }.map(\.result) == [
            .untrusted(shared), .untrusted("/srv/shared/metab belongs to another account (uid 502)"),
        ])
    }

    /// A component whose security information or access control list could not be read is
    /// refused, not run.
    @Test func anUninspectableCandidateIsNotRun() async {
        var machine = Machine()
        machine.executables = homebrewTools.union(["/Volumes/Home/.local/bin/metab", "/opt/homebrew/bin/metab"])
        machine.versions = ["/Volumes/Home/.local/bin/metab": "metab \(MetabRequirement.minimum)", "/opt/homebrew/bin/metab": "metab \(MetabRequirement.minimum)"]
        machine.refused = [
            "/Volumes/Home/.local/bin/metab":
                "/Volumes/Home/.local/bin has an access control list that could not be read (Permission denied)",
        ]
        let calls = Recorder<String>()
        let report = await RuntimeDiscovery.discover(machine.discovery(calls: calls))
        #expect(report.setup?.runtime.executable == "/opt/homebrew/bin/metab")
        #expect(calls.all.filter { $0.hasSuffix("--version") } == ["/opt/homebrew/bin/metab --color never --version"])
        #expect(report.tried.first?.result == .untrusted(
            "/Volumes/Home/.local/bin has an access control list that could not be read (Permission denied)"))
    }

    /// The live check reads the file system: a candidate in a folder its group can change
    /// is refused, and the command runner never sees it.
    @Test func theLiveCheckRefusesACandidateInAGroupWritableFolder() async throws {
        let directory = try temporaryDirectory()
        defer { try? FileManager.default.removeItem(at: directory) }
        let bin = directory.appending(path: "bin").path(percentEncoded: false)
        try FileManager.default.createDirectory(atPath: bin, withIntermediateDirectories: true)
        let metab = bin + "/metab"
        try Data("#!/bin/sh\necho metab \(MetabRequirement.minimum)\n".utf8).write(to: URL(filePath: metab))
        chmod(metab, 0o755)
        chmod(bin, 0o775)
        let ran = Recorder<String>()
        let env = DiscoveryEnvironment(
            home: directory.path(percentEncoded: false), environment: [:], saved: nil, shell: nil,
            isExecutable: FileChecks.isExecutableFile, canonicalPath: FileChecks.canonicalPath,
            run: { spec, _ in
                ran.append(spec.executable)
                return CommandResult(status: 0, output: ["metab \(MetabRequirement.minimum)"])
            })
        let result = await RuntimeDiscovery.validate(metab, env, source: .loginShell)
        guard case .untrusted(let reason) = result else {
            Issue.record("expected a refusal, got \(result)")
            return
        }
        #expect(reason.contains("can be changed by its group"))
        #expect(ran.all.isEmpty)
        chmod(bin, 0o755)
        #expect(await RuntimeDiscovery.validate(metab, env, source: .loginShell) == .valid(version: MetabRequirement.minimum))
        #expect(ran.all == [metab])
    }

    /// A runtime saved by an earlier search is found by the app too; one the user chose is
    /// run as chosen, whatever its folder, as Choose metab… runs it.
    @Test func aSavedRuntimeIsCheckedUnlessTheUserChoseIt() async {
        var machine = Machine()
        machine.executables = homebrewTools.union(["/opt/homebrew/bin/metab"])
        machine.versions = ["/opt/homebrew/bin/metab": "metab \(MetabRequirement.minimum)"]
        machine.refused = ["/opt/homebrew/bin/metab": shared]
        machine.saved = Runtime(executable: "/opt/homebrew/bin/metab", version: MetabRequirement.minimum, source: .homebrew)
        let calls = Recorder<String>()
        let found = await RuntimeDiscovery.discover(machine.discovery(calls: calls))
        #expect(found.setup == nil)
        #expect(!calls.all.contains { $0.hasPrefix("/opt/homebrew/bin/metab ") })
        machine.saved?.source = .chosen
        let chosen = await RuntimeDiscovery.discover(machine.discovery(calls: calls))
        #expect(chosen.setup?.runtime.source == .chosen)
        #expect(calls.all.filter { $0.hasPrefix("/opt/homebrew/bin/metab ") }
            == ["/opt/homebrew/bin/metab --color never --version"])
    }

    @Test func aFileTheUserChoseIsValidatedAsChosen() async {
        var machine = Machine()
        machine.executables = ["/srv/shared/metab"]
        machine.versions = ["/srv/shared/metab": "metab \(MetabRequirement.minimum)"]
        machine.refused = ["/srv/shared/metab": "/srv/shared/metab belongs to another account (uid 502)"]
        let env = machine.discovery(calls: Recorder())
        #expect(await RuntimeDiscovery.validate("/srv/shared/metab", env, source: .chosen) == .valid(version: MetabRequirement.minimum))
        #expect(await RuntimeDiscovery.validate("/srv/shared/metab", env) == .untrusted(
            "/srv/shared/metab belongs to another account (uid 502)"), "no source is one the app found")
    }

    /// A launch with a saved runtime runs no `--version`; a saved runtime the app found by
    /// itself that no longer passes the check is not used, so discovery runs and says why.
    @Test func aLaunchDoesNotUseASavedRuntimeThatFailsTheCheck() {
        let settings = RuntimeSettings(defaults: UserDefaults(suiteName: "shellcore-trust-\(UUID().uuidString)")!)
        let homebrew = RuntimeSetup(
            runtime: Runtime(executable: "/opt/homebrew/bin/metab", version: MetabRequirement.minimum, source: .homebrew), tools: ToolPaths())
        settings.save(homebrew)
        let refuse: (String) -> String? = { _ in "/opt/homebrew/bin is writable by its group" }
        #expect(settings.usable(isExecutable: { _ in true }, refusal: refuse) == nil)
        #expect(settings.usable(isExecutable: { _ in true }, refusal: { _ in nil }) == homebrew)
        var chosen = homebrew
        chosen.runtime.source = .chosen
        settings.save(chosen)
        #expect(settings.usable(isExecutable: { _ in true }, refusal: refuse) == chosen)
    }
}

/// Validation ran `metab --version` alone, and `MetabRequirement` counted any 0.12.1
/// development build as the minimum, 0.12.1 then, so a 0.12.1.dev38 built before
/// `--exit-on-eof` passed; every window then failed on click's "No such option:
/// --exit-on-eof" with no remedy (mb-sugi). Validation now runs `metab --exit-on-eof --present --recent
/// --version`, and a `metab` that rejects a flag as an unknown option but answers
/// `--version` alone is too old.
///
/// Review D on #377: the second run started without checking the file's trust again
/// (D1), and any failed probe followed by a working `--version` was called too old,
/// although only an unknown-option rejection of the flag shows that (D2).
@Suite struct ServeFlagValidationTests {
    private let current = "metab \(MetabRequirement.minimum).dev218"
    private let beforeTheFlag = "metab 0.13.0.dev38+5f0c2a1 (+38 commits, 5f0c2a1)"
    /// The app's own environment: validation passes on only the minimal one.
    private let inherited = ["HOME": "/Volumes/Home", "PYTHONPATH": "/src", "VIRTUAL_ENV": "/Volumes/Home/.venv"]

    /// Validates `/opt/metab`, whose runs `answer` decides from their arguments, and
    /// records every run. `isExecutable` and `refusal` are asked before each run.
    private func validate(
        ran: Recorder<LaunchSpec>, source: RuntimeSource = .localBin,
        isExecutable: @escaping @Sendable (String) -> Bool = { _ in true },
        refusal: @escaping @Sendable (String) -> String? = { _ in nil },
        _ answer: @escaping @Sendable ([String]) -> CommandResult
    ) async -> CandidateResult {
        let env = DiscoveryEnvironment(
            home: "/Volumes/Home", environment: inherited, saved: nil, shell: nil,
            isExecutable: isExecutable, canonicalPath: { $0 },
            run: { spec, _ in
                ran.append(spec)
                return answer(spec.arguments)
            },
            refusal: refusal)
        return await RuntimeDiscovery.validate("/opt/metab", env, source: source)
    }

    /// A `metab` that rejects the flag as click does, and answers `--version` alone with
    /// `printed`.
    private static func predatingTheFlag(_ printed: [String]) -> @Sendable ([String]) -> CommandResult {
        { arguments in
            arguments.contains("--color")
                ? CommandResult(status: 2 << 8, output: clickUsageError) : CommandResult(status: 0, output: printed)
        }
    }

    /// A `metab` whose probe ends as `status` with `output`, and that answers `--version`
    /// alone with a current version.
    private func probeEnding(_ status: Int32, _ output: [String]) -> @Sendable ([String]) -> CommandResult {
        let printed = current
        return { arguments in
            arguments.contains("--color")
                ? CommandResult(status: status, output: output) : CommandResult(status: 0, output: [printed])
        }
    }

    @Test func aCurrentBuildAnswersTheProbeInOneRun() async {
        let ran = Recorder<LaunchSpec>()
        let printed = current
        let result = await validate(ran: ran) { _ in CommandResult(status: 0, output: [printed]) }
        #expect(result == .valid(version: "\(MetabRequirement.minimum).dev218"))
        #expect(ran.all.map(\.arguments) == [["--color", "never", "--version"]])
        #expect(ran.all.map(\.environment) == [ChildEnvironment.build(inherited: inherited, toolDirectories: [])])
    }

    /// The flag is the one every server gets, spelled the same.
    @Test func theProbeAsksForTheFlagTheServersGet() {
        #expect(CLIServeLaunch().arguments(serving: URL(filePath: "/tmp/notes/")).contains("--exit-on-eof"))
        #expect(CLIServeLaunch.exitOnEOF == "--exit-on-eof")
    }

    /// A pre-redesign build that rejects `--color` is too old at setup rather than failing
    /// on subcommand invocations later.
    @Test func aBuildWithoutColorIsTooOld() async {
        let ran = Recorder<LaunchSpec>()
        let printed = beforeTheFlag
        let result = await validate(ran: ran) { arguments in
            arguments.contains("--color")
                ? CommandResult(status: 2 << 8, output: clickUsageError) : CommandResult(status: 0, output: [printed])
        }
        #expect(result == .tooOld(version: "0.13.0.dev38+5f0c2a1 (+38 commits, 5f0c2a1)"))
        #expect(ran.all.map(\.arguments) == [["--color", "never", "--version"], ["--version"]])
        #expect(MetabRequirement.requiredFlags == [RuntimeDiscovery.colorFlag])
    }

    /// A probe can reject a required flag even when the candidate reports the minimum version.
    @Test func aDevelopmentBuildFromBeforeTheRedesignIsTooOld() async {
        let ran = Recorder<[String]>()
        let version = "\(MetabRequirement.minimum).dev1"
        let run: CommandRunner.Run = { spec, _ in
            ran.append(spec.arguments)
            if spec.arguments.contains(RuntimeDiscovery.colorFlag) {
                return CommandResult(status: 2 << 8, output: ["Usage: metab [OPTIONS] [ROOT]", "│ No such option: --color │"])
            }
            return CommandResult(status: 0, output: ["metab \(version)"])
        }
        let env = DiscoveryEnvironment(
            home: "/Volumes/Home", environment: [:], saved: nil, shell: nil,
            isExecutable: { _ in true }, canonicalPath: { $0 }, run: run, refusal: { _ in nil })
        #expect(await RuntimeDiscovery.validate("/Volumes/Home/.local/bin/metab", env) == .tooOld(version: version))
        #expect(ran.all == [RuntimeDiscovery.probeArguments, ["--version"]])
        #expect(RuntimeDiscovery.probeArguments == ["--color", "never", "--version"])
        #expect(MetabRequirement.flagShortfall(version) == "incompatible development build")
    }

    @Test func aDevelopmentBuildFromBeforeTheFlagIsTooOld() async {
        let ran = Recorder<LaunchSpec>()
        let result = await validate(ran: ran, Self.predatingTheFlag([beforeTheFlag]))
        #expect(result == .tooOld(version: "0.13.0.dev38+5f0c2a1 (+38 commits, 5f0c2a1)"))
        #expect(ran.all.map(\.arguments) == [["--color", "never", "--version"], ["--version"]])
        // Both runs get the minimal environment a server gets.
        let minimal = ChildEnvironment.build(inherited: inherited, toolDirectories: [])
        #expect(ran.all.map(\.environment) == [minimal, minimal])
        // This captured checkout is now below the floor, so the setup screen names the minimum.
        #expect(MetabRequirement.flagShortfall("0.13.0.dev38+5f0c2a1") == nil)
    }

    /// 0.12.0, the published release, has no flag either; one that answered the probe
    /// would still be too old for its number.
    @Test func zeroTwelveZeroIsStillTooOld() async {
        let rejecting = Recorder<LaunchSpec>()
        #expect(await validate(ran: rejecting, Self.predatingTheFlag(["metab 0.12.0"])) == .tooOld(version: "0.12.0"))
        #expect(rejecting.count == 2)
        let answering = Recorder<LaunchSpec>()
        #expect(await validate(ran: answering) { _ in CommandResult(status: 0, output: ["metab 0.12.0"]) }
            == .tooOld(version: "0.12.0"))
        #expect(answering.count == 1)
        #expect(MetabRequirement.flagShortfall("0.12.0") == nil)
    }

    /// The flag is rejected as an unknown option only when the probe exits 2 and names it.
    /// `status` is a raw wait status: a 2 there is SIGINT, not exit status 2.
    @Test func onlyExitTwoNamingTheFlagIsARejectionOfIt() {
        #expect(RuntimeDiscovery.rejectsServeFlag(CommandResult(status: 2 << 8, output: clickUsageError)))
        #expect(RuntimeDiscovery.rejectsServeFlag(CommandResult(status: 2 << 8, output: ["Error: --color"])))
        #expect(!RuntimeDiscovery.rejectsServeFlag(CommandResult(status: 2, output: clickUsageError)))
        #expect(!RuntimeDiscovery.rejectsServeFlag(CommandResult(status: 1 << 8, output: clickUsageError)))
        #expect(!RuntimeDiscovery.rejectsServeFlag(
            CommandResult(status: 2 << 8, output: ["Error: No such option: --x"])))
        #expect(!RuntimeDiscovery.rejectsServeFlag(CommandResult(status: nil, output: clickUsageError, timedOut: true)))
    }

    /// D2: a current build whose probe fails for another reason, as an import does in the
    /// middle of an upgrade, is refused with the probe's own output, and is not called old
    /// because `--version` alone works.
    @Test func aProbeThatFailsOtherwiseIsRejectedWithItsOwnOutputAndNothingMoreRuns() async {
        let ran = Recorder<LaunchSpec>()
        let result = await validate(ran: ran, probeEnding(1 << 8, [
            "Traceback (most recent call last):", "ImportError: cannot import name 'serve' from 'metabrowser.cli'",
        ]))
        #expect(result == .rejected("did not respond to version check"))
        #expect(ran.all.map(\.arguments) == [["--color", "never", "--version"]])
    }

    /// D2: exit status 2 for another usage error, the flag named by another status, and a
    /// probe ended by a signal are each refused without a second run.
    @Test func otherProbeFailuresAreRejectedWithoutASecondRun() async {
        let cases: [(Int32, [String])] = [
            (2 << 8, ["Usage: metab [OPTIONS] [ROOT]", "Error: Got unexpected extra argument (x)"]),
            (1 << 8, ["RuntimeError: --color needs a pipe"]),
            (SIGSEGV, ["Fatal Python error: Segmentation fault"]),
            (SIGINT, clickUsageError),
            (SIGKILL, []),
        ]
        for (status, output) in cases {
            let ran = Recorder<LaunchSpec>()
            #expect(await validate(ran: ran, probeEnding(status, output)) == .rejected("did not respond to version check"))
            #expect(ran.count == 1)
        }
    }

    /// After a genuine rejection of the flag, a failed `--version` alone is rejected cleanly.
    @Test func whenTheSecondRunFailsTheRejectionNamesIt() async {
        let broken = await validate(ran: Recorder()) { arguments in
            arguments.contains("--color")
                ? CommandResult(status: 2 << 8, output: clickUsageError)
                : CommandResult(status: 1 << 8, output: ["Traceback (most recent call last):", "ImportError: plain"])
        }
        #expect(broken == .rejected("did not respond to version check"))
        let unreadable = await validate(ran: Recorder(), Self.predatingTheFlag(["metab soon"]))
        #expect(unreadable == .rejected("printed an unreadable version: soon"))
        let silent = await validate(ran: Recorder(), Self.predatingTheFlag([]))
        #expect(silent == .rejected("did not respond to version check"))
        let plainTimesOut = Recorder<LaunchSpec>()
        let stalled = await validate(ran: plainTimesOut) { arguments in
            arguments.contains("--color")
                ? CommandResult(status: 2 << 8, output: clickUsageError)
                : CommandResult(status: nil, output: [], timedOut: true)
        }
        #expect(stalled == .rejected("--version did not finish within \(RuntimeDiscovery.versionTimeout)"))
        #expect(plainTimesOut.count == 2)
    }

    /// A probe that did not finish is rejected as before, and nothing more runs.
    @Test func aProbeThatTimesOutOrCannotStartRunsNothingMore() async {
        let timedOut = Recorder<LaunchSpec>()
        #expect(await validate(ran: timedOut) { _ in CommandResult(status: nil, output: [], timedOut: true) }
            == .rejected("--version did not finish within \(RuntimeDiscovery.versionTimeout)"))
        #expect(timedOut.all.map(\.arguments) == [["--color", "never", "--version"]])
        let unstarted = Recorder<LaunchSpec>()
        #expect(await validate(ran: unstarted) { _ in CommandResult(status: nil, output: [], launchError: "EACCES") }
            == .rejected("could not run: EACCES"))
        #expect(unstarted.count == 1)
    }

    /// D1: the file is checked again before the second run, as before the first. One that
    /// another account can change by the time the probe ends, or that is gone, is not run
    /// again; a file the user chose is run as chosen.
    @Test func theSecondRunIsCheckedAgainFirst() async {
        let shared = "/opt is writable by its group"
        let refusedLater = Recorder<LaunchSpec>()
        let untrusted = await validate(
            ran: refusedLater, refusal: { _ in refusedLater.count > 0 ? shared : nil },
            Self.predatingTheFlag([beforeTheFlag]))
        #expect(untrusted == .untrusted(shared))
        #expect(refusedLater.all.map(\.arguments) == [["--color", "never", "--version"]])

        let removedLater = Recorder<LaunchSpec>()
        let missing = await validate(
            ran: removedLater, isExecutable: { _ in removedLater.count == 0 }, Self.predatingTheFlag([beforeTheFlag]))
        #expect(missing == .missing)
        #expect(removedLater.count == 1)

        let chosen = Recorder<LaunchSpec>()
        let asChosen = await validate(
            ran: chosen, source: .chosen, refusal: { _ in chosen.count > 0 ? shared : nil },
            Self.predatingTheFlag([beforeTheFlag]))
        #expect(asChosen == .tooOld(version: "0.13.0.dev38+5f0c2a1 (+38 commits, 5f0c2a1)"))
        #expect(chosen.count == 2)
    }

    /// D1 with the live check: the candidate's folder becomes writable by its group while
    /// its probe runs, and `ExecutableTrust` refuses the second run.
    @Test func aFolderMadeGroupWritableDuringTheProbeStopsTheSecondRun() async throws {
        let directory = try temporaryDirectory()
        defer { try? FileManager.default.removeItem(at: directory) }
        let bin = directory.appending(path: "bin").path(percentEncoded: false)
        try FileManager.default.createDirectory(atPath: bin, withIntermediateDirectories: true)
        chmod(bin, 0o755)
        let metab = bin + "/metab"
        try Data("#!/bin/sh\n".utf8).write(to: URL(filePath: metab))
        chmod(metab, 0o755)
        #expect(ExecutableTrust.refusal(metab) == nil, "the check below would prove nothing")
        let ran = Recorder<LaunchSpec>()
        let env = DiscoveryEnvironment(
            home: directory.path(percentEncoded: false), environment: [:], saved: nil, shell: nil,
            isExecutable: FileChecks.isExecutableFile, canonicalPath: FileChecks.canonicalPath,
            run: { spec, _ in
                ran.append(spec)
                chmod(bin, 0o775)  // its group can now change what is in it
                return CommandResult(status: 2 << 8, output: clickUsageError)
            })
        let result = await RuntimeDiscovery.validate(metab, env, source: .loginShell)
        guard case .untrusted(let reason) = result else {
            Issue.record("expected a refusal, got \(result)")
            return
        }
        #expect(reason.contains("can be changed by its group"))
        #expect(ran.count == 1)
    }

    /// The machine the defect was found on: uv's tool directory holds the old build, and
    /// discovery goes on to a `metab` that has the flag.
    @Test func discoveryPassesOverABuildFromBeforeTheFlag() async {
        var machine = Machine()
        let local = "/Volumes/Home/.local/bin/metab"
        machine.executables = homebrewTools.union([local, "/opt/homebrew/bin/metab"])
        machine.versions = [local: beforeTheFlag, "/opt/homebrew/bin/metab": current]
        machine.predatingFlag = [local]
        let calls = Recorder<String>()
        let report = await RuntimeDiscovery.discover(machine.discovery(calls: calls))
        #expect(report.setup?.runtime == Runtime(
            executable: "/opt/homebrew/bin/metab", version: "\(MetabRequirement.minimum).dev218",
            source: .homebrew))
        #expect(report.tried.map(\.result) == [
            .tooOld(version: "0.13.0.dev38+5f0c2a1 (+38 commits, 5f0c2a1)"),
            .valid(version: "\(MetabRequirement.minimum).dev218"),
        ])
        #expect(calls.all == [
            local + " --color never --version", local + " --version",
            "/opt/homebrew/bin/metab --color never --version",
        ])
        // With only the old checkout, the first-run screen explains the current minimum.
        machine.executables.remove("/opt/homebrew/bin/metab")
        let alone = await RuntimeDiscovery.discover(machine.discovery(calls: Recorder()))
        #expect(alone.setup == nil)
        let guide = SetupGuide(
            tried: alone.tried, binDirectory: "/Volumes/Home/.local/bin", home: "/Volumes/Home")
        #expect(guide.notices.first?.contains(
            "~/.local/bin/metab is metab 0.13.0.dev38+5f0c2a1. It is incompatible: the app needs \(MetabRequirement.minimum) or later.") == true)
    }

    /// Validates a script written to a fresh folder through the app's command runner, and
    /// returns the result with what each run printed and how it ended.
    private func validateScript(_ body: String) async throws -> (CandidateResult, [CommandResult]) {
        let directory = try temporaryDirectory()
        defer { try? FileManager.default.removeItem(at: directory) }
        let metab = directory.appending(path: "metab").path(percentEncoded: false)
        try Data(("#!/bin/sh\n" + body).utf8).write(to: URL(filePath: metab))
        chmod(metab, 0o755)
        let results = Recorder<CommandResult>()
        let env = DiscoveryEnvironment(
            home: directory.path(percentEncoded: false), environment: ProcessInfo.processInfo.environment,
            saved: nil, shell: nil, isExecutable: FileChecks.isExecutableFile, canonicalPath: FileChecks.canonicalPath,
            run: { spec, limit in
                let result = await CommandRunner.live(spec, limit)
                results.append(result)
                return result
            },
            refusal: { _ in nil })
        let result = await RuntimeDiscovery.validate(metab, env)
        return (result, results.all)
    }

    /// The same checks against real processes: scripts that answer from their own stderr
    /// and exit status, through the app's command runner. One rejects the flag as the
    /// measured old build does; the other prints the same lines and is then killed, which
    /// is no rejection of the flag, whatever it printed.
    @Test func realProcessesAreJudgedByHowTheyEnd() async throws {
        // Each line single-quoted for the shell, with its own quotes closed and escaped.
        let usage = clickUsageError.map { "'" + $0.replacingOccurrences(of: "'", with: #"'\''"#) + "'" }
            .joined(separator: " ")
        let (old, oldRuns) = try await validateScript("""
            for argument in "$@"; do
              if [ "$argument" = --color ]; then printf '%s\\n' \(usage) >&2; exit 2; fi
            done
            echo "\(beforeTheFlag)"

            """)
        #expect(old == .tooOld(version: "0.13.0.dev38+5f0c2a1 (+38 commits, 5f0c2a1)"))
        let probe = try #require(oldRuns.first)
        #expect(probe.status.map(ExitStatus.init(waitStatus:)) == .exited(2))
        #expect(probe.output == clickUsageError)
        #expect(oldRuns.count == 2)

        let (killed, killedRuns) = try await validateScript("""
            for argument in "$@"; do
              if [ "$argument" = --color ]; then printf '%s\\n' \(usage) >&2; kill -KILL $$; fi
            done
            echo "\(beforeTheFlag)"

            """)
        #expect(killed == .rejected("did not respond to version check"))
        #expect(killedRuns.first?.status.map(ExitStatus.init(waitStatus:)) == .signaled(SIGKILL))
        #expect(killedRuns.count == 1)
    }
}

/// The stand-ins `scripts/check-setup-flows.sh old-metab` installs as `~/.local/bin/metab`
/// (`scripts/setup-check`), copied as it copies them and run through `validate` and the
/// app's command runner, so they answer whatever the app's check asks. They answered only
/// a first argument of `--version` after the check had put its flags before `--version`
/// (`RuntimeDiscovery.probeArguments`): the 0.12.0 stand-in was rejected as broken rather than too old, and the upgrade wrapper
/// passed the check through to the real `metab`, so no restart was offered (mb-jeb5).
@Suite struct SetupCheckStandInTests {
    /// Copies `name` from `scripts/setup-check` into a fresh folder as `metab`, mode 0755,
    /// with `beside` as further scripts in that folder, and returns the folder.
    private func install(_ name: String, beside: [String: String] = [:]) throws -> URL {
        let package = URL(filePath: #filePath).deletingLastPathComponent().deletingLastPathComponent()
            .deletingLastPathComponent()
        let directory = try temporaryDirectory()
        let metab = directory.appending(path: "metab")
        try Data(contentsOf: package.appending(path: "scripts/setup-check/\(name)")).write(to: metab)
        chmod(metab.path(percentEncoded: false), 0o755)
        for (file, body) in beside {
            let url = directory.appending(path: file)
            try Data(("#!/bin/sh\n" + body).utf8).write(to: url)
            chmod(url.path(percentEncoded: false), 0o755)
        }
        return directory
    }

    /// `validate` on the installed `metab`, with the account's real trust check, and every
    /// run's arguments and result.
    private func validate(_ directory: URL) async -> (CandidateResult, [[String]], [CommandResult]) {
        let metab = directory.appending(path: "metab").path(percentEncoded: false)
        let ran = Recorder<[String]>()
        let results = Recorder<CommandResult>()
        let env = DiscoveryEnvironment(
            home: directory.path(percentEncoded: false), environment: ProcessInfo.processInfo.environment,
            saved: nil, shell: nil, isExecutable: FileChecks.isExecutableFile, canonicalPath: FileChecks.canonicalPath,
            run: { spec, limit in
                ran.append(spec.arguments)
                let result = await CommandRunner.live(spec, limit)
                results.append(result)
                return result
            })
        let result = await RuntimeDiscovery.validate(metab, env, source: .localBin)
        return (result, ran.all, results.all)
    }

    /// Runs the installed `metab` as the app starts a server, in a server's environment.
    private func serve(_ directory: URL) async -> CommandResult {
        let metab = directory.appending(path: "metab").path(percentEncoded: false)
        let spec = LaunchSpec(
            executable: metab, arguments: CLIServeLaunch().arguments(serving: URL(filePath: "/tmp/notes/")),
            environment: ChildEnvironment.build(inherited: ProcessInfo.processInfo.environment, toolDirectories: []))
        return await CommandRunner.live(spec, .seconds(20))
    }

    /// Too old for its number, after refusing the flag as the measured old build does; and
    /// no server starts from it.
    @Test func theOldStandInIsTooOldAsMetab0120Is() async throws {
        let directory = try install("metab-0.12.0")
        defer { try? FileManager.default.removeItem(at: directory) }
        let (result, ran, results) = await validate(directory)
        #expect(result == .tooOld(version: "0.12.0"))
        #expect(ran == [RuntimeDiscovery.probeArguments, ["--version"]])
        let probe = try #require(results.first)
        #expect(probe.status.map(ExitStatus.init(waitStatus:)) == .exited(2))
        #expect(probe.output == clickUsageError)
        let server = await serve(directory)
        #expect(server.status.map(ExitStatus.init(waitStatus:)) != .exited(0))
    }

    /// The wrapper answers the version probe and forwards every server argument to the checkout.
    @Test func theUpgradeWrapperReportsItsVersionAndServesThroughTheCheckout() async throws {
        let directory = try install("metab-upgraded", beside: [
            "metab-checkout": #"echo "metab 0.13.0.dev1"; for argument in "$@"; do echo "argument $argument"; done"#
                + "\n",
        ])
        defer { try? FileManager.default.removeItem(at: directory) }
        let (result, ran, _) = await validate(directory)
        #expect(result == .valid(version: "1.0.0"))
        #expect(ran == [RuntimeDiscovery.probeArguments])
        let server = await serve(directory)
        #expect(server.status.map(ExitStatus.init(waitStatus:)) == .exited(0))
        #expect(server.output == ["metab 0.13.0.dev1"]
            + CLIServeLaunch().arguments(serving: URL(filePath: "/tmp/notes/")).map { "argument " + $0 })
    }
}
