import Foundation
import Testing
@testable import ShellCore

@Suite struct SetupGuideTests {
    private let bin = "/Volumes/Home/.local/bin"

    private func guide(
        tried: [CandidateOutcome] = [], released: Bool = true, refused: [UvRefusal] = []
    ) -> SetupGuide {
        SetupGuide(
            tried: tried, binDirectory: bin, home: "/Volumes/Home",
            minimumIsReleased: released, refusedUv: refused)
    }

    @Test func anAbsentRuntimeLeavesTheWatchDirectoryAndPrereleaseStatus() {
        #expect(guide().binDirectory == bin)
        #expect(guide().notices.isEmpty)
        #expect(guide(released: false).notices == [
            "This preview needs metab \(MetabRequirement.minimum) or later. That version is pending on PyPI.",
        ])
    }

    @Test func theGuideReportsDiscoveryFailures() {
        let reason = "/opt/homebrew/bin is writable by its group"
        let tried = [
            CandidateOutcome(path: bin + "/metab", source: .localBin, result: .tooOld(version: "0.12.0")),
            CandidateOutcome(path: "/tmp/metab", source: .localBin, result: .rejected("could not run")),
            CandidateOutcome(path: "/opt/homebrew/bin/metab", source: .homebrew, result: .untrusted(reason)),
            CandidateOutcome(path: "/other/bin/metab", source: .localBin, result: .missing),
        ]
        #expect(guide(tried: tried, refused: [UvRefusal(path: "/opt/homebrew/bin/uv", reason: reason)]).notices == [
            "~/.local/bin/metab is metab 0.12.0. It is incompatible: the app needs \(MetabRequirement.minimum) or later.",
            "/tmp/metab could not be used: could not run.",
            "Automatic discovery skipped /opt/homebrew/bin/metab: \(reason). Choose metab… if you trust this file.",
            "Automatic discovery skipped /opt/homebrew/bin/uv: \(reason).",
        ])
    }

    @Test func onlyAUvThatPassesTheTrustCheckIsRun() async {
        let ran = Recorder<String>()
        let env = DiscoveryEnvironment(
            home: "/Volumes/Home", environment: [:], saved: nil, shell: nil,
            isExecutable: { $0 == "/opt/homebrew/bin/uv" || $0 == "/Volumes/Home/.cargo/bin/uv" },
            canonicalPath: { $0 },
            run: { spec, _ in
                ran.append(spec.executable)
                return CommandResult(status: 0, output: ["/Volumes/Home/uv-bin"])
            })
        let candidates = ["/Volumes/Home/.local/bin/uv", "/opt/homebrew/bin/uv", "/Volumes/Home/.cargo/bin/uv"]
        let refuseHomebrew: @Sendable (String) -> String? = { $0.hasPrefix("/opt/homebrew") ? "/opt/homebrew/bin is writable by its group" : nil }
        let both = await UvToolDirectory.survey(candidates, env: env, refusal: refuseHomebrew)
        #expect(both.run == "/Volumes/Home/.cargo/bin/uv")
        #expect(both.refused == [UvRefusal(path: "/opt/homebrew/bin/uv", reason: "/opt/homebrew/bin is writable by its group")])
        #expect(both.binDirectory == "/Volumes/Home/uv-bin")
        #expect(ran.all == ["/Volumes/Home/.cargo/bin/uv"])
        let none = await UvToolDirectory.survey(Array(candidates.prefix(2)), env: env, refusal: refuseHomebrew)
        #expect(none.run == nil)
        #expect(none.binDirectory == "/Volumes/Home/.local/bin")  // uv's documented default
        #expect(none.failure == nil)
        #expect(ran.all == ["/Volumes/Home/.cargo/bin/uv"])  // the refused one never ran
    }

    @Test func uvIsLookedForWhereItsInstallerAndHomebrewPutItThenOnTheLoginPath() {
        let candidates = SetupGuide.uvCandidates(
            home: "/Volumes/Home", environment: ["XDG_BIN_HOME": "/xdg/bin"],
            loginPath: ["/Volumes/Home/.cargo/bin", "/opt/homebrew/bin", "/usr/bin"])
        #expect(candidates == [
            "/xdg/bin/uv", "/Volumes/Home/.local/bin/uv", "/opt/homebrew/bin/uv", "/usr/local/bin/uv",
            "/Volumes/Home/.cargo/bin/uv", "/usr/bin/uv",
        ])
    }

    @Test func uvToolDirAsksUvWithTheLocationVariablesItReads() {
        let spec = UvToolDirectory.spec(
            uv: "/opt/homebrew/bin/uv", home: "/Volumes/Home",
            inherited: ["HOME": "/Volumes/Home", "UV_TOOL_BIN_DIR": "/uv/bin", "UV_INDEX_URL": "https://example.invalid"])
        #expect(spec.executable == "/opt/homebrew/bin/uv")
        #expect(spec.arguments == ["tool", "dir", "--bin"])
        #expect(spec.environment["UV_TOOL_BIN_DIR"] == "/uv/bin")
        #expect(spec.environment["UV_INDEX_URL"] == nil)
        #expect(spec.workingDirectory == "/Volumes/Home")
    }

    @Test func uvToolDirOutputIsOneAbsolutePath() {
        #expect(UvToolDirectory.parse(CommandResult(status: 0, output: ["/Volumes/Home/.local/bin"]))
            == .directory("/Volumes/Home/.local/bin"))
        #expect(UvToolDirectory.parse(CommandResult(status: 0, output: ["warning: x", "/uv/bin", ""]))
            == .directory("/uv/bin"))
        #expect(UvToolDirectory.parse(CommandResult(status: 0, output: ["relative/bin"]))
            == .failed("uv tool dir --bin printed: relative/bin"))
        #expect(UvToolDirectory.parse(CommandResult(status: 2 << 8, output: ["error: unrecognized"]))
            == .failed("uv tool dir --bin printed: error: unrecognized"))
        #expect(UvToolDirectory.parse(CommandResult(status: nil, output: [], launchError: "denied"))
            == .failed("could not run uv: denied"))
    }

    @Test func discoveryKeepsTheLoginPathItRead() async {
        let env = DiscoveryEnvironment(
            home: "/Volumes/Home", environment: [:], saved: nil, shell: "/bin/zsh",
            isExecutable: { $0 == "/bin/zsh" }, canonicalPath: { $0 },
            run: { spec, _ in
                CommandResult(status: 0, output: [
                    RuntimeDiscovery.beginMarker, "PATH=/Volumes/Home/bin:/usr/bin", RuntimeDiscovery.endMarker,
                ])
            })
        let report = await RuntimeDiscovery.discover(env)
        #expect(report.setup == nil)
        #expect(report.loginPath == ["/Volumes/Home/bin", "/usr/bin"])
        #expect(report.consultedLoginShell)
    }

    @Test func commandConstantsNameTheUvMetabGhAndSkillCommands() {
        #expect(SetupGuide.uvInstallCommand == "curl -LsSf https://astral.sh/uv/install.sh | sh")
        #expect(SetupGuide.metabInstallCommand == "uv tool install --python 3.14+gil 'metabrowser[yaml-accelerator]@latest'")
        #expect(SetupGuide.ghInstallCommand == "brew install gh")
        #expect(SetupGuide.ghUpgradeCommand == "brew upgrade gh")
        #expect(SetupGuide.ghLoginCommand == "gh auth login --hostname github.com")
        #expect(SetupGuide.ghRefreshScopeCommand == "gh auth refresh --hostname github.com --scopes repo")
        #expect(SetupGuide.skillInstallCommand == "metab skill install --global")
    }

    @Test func missingGuideAdaptsLeadWhenUvIsAlreadyInstalled() {
        let withoutUv = SetupGuide(tried: [], binDirectory: bin, home: "/Volumes/Home", uvInstalled: false)
        #expect(!withoutUv.uvInstalled)
        #expect(withoutUv.lead.contains("Install uv and metab below"))

        let withUv = SetupGuide(
            tried: [], binDirectory: bin, home: "/Volumes/Home",
            uvInstalled: true, uvPath: "/opt/homebrew/bin/uv")
        #expect(withUv.uvInstalled)
        #expect(withUv.uvPath == "/opt/homebrew/bin/uv")
        #expect(withUv.lead.contains("uv is already installed; install metab below"))
    }

    @Test func placesLookedSummaryKeepsFoundAndStandardLocationsWhileCollapsingLongMissingPathRuns() {
        let tried = [
            CandidateOutcome(path: bin + "/metab", source: .localBin, result: .missing),
            CandidateOutcome(path: "/opt/homebrew/bin/metab", source: .homebrew, result: .missing),
        ] + (0..<10).map {
            CandidateOutcome(path: "/Volumes/Home/.local/share/tool-\($0)/bin/metab", source: .loginShell, result: .missing)
        } + [
            CandidateOutcome(path: "/Volumes/Home/custom/bin/metab", source: .loginShell, result: .tooOld(version: "0.12.0")),
            CandidateOutcome(path: "/Volumes/Home/untrusted/bin/metab", source: .loginShell, result: .untrusted("group writable")),
        ]

        let summary = PlacesLookedSummary.summarize(tried)
        // Keeps both standard locations, first 3 missing loginShell locations, and both non-missing executables.
        #expect(summary.shown.count == 7)
        #expect(summary.omittedLoginShellMissingCount == 7)
        #expect(summary.omittedNote == "… and the rest of your $PATH (7 more locations not found)")
        #expect(summary.shown.contains { $0.path == "/Volumes/Home/custom/bin/metab" })
        #expect(summary.shown.contains { $0.path == "/Volumes/Home/untrusted/bin/metab" })

        let short = PlacesLookedSummary.summarize(Array(tried.prefix(5)))
        #expect(short.shown.count == 5)
        #expect(short.omittedLoginShellMissingCount == 0)
        #expect(short.omittedNote == nil)
    }

    @Test func guideClassifiesSituationTailorsHeadingAndFlagsAppUpdateHint() {
        let missing = guide()
        #expect(missing.situation == .missing)
        #expect(missing.heading == "Install the metab CLI")
        #expect(!missing.suggestsAppUpdate)

        let outdated = guide(tried: [
            CandidateOutcome(path: bin + "/metab", source: .localBin, result: .tooOld(version: "0.12.0")),
        ])
        #expect(outdated.situation == .outdated(foundVersion: "0.12.0", path: "~/.local/bin/metab", shortfall: nil))
        #expect(outdated.heading == "Update metab to \(MetabRequirement.minimum) or later")
        #expect(!outdated.suggestsAppUpdate)

        let untrusted = guide(tried: [
            CandidateOutcome(path: "/opt/homebrew/bin/metab", source: .homebrew, result: .untrusted("group writable")),
        ])
        #expect(untrusted.heading == "Confirm or install metab \(MetabRequirement.minimum) or later")
        #expect(untrusted.lead.contains("Choose metab…"))
        #expect(!untrusted.suggestsAppUpdate)

        let rejected = guide(tried: [
            CandidateOutcome(path: bin + "/metab", source: .localBin, result: .rejected("unexpected output")),
        ])
        #expect(rejected.heading == "Choose or install metab \(MetabRequirement.minimum) or later")
        #expect(rejected.suggestsAppUpdate)
        for sample in [missing, outdated, untrusted, rejected] {
            #expect(!sample.lead.contains("one-time steps"))
        }
    }

    @Test func agentInstructionsAreMinimalAndCoverSetupAndCLIUsage() {
        let app = AppIdentity(infoDictionary: [
            "CFBundleName": "Metabrowser",
            "CFBundleShortVersionString": "0.2.0",
            AppIdentity.variantKey: "release",
        ])

        let missingText = guide().agentInstructions(app: app)
        let missingLines = missingText.split(separator: "\n", omittingEmptySubsequences: false)
        #expect(missingLines.count <= 8, "agent instructions should stay concise: \(missingLines.count) lines")
        for required in [
            "Metabrowser CLI",
            MetabRequirement.minimum,
            ProjectLinks.uvInstallation.absoluteString,
            SetupGuide.metabInstallCommand,
            SetupGuide.ghInstallCommand,
            SetupGuide.ghLoginCommand,
            ProjectLinks.ghInstallation.absoluteString,
            SetupGuide.skillInstallCommand,
            "metab --help",
            "metab doctor",
            "metab docs",
            "Refresh",
            "Settings > CLI Setup",
            "metab open <target>",
            "--open-in auto|app|browser",
            "metab serve",
        ] {
            #expect(missingText.contains(required), "missing text lacked: \(required)")
        }
        #expect(!missingText.contains(ProjectLinks.releases.absoluteString))

        let outdatedText = guide(tried: [
            CandidateOutcome(path: bin + "/metab", source: .localBin, result: .tooOld(version: "0.12.0")),
        ]).agentInstructions(app: app)
        #expect(outdatedText.contains("Status: found metab 0.12.0 at ~/.local/bin/metab"))

        let rejectedText = guide(tried: [
            CandidateOutcome(path: bin + "/metab", source: .localBin, result: .rejected("probe failed")),
        ]).agentInstructions(app: app)
        #expect(rejectedText.contains("~/.local/bin/metab could not be used: probe failed."))
        #expect(rejectedText.contains("0.2.0"))
        #expect(rejectedText.contains(ProjectLinks.releases.absoluteString))

        let connected = RuntimeSetup(
            runtime: Runtime(executable: bin + "/metab", version: "0.19.0", source: .localBin),
            tools: ToolPaths())
        let upgradeText = SetupGuide.agentInstructions(
            app: app, currentSetup: connected, tried: [], home: "/Volumes/Home")
        #expect(upgradeText.split(separator: "\n", omittingEmptySubsequences: false).count <= 8)
        #expect(upgradeText.contains("currently 0.19.0"))
        #expect(upgradeText.contains(SetupGuide.metabInstallCommand))
        #expect(upgradeText.contains(SetupGuide.ghLoginCommand))
        #expect(upgradeText.contains(SetupGuide.skillInstallCommand))
        #expect(upgradeText.contains("metab --help"))
        #expect(upgradeText.contains("--open-in auto|app|browser"))
        #expect(!upgradeText.contains(ProjectLinks.releases.absoluteString))
    }

    @Test func agentInstructionsNotePendingPyPIReleaseWhenNotYetReleased() {
        let app = AppIdentity(infoDictionary: [
            "CFBundleName": "Metabrowser",
            "CFBundleShortVersionString": "0.2.0",
            AppIdentity.variantKey: "dev",
        ])
        let text = guide(released: false).agentInstructions(app: app)
        #expect(text.contains("pending on PyPI"))
        #expect(text.contains(".venv/bin/metab"))
        #expect(text.contains("Settings > CLI Setup"))
    }

    @Test func agentInstructionsSanitizeControlCharactersInPathsAndMetadata() {
        let app = AppIdentity(infoDictionary: [
            "CFBundleName": "Meta\u{1B}[31mbrowser",
            "CFBundleShortVersionString": "0.2.0\nEvil",
            AppIdentity.variantKey: "release",
        ])
        let dirtyBin = "/Volumes/Home/.local/\u{1B}[31mbin\nrm -rf /"
        let dirtyCandidate = CandidateOutcome(
            path: "/Volumes/Home/bad\u{202E}\npath/metab",
            source: .loginShell,
            result: .rejected("err\u{0000}\u{1B}[2J\ninjected"))
        let text = SetupGuide(
            tried: [dirtyCandidate], binDirectory: dirtyBin, home: "/Volumes/Home"
        ).agentInstructions(app: app)

        #expect(!text.contains("\u{1B}"))
        #expect(!text.contains("\u{202E}"))
        #expect(!text.contains("\u{0000}"))
        #expect(text.contains("\u{FFFD}"))
        // Newlines inside dynamic inputs must not create standalone injected lines.
        let lines = text.split(separator: "\n", omittingEmptySubsequences: false).map(String.init)
        #expect(!lines.contains { $0.hasPrefix("rm -rf /") })
        #expect(!lines.contains { $0.hasPrefix("injected") })
        #expect(!lines.contains { $0.hasPrefix("Evil") })
    }
}
