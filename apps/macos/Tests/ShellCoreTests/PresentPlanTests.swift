import Darwin
import Foundation
import Testing
@testable import ShellCore

/// A wait status for `code`, as `ExitStatus` decodes one.
nonisolated private func exited(_ code: Int32) -> Int32 { code << 8 }

nonisolated private func result(_ output: [String], code: Int32 = 0) -> CommandResult {
    CommandResult(status: exited(code), output: output)
}

private func lines(_ text: String) -> [String] {
    text.split(separator: "\n", omittingEmptySubsequences: false).map(String.init)
}

private func answer(_ json: String, code: Int32 = 0) -> PresentAnswer {
    PresentDryRun.answer(result(lines(json), code: code))
}

private let repository = URL(string: "https://github.com/jlevy/tbd")!

/// What `metab LINK --present --dry-run --format json` prints, copied from #540's `metab`
/// (`json.dumps(…, indent=2)`), with its exit status. `LiveMetabTests` runs the real
/// command for each kind, so these stay what it prints.
private nonisolated enum Fixture {
    static let pullRequest = """
        {
          "kind": "pull-request",
          "is_root": false,
          "root": "https://github.com/jlevy/tbd",
          "page": "/pull/12",
          "handoff": [
            "https://github.com/jlevy/tbd/pull/12"
          ],
          "refusal": null
        }
        """
    /// A ref with a `/` in it: only the mirror knows where it ends, so `page` is null.
    static let fileOnABranchWithASlash = """
        {
          "kind": "file",
          "is_root": false,
          "root": "https://github.com/jlevy/tbd",
          "page": null,
          "handoff": [
            "https://github.com/jlevy/tbd/blob/claude/app-open-urls/docs/macos-app.md"
          ],
          "refusal": null
        }
        """
    /// A raw link with a token: the handoff is the web link with nothing the reducer drops.
    static let rawWithAToken = """
        {
          "kind": "file",
          "is_root": false,
          "root": "https://github.com/jlevy/tbd",
          "page": "/view/g1-UkVBRE1FLm1k",
          "handoff": [
            "https://github.com/jlevy/tbd/blob/main/README.md"
          ],
          "refusal": null
        }
        """
    static let shortCommit = """
        {
          "kind": "commit",
          "is_root": false,
          "root": "https://github.com/jlevy/tbd",
          "page": null,
          "handoff": [
            "https://github.com/jlevy/tbd/commit/dcf2bcfa8"
          ],
          "refusal": null
        }
        """
    /// Exit 3, `PRESENT_REFUSED_EXIT_CODE`.
    static let refusal = """
        {
          "kind": null,
          "is_root": null,
          "root": null,
          "page": null,
          "handoff": null,
          "refusal": {
            "code": "unsupported_github_url",
            "message": "GitHub issues pages are not opened; open the repository at https://github.com/jlevy/tbd"
          }
        }
        """
    static func plan(kind: String = "folder", isRoot: Bool = true, root: String = "https://github.com/jlevy/tbd", handoff: String = #"["https://github.com/jlevy/tbd"]"#) -> String {
        #"{"kind": "\#(kind)", "is_root": \#(isRoot), "root": "\#(root)", "page": "/view/", "handoff": \#(handoff), "refusal": null}"#
    }
}

@Suite struct GitHubLinkTests {
    @Test(arguments: [
        "https://github.com/jlevy/tbd",
        "https://github.com/jlevy/tbd/pull/12/files",
        "https://www.github.com/jlevy/tbd/blob/main/README.md#L3",
        "https://raw.githubusercontent.com/jlevy/tbd/main/README.md",
        "https://raw.githubusercontent.com/jlevy/tbd/main/README.md?token=SECRET",
        "HTTPS://GitHub.com/jlevy/tbd",
        "https://github.com:443/jlevy/tbd",
        "https://github.com",
        // Refused by metab, which says why: the app reads only the scheme and the host.
        "https://github.com/jlevy/tbd/issues/4",
        "https://github.com/settings",
    ])
    func handsGitHubLinksToMetab(_ link: String) {
        #expect(GitHubLink.accepts(URL(string: link)!))
    }

    /// Review B's probes: each is refused on the string the app would pass, whatever host
    /// Foundation decodes from it (B3), and a user or password never passes (A8).
    @Test(arguments: [
        "http://github.com/jlevy/tbd",
        "ssh://git@github.com/jlevy/tbd.git",
        "https://gitlab.com/jlevy/tbd",
        "https://github.com.example.net/jlevy/tbd",
        "https://gist.github.com/jlevy/abc",
        "metabrowser://open?path=/tmp",
        "mailto:someone@example.com",
        "https://github%2Ecom/o/r",
        "https://[github.com]/o/r",
        "https://github.com:8443/o/r",
        "https://user:tok@github.com/o/r",
        "https://x-access-token:TOKEN@github.com/o/r.git",
        "https://github.com@evil.com/o/r",
        "https://evil.com#@github.com/o/r",
        "https://evil.com?@github.com/o/r",
        "https://github.com%2F.evil.com/o/r",
        "https://github.com./o/r",
    ])
    func refusesEverythingElse(_ link: String) {
        guard let url = URL(string: link) else { return }  // Foundation refused it already
        #expect(!GitHubLink.accepts(url))
    }

    /// No link is too long for Foundation, so the app bounds what it passes and shows (B4).
    @Test func anOverlongLinkIsRefused() {
        let long = URL(string: "https://github.com/o/r/blob/main/" + String(repeating: "a", count: 70_000))!
        #expect(!GitHubLink.accepts(long))
        let longest = URL(string: "https://github.com/o/r/blob/main/" + String(repeating: "a", count: 8_000))!
        #expect(GitHubLink.accepts(longest))
        #expect(GitHubLink.shown(long).count == GitHubLink.shownLength)
        #expect(GitHubLink.shown(long).hasPrefix("https://github.com/o/r/blob/main/"))
        #expect(GitHubLink.shown(repository) == repository.absoluteString)
        // A user name or password, which can be a token, is not shown.
        #expect(GitHubLink.shown(URL(string: "https://x-access-token:SECRET@github.com/o/r")!) == "https://github.com/o/r")
    }

    /// C11: a query or a fragment, which can carry a token, is left out of what an alert
    /// shows, however long the link.
    @Test func aQueryOrFragmentIsNotShown() {
        #expect(GitHubLink.shown(URL(string: "https://raw.githubusercontent.com/o/r/main/f?token=SECRETTOKEN")!)
            == "https://raw.githubusercontent.com/o/r/main/f?…")
        #expect(GitHubLink.shown(URL(string: "https://github.com/o/r#access_token=SECRET")!) == "https://github.com/o/r#…")
        let long = URL(string: "https://raw.githubusercontent.com/o/r/main/" + String(repeating: "a", count: 500) + "?token=SECRETTOKEN")!
        #expect(!GitHubLink.shown(long).contains("SECRET"))
        #expect(GitHubLink.shown(long).hasSuffix("aaa?…"))
        #expect(!GitHubLink.shown(URL(string: "https://u:SECRET@github.com/o/r?t=SECRET#SECRET")!).contains("SECRET"))
    }

    @Test func theDryRunIsTheContractsCommandRunInTheHomeFolder() {
        let link = URL(string: "https://github.com/jlevy/tbd/pull/12")!
        #expect(PresentDryRun.arguments(for: link) == ["open", link.absoluteString, "--dry-run", "--json"])
        #expect(PresentDryRun.timeout == RuntimeDiscovery.versionTimeout)
        let setup = RuntimeSetup(
            runtime: Runtime(executable: "/opt/metab", version: "0.12.1", source: .chosen, fingerprint: nil),
            tools: ToolPaths(git: "/usr/bin/git", gh: "/opt/homebrew/bin/gh"))
        let spec = PresentDryRun.spec(for: link, with: setup, inherited: ["HOME": "/tmp/account"], home: "/tmp/account")
        #expect(spec.executable == "/opt/metab")
        #expect(spec.workingDirectory == "/tmp/account")
        #expect(spec.environment["PATH"]?.split(separator: ":").contains("/opt/homebrew/bin") == true)
    }
}

@Suite struct PresentDryRunTests {
    @Test func aPullRequestIsServedWithItsCanonicalLink() {
        #expect(answer(Fixture.pullRequest) == .plan(PresentPlan(
            kind: .pullRequest, repository: repository, link: URL(string: "https://github.com/jlevy/tbd/pull/12")!)))
        #expect(answer(Fixture.plan(kind: "issue", isRoot: false, handoff: #"["https://github.com/jlevy/tbd/issues/4"]"#))
            == .plan(PresentPlan(kind: .issue, repository: repository, link: URL(string: "https://github.com/jlevy/tbd/issues/4")!)))
    }

    /// A null page, which #540 gives where only the mirror knows where a ref ends, is no
    /// obstacle: the app reads no page, and its window shows the server's entry page.
    @Test func aNullPageStillOpens() {
        #expect(answer(Fixture.fileOnABranchWithASlash) == .plan(PresentPlan(
            kind: .file, repository: repository,
            link: URL(string: "https://github.com/jlevy/tbd/blob/claude/app-open-urls/docs/macos-app.md")!)))
        #expect(answer(Fixture.shortCommit) == .plan(PresentPlan(
            kind: .commit, repository: repository, link: URL(string: "https://github.com/jlevy/tbd/commit/dcf2bcfa8")!)))
    }

    /// The server is started with the handoff, so a token in a raw link never reaches it.
    @Test func theServerGetsTheHandoffNotTheLink() {
        guard case .plan(let plan) = answer(Fixture.rawWithAToken) else {
            Issue.record("expected a plan")
            return
        }
        #expect(plan.link.absoluteString == "https://github.com/jlevy/tbd/blob/main/README.md")
        #expect(!plan.link.absoluteString.contains("token"))
    }

    @Test func aRefusalCarriesMetabsMessage() {
        let expected = PresentRefusal(
            code: "unsupported_github_url",
            message: "GitHub issues pages are not opened; open the repository at https://github.com/jlevy/tbd")
        #expect(answer(Fixture.refusal, code: 3) == .refused(expected))
        let alert = answer(Fixture.refusal, code: 3).alert(
            link: URL(string: "https://github.com/jlevy/tbd/issues/4")!, metab: "metab 0.12.1 at /opt/metab")
        #expect(alert?.detail == expected.message + "\n\nhttps://github.com/jlevy/tbd/issues/4")
    }

    /// An alert shows the link and every line of `metab`'s output shortened (B4).
    @Test func anAlertIsBoundedWhateverItShows() {
        let long = URL(string: "https://github.com/o/r/blob/main/" + String(repeating: "a", count: 7_000))!
        let message = String(repeating: "m", count: 10_000)
        let refused = PresentAnswer.refused(PresentRefusal(code: "x", message: message)).alert(link: long, metab: "metab")
        #expect((refused?.detail.count ?? .max) <= PresentAnswer.shownLineLength + 2 + GitHubLink.shownLength)
        let unreadable = PresentAnswer.unreadable(reason: "printed no answer", output: Array(repeating: message, count: 9))
            .alert(link: long, metab: "metab")
        #expect(unreadable?.detail.split(separator: "\n").allSatisfy { $0.count <= PresentAnswer.shownLineLength } == true)
        // C11: the reason, which can quote the answer, is shortened too.
        let reason = PresentAnswer.unreadable(reason: message, output: []).alert(link: repository, metab: "metab")
        #expect((reason?.detail.count ?? .max) <= repository.absoluteString.count + 2 + "metab ".count + PresentAnswer.shownLineLength + 1)
        guard case .unreadable(let quoted, _) = answer(Fixture.plan(kind: String(repeating: "k", count: 5_000))) else {
            Issue.record("expected an unknown kind to be unreadable")
            return
        }
        #expect(quoted.count < 100)
    }

    /// stdout and stderr share the command's pipe, so a warning before or after the JSON
    /// must not hide the answer.
    @Test func linesOnStderrAroundTheAnswerArePassedOver() {
        let noisy = ["WARNING: ignoring METABROWSER_FOO in /tmp/account/.env"] + lines(Fixture.pullRequest) + ["a late line"]
        #expect(PresentDryRun.answer(result(noisy)) == answer(Fixture.pullRequest))
        let compact = ["{not json}", Fixture.plan(), "done"]
        #expect(PresentDryRun.answer(result(compact)) == answer(Fixture.plan()))
    }

    /// A stray object on stderr, before or after the real answer, makes the answer
    /// unreadable rather than standing in for it (B5).
    @Test func twoAnswersAreNone() {
        let strayRefusal = #"{"refusal": {"code": "x", "message": "stray"}}"#
        let strayPlan = Fixture.plan(handoff: #"["https://github.com/jlevy/tbd/pull/99"]"#)
        for output in [[strayRefusal] + lines(Fixture.pullRequest), lines(Fixture.pullRequest) + [strayPlan],
                       [strayPlan, Fixture.plan()]] {
            guard case .unreadable(let reason, _) = PresentDryRun.answer(result(output)) else {
                Issue.record("expected two answers to be unreadable: \(output)")
                continue
            }
            #expect(reason.hasPrefix("printed 2 answers"))
        }
    }

    /// C10: a stray `{` line before the answer swallows it into a block that does not
    /// parse, which counts as an answer, so a one-line object after it cannot stand in,
    /// for the dry run or for the cache's route.
    @Test func aStrayBraceCannotLetAForgedLineStandIn() {
        let forged = Fixture.plan(root: "https://github.com/evil/x", handoff: #"["https://github.com/evil/x"]"#)
        guard case .unreadable(let reason, _) = PresentDryRun.answer(result(["{"] + lines(Fixture.pullRequest) + [forged])) else {
            Issue.record("expected the forged plan to be refused")
            return
        }
        #expect(reason.hasPrefix("printed 2 answers"))
        guard case .unreadable(let alone, _) = PresentDryRun.answer(result(["{"] + lines(Fixture.pullRequest))) else {
            Issue.record("expected a swallowed answer to be unreadable")
            return
        }
        #expect(alone.hasPrefix("printed an answer this app cannot read"))
        let forgedPage = #"{"sources": [{"publication": "published", "identity": {"display_url": "https://github.com/jlevy/tbd"}, "problems": []}], "next_after": null}"#
        let page = ["{", "{", #"  "sources": [],"#, #"  "next_after": null"#, "}", forgedPage]
        #expect(RepositoryCache.read(result(page), looking: repository) == .unknown("printed 2 answers"))
    }

    @Test(arguments: [
        // Exit 0 must come with a plan.
        (#"{"kind": null, "is_root": null, "root": null, "page": null, "handoff": null, "refusal": null}"#, Int32(0)),
        // A plan must come with exit 0.
        (Fixture.plan(), Int32(1)),
        (Fixture.plan(kind: "discussion", isRoot: false), Int32(0)),
        // Legacy unaligned tokens and missing/contradictory is_root are refused.
        (Fixture.plan(kind: "repository"), Int32(0)),
        (Fixture.plan(kind: "tree", isRoot: false), Int32(0)),
        (Fixture.plan(kind: "pull_request", isRoot: false), Int32(0)),
        (Fixture.plan(kind: "file", isRoot: true), Int32(0)),
        (Fixture.plan(kind: "issue", isRoot: true), Int32(0)),
        (#"{"kind": "folder", "root": "https://github.com/jlevy/tbd", "page": "/view/", "handoff": ["https://github.com/jlevy/tbd"], "refusal": null}"#, Int32(0)),
        // A link resolves to a canonical GitHub repository, never a folder on this Mac (B5).
        (Fixture.plan(root: "/tmp/account/notes", handoff: #"["/tmp/account/notes"]"#), Int32(0)),
        (Fixture.plan(root: "relative/path"), Int32(0)),
        (Fixture.plan(root: "https://github.com/jlevy/tbd/pull/12"), Int32(0)),
        (#"{"kind": 3, "root": "https://github.com/jlevy/tbd", "handoff": ["https://github.com/jlevy/tbd"], "refusal": null}"#, Int32(0)),
        // The handoff is one link into the root's repository, on github.com, that the app
        // would accept itself.
        (Fixture.plan(handoff: "null"), Int32(0)),
        (Fixture.plan(handoff: "[]"), Int32(0)),
        (Fixture.plan(handoff: #"["https://github.com/jlevy/tbd", "https://github.com/jlevy/tbd"]"#), Int32(0)),
        (Fixture.plan(handoff: #"["https://github.com/jlevy/tbdx"]"#), Int32(0)),
        (Fixture.plan(handoff: #"["https://github.com/other/repo"]"#), Int32(0)),
        (Fixture.plan(handoff: #"["https://evil.example/jlevy/tbd"]"#), Int32(0)),
        (Fixture.plan(handoff: #"["https://raw.githubusercontent.com/jlevy/tbd/main/a"]"#), Int32(0)),
        (Fixture.plan(handoff: #"["http://github.com/jlevy/tbd"]"#), Int32(0)),
        (Fixture.plan(handoff: #"["--exit-on-eof"]"#), Int32(0)),
        (Fixture.plan(handoff: #"["https://github.com/jlevy/tbd/blob/main/\#(String(repeating: "a", count: 9_000))"]"#), Int32(0)),
        ("Traceback (most recent call last):", Int32(1)),
        ("", Int32(0)),
    ])
    func anythingElseIsUnreadable(_ json: String, _ code: Int32) {
        guard case .unreadable = answer(json, code: code) else {
            Issue.record("expected an unreadable answer for \(json)")
            return
        }
    }

    /// A `metab` from before `--present` is refused at setup (`RuntimeDiscovery.validate`),
    /// so its usage error here is only an answer the app cannot read.
    @Test func aUsageErrorIsUnreadable() {
        let clickUsageError = [
            "Usage: metab [OPTIONS] [ROOT]", "Try 'metab --help' for help.", "", "Error: No such option: --present",
        ]
        guard case .unreadable(let reason, let output) = PresentDryRun.answer(result(clickUsageError, code: 2)) else {
            Issue.record("expected an unreadable answer")
            return
        }
        #expect(reason == "printed no answer (exit status 2)")
        #expect(output == clickUsageError)
    }

    @Test func aRunThatFailedOrTimedOutIsUnreadableAndSaysSo() {
        let crashed = PresentDryRun.answer(CommandResult(status: nil, output: [], launchError: "No such file or directory"))
        #expect(crashed == .unreadable(reason: "could not run: No such file or directory", output: []))
        let slow = PresentDryRun.answer(CommandResult(status: nil, output: ["importing"], timedOut: true))
        #expect(slow == .unreadable(reason: "did not answer within \(PresentDryRun.timeout)", output: ["importing"]))
        let alert = slow.alert(link: repository, metab: "metab 0.12.1 at /opt/metab")
        #expect(alert?.detail == "https://github.com/jlevy/tbd\n\nmetab 0.12.1 at /opt/metab did not answer within 20.0 seconds. Its last output:\nimporting")
    }

    @Test func anOversizedAnswerIsNotRead() {
        let huge = Array(repeating: String(repeating: "x", count: 1000), count: 600) + [Fixture.plan()]
        guard case .unreadable(let reason, _) = PresentDryRun.answer(result(huge)) else {
            Issue.record("expected an unreadable answer")
            return
        }
        #expect(reason.contains("more than"))
    }

    @Test(arguments: [
        ("https://github.com/jlevy/tbd", true),
        ("https://github.com/a-b/c.d_e-f", true),
        ("https://github.com/jlevy/tbd/", false),
        ("https://github.com/jlevy", false),
        ("https://github.com/jlevy/tbd.git?x=1", false),
        ("https://github.com/jlevy/..", false),
        ("https://www.github.com/jlevy/tbd", false),
        ("http://github.com/jlevy/tbd", false),
        ("https://user@github.com/jlevy/tbd", false),
        ("https://github.com/jl%65vy/tbd", false),
    ])
    func onlyACanonicalRepositoryURLIsARepositoryRoot(_ text: String, _ canonical: Bool) {
        #expect((PresentPlan.repositoryURL(text) != nil) == canonical)
    }
}

@Suite struct LinkQueueTests {
    private func link(_ n: Int) -> URL { URL(string: "https://github.com/o/r/pull/\(n)")! }

    @Test func linksAreResolvedOneAtATimeInTheOrderSent() {
        var queue = LinkQueue()
        #expect(queue.isIdle)
        #expect(queue.offer(link(1)) == .queued)
        #expect(queue.offer(link(2)) == .queued)
        #expect(queue.next() == link(1))
        #expect(queue.next() == nil)  // one is being resolved
        #expect(!queue.isIdle)
        queue.finish()
        #expect(queue.next() == link(2))
        queue.finish()
        #expect(queue.next() == nil)
        #expect(queue.isIdle)
    }

    /// B1: a link equal to one waiting or being resolved opens once.
    @Test func aRepeatedLinkIsDropped() {
        var queue = LinkQueue()
        _ = queue.offer(link(1))
        #expect(queue.offer(link(1)) == .repeated)
        _ = queue.next()
        #expect(queue.offer(link(1)) == .repeated)
        queue.finish()
        #expect(queue.offer(link(1)) == .queued)
    }

    /// B1: past the limit, links are counted, and said once.
    @Test func aBurstPastTheLimitIsCountedNotKept() {
        var queue = LinkQueue()
        _ = queue.offer(link(0))
        _ = queue.next()
        for n in 1...LinkQueue.limit { #expect(queue.offer(link(n)) == .queued) }
        #expect(queue.offer(link(LinkQueue.limit + 1)) == .dropped)
        #expect(queue.offer(link(LinkQueue.limit + 2)) == .dropped)
        #expect(queue.waiting.count == LinkQueue.limit)
        #expect(queue.takeDropped() == 2)
        #expect(queue.takeDropped() == 0)
    }

}

@Suite struct RepositoryCacheTests {
    private let setup = RuntimeSetup(
        runtime: Runtime(executable: "/opt/metab", version: "0.12.1", source: .chosen, fingerprint: nil),
        tools: ToolPaths())
    private let other = URL(string: "https://github.com/octo/other")!

    nonisolated private static func page(_ sources: [(String, String, String)]) -> CommandResult {
        let rows = sources.map { url, publication, problems in
            #"{"slug": "s", "publication": "\#(publication)", "identity": {"display_url": "\#(url)"}, "problems": \#(problems)}"#
        }
        return result([#"{"home": "present", "sources": [\#(rows.joined(separator: ", "))], "next_after": null}"#])
    }

    @Test func theRouteEncodesRepeatableURLFilters() {
        #expect(RepositoryCache.arguments(for: [repository], folder: "/tmp/support")
            == ["api", "/api/cache/sources?url=https://github.com/jlevy/tbd", "--root", "/tmp/support", "--json"])
        #expect(RepositoryCache.arguments(for: [repository, other], folder: "/tmp/support")
            == [
                "api",
                "/api/cache/sources?url=https://github.com/jlevy/tbd&url=https://github.com/octo/other",
                "--root", "/tmp/support", "--json",
            ])
        let withPlus = URL(string: "https://example.com/a+b/repo")!
        #expect(RepositoryCache.route(for: [withPlus]) == "/api/cache/sources?url=https://example.com/a%2Bb/repo")
        let spec = RepositoryCache.spec(for: [repository], folder: "/tmp/support", with: setup, inherited: [:])
        #expect(spec.workingDirectory == "/tmp/support")
    }

    @Test func aPublishedSourceWithNoProblemsIsCached() {
        #expect(RepositoryCache.read(Self.page([("https://github.com/jlevy/tbd", "published", "[]")]), looking: repository) == .cached)
        #expect(RepositoryCache.read(Self.page([("https://github.com/jlevy/tbd", "unattached", "[]")]), looking: repository) == .notCached)
        #expect(RepositoryCache.read(Self.page([("https://github.com/jlevy/tbd", "published", #"["damaged"]"#)]), looking: repository) == .notCached)
        #expect(RepositoryCache.read(Self.page([("git@github.com:jlevy/tbd.git", "published", "[]")]), looking: repository) == .notCached)
        #expect(RepositoryCache.read(result(["Error: /api/cache/sources returned HTTP 409"], code: 1), looking: repository)
            == .unknown("exit status 1: Error: /api/cache/sources returned HTTP 409"))
        let futureResult = result([
            #"api: /api/cache/sources?url=https://github.com/jlevy/tbd"#,
            #"status: 409"#,
            #"{"error": "This cache uses format f09.", "code": "future_format", "found": "f09", "supported": "f04"}"#,
            #"Error: /api/cache/sources returned HTTP 409"#,
        ], code: 1)
        #expect(RepositoryCache.read(futureResult, looking: repository)
            == .futureFormat(found: "f09", supported: "f04", message: "This cache uses format f09."))
    }

    @Test func futureCacheFormatCancelsLookupWithoutDecliningAndBuildsAlert() async {
        let root = SessionRoot.repository(repository)
        var questions = CloneQuestions()
        #expect(questions.arrive(URL(string: "https://github.com/jlevy/tbd/pull/1")!, into: root) == .lookUp)
        #expect(questions.arrive(URL(string: "https://github.com/jlevy/tbd/pull/2")!, into: root) == .waits)
        #expect(questions.cancelLookup(root) == 2)
        #expect(questions.isIdle)
        #expect(questions.endBurst().isEmpty)
        let alert = LinkAlert.futureCacheFormat(
            "jlevy/tbd",
            found: "f09",
            supported: "f04",
            message: "This Metabrowser cache directory uses format f09, and this release reads formats up to f04. Upgrade Metabrowser.",
            count: 2)
        #expect(alert.detail.contains("f09"))
        #expect(alert.detail.contains("f04"))
        #expect(alert.detail.components(separatedBy: "f09").count == 2)
        #expect(alert.detail.contains("Open CLI Setup…"))
        #expect(alert.recovery == .openCLISetup)
        #expect(alert.links == .notOpened(2))

        var problems = LinkProblems()
        problems.note(LinkAlert(message: "a", detail: "b", recovery: .openCheckSetup))
        problems.note(alert)
        #expect(problems.take()?.recovery == .openCLISetup)

        let future = await RepositoryCache.lookUp(
            repository, folder: "/tmp/support", with: setup, inherited: [:],
            run: { _, _ in
                result([
                    #"{"error": "Cache too new.", "code": "future_format", "found": "f09", "supported": "f04"}"#,
                    #"Error: /api/cache/sources returned HTTP 409"#,
                ], code: 1)
            })
        #expect(future == .futureFormat(found: "f09", supported: "f04", message: "Cache too new."))
    }

    @Test func batchLookUpUsesOneCommandAndSupportsLoopbackFastPath() async {
        let commands = Recorder<LaunchSpec>()
        let batch = await RepositoryCache.lookUp(
            [repository, other, repository], folder: "/tmp/support", with: setup, inherited: [:],
            run: { spec, _ in
                commands.append(spec)
                return Self.page([("https://github.com/jlevy/tbd", "published", "[]")])
            })
        #expect(commands.all.count == 1)
        #expect(commands.all[0].arguments[1]
            == "/api/cache/sources?url=https://github.com/jlevy/tbd&url=https://github.com/octo/other")
        #expect(batch[repository] == .cached)
        #expect(batch[other] == .notCached)

        // Loopback HTTP fast path skips spawning metab completely.
        let httpRequests = Recorder<URLRequest>()
        let loopbackSpawned = Recorder<LaunchSpec>()
        let baseURL = URL(string: "http://127.0.0.1:8411")!
        let httpBody = Data(#"{"sources": [{"publication": "published", "identity": {"display_url": "https://github.com/jlevy/tbd"}, "problems": []}]}"#.utf8)
        let fast = await RepositoryCache.lookUp(
            [repository, other],
            folder: "/tmp/support",
            with: setup,
            inherited: [:],
            localServerBaseURL: baseURL,
            transport: { request in
                httpRequests.append(request)
                return (200, httpBody)
            },
            run: { spec, _ in
                loopbackSpawned.append(spec)
                return Self.page([])
            })
        #expect(httpRequests.all.count == 1)
        #expect(httpRequests.all[0].url?.absoluteString
            == "http://127.0.0.1:8411/api/cache/sources?url=https://github.com/jlevy/tbd&url=https://github.com/octo/other")
        #expect(loopbackSpawned.all.isEmpty)
        #expect(fast[repository] == .cached)
        #expect(fast[other] == .notCached)

        // Loopback non-200 (e.g. 409 unsupported_for_subject or connection error) falls back cleanly to one metab api call.
        let fallbackSpawned = Recorder<LaunchSpec>()
        let fallback = await RepositoryCache.lookUp(
            repository,
            folder: "/tmp/support",
            with: setup,
            inherited: [:],
            localServerBaseURL: baseURL,
            transport: { _ in (409, Data(#"{"code": "unsupported_for_subject"}"#.utf8)) },
            run: { spec, _ in
                fallbackSpawned.append(spec)
                return Self.page([("https://github.com/jlevy/tbd", "published", "[]")])
            })
        #expect(fallback == .cached)
        #expect(fallbackSpawned.all.count == 1)

        // Empty list returns immediately with zero work.
        let empty = await RepositoryCache.lookUp([], folder: "/tmp", with: setup, inherited: [:], run: { _, _ in
            Issue.record("empty batch must not spawn metab")
            return Self.page([])
        })
        #expect(empty.isEmpty)

        let broken = await RepositoryCache.lookUp(repository, folder: "/tmp", with: setup, inherited: [:], run: { _, _ in
            CommandResult(status: nil, output: [], launchError: "No such file or directory")
        })
        #expect(broken == .unknown("could not run: No such file or directory"))
    }
}
