import Foundation
import Testing
@testable import ShellCore

/// The lines `metab` ends a failed start with. `tests/test_macos_app_pins.py` builds each
/// message with `metab`'s own code and expects it here, word for word, and reads samples
/// only from this enum.
enum GitHubFailureSamples {
    /// `gh` was found, so Git asked it for a credential, and GitHub showed no repository.
    static let notFound =
        "Error: https://github.com/octo/absent was not found, or it is private and could not be read (not_found_or_private); if it is private, sign in with gh auth login to an account that can read it; nothing was published"
    /// No `gh` was found, so Git had no credential to offer.
    static let notFoundWithoutGh =
        "Error: https://github.com/octo/absent was not found, or it is private and could not be read (not_found_or_private); if it is private, install GitHub CLI (gh) and sign in with gh auth login; nothing was published"
    /// `gh` was found (Homebrew), but older than `GH_MINIMUM`.
    static let notFoundOldGh =
        "Error: https://github.com/octo/absent was not found, or it is private and could not be read (not_found_or_private); if it is private, update GitHub CLI (gh): brew upgrade gh; run metab doctor for full setup guidance; nothing was published"
    /// `gh` was found (non-Homebrew), but older than `GH_MINIMUM`.
    static let notFoundOldGhOther =
        "Error: https://github.com/octo/absent was not found, or it is private and could not be read (not_found_or_private); if it is private, update GitHub CLI (gh): https://cli.github.com/; run metab doctor for full setup guidance; nothing was published"
    static let unreachable =
        "Error: https://github.com/octo/demo could not be reached; check the network connection (network_unreachable); nothing was published"
    static let rateLimited =
        "Error: https://github.com/octo/demo is limiting the rate of requests; try again later (rate_limited); nothing was published"
    static let serverError =
        "Error: https://github.com/octo/demo answered with a server error; try again later (server_error); nothing was published"
    /// A clone that stalled, which can happen minutes into its fetch.
    static let timedOut =
        "Error: https://github.com/octo/demo stopped answering in time (timed_out); nothing was published"
    /// Blocking pull-request sign-in failures printed by `GithubSignInRequiredError`.
    static let notSignedIn =
        "Error: pull request 42 of https://github.com/octo/absent cannot be read: GitHub CLI is not signed in to github.com. Run gh auth login --hostname github.com, then retry. Run metab doctor for full setup guidance. (not_logged_in); nothing was cloned"
    static let ghMissing =
        "Error: pull request 42 of https://github.com/octo/absent cannot be read: Metabrowser could not find GitHub CLI (gh). Install it from https://cli.github.com/, then run gh auth login --hostname github.com. Run metab doctor for full setup guidance. (gh_missing); nothing was cloned"
    static let ghTooOld =
        "Error: pull request 42 of https://github.com/octo/absent cannot be read: GitHub CLI 2.80.0 cannot report the signed-in account, so Metabrowser opens no pull request it has not cached; that needs gh 2.81.0 or later. To update it: brew upgrade gh. Run metab doctor for full setup guidance. (gh_too_old); nothing was cloned"
    static let ghTooOldOther =
        "Error: pull request 42 of https://github.com/octo/absent cannot be read: GitHub CLI 2.80.0 cannot report the signed-in account, so Metabrowser opens no pull request it has not cached; that needs gh 2.81.0 or later. To update it: https://cli.github.com/. Run metab doctor for full setup guidance. (gh_too_old); nothing was cloned"
}

private let repository = URL(string: "https://github.com/octo/absent")!

@Suite struct GitHubFailureTests {
    private func diagnosed(_ line: String) -> GitHubFailure? {
        GitHubFailure.diagnose(["cloning https://github.com/octo/absent into ~/.cache/metabrowser", line], repository: repository)
    }

    @Test func eachStateMetabNamesIsAKind() {
        #expect(diagnosed(GitHubFailureSamples.notFound)?.kind == .notFound)
        #expect(diagnosed(GitHubFailureSamples.notFoundWithoutGh)?.kind == .notFoundWithoutGitHubCLI)
        #expect(diagnosed(GitHubFailureSamples.notFoundOldGh)?.kind == .gitHubCLITooOld)
        #expect(diagnosed(GitHubFailureSamples.notFoundOldGhOther)?.kind == .gitHubCLITooOld)
        #expect(diagnosed(GitHubFailureSamples.unreachable)?.kind == .network)
        #expect(diagnosed(GitHubFailureSamples.timedOut)?.kind == .network)
        #expect(diagnosed(GitHubFailureSamples.rateLimited)?.kind == .rateLimited)
        #expect(diagnosed(GitHubFailureSamples.serverError)?.kind == .serverError)
        #expect(diagnosed(GitHubFailureSamples.notSignedIn)?.kind == .notSignedIn)
        #expect(diagnosed(GitHubFailureSamples.ghMissing)?.kind == .noGitHubCLI)
        #expect(diagnosed(GitHubFailureSamples.ghTooOld)?.kind == .gitHubCLITooOld)
        #expect(diagnosed(GitHubFailureSamples.ghTooOldOther)?.kind == .gitHubCLITooOld)
    }

    /// `(gh)` in the middle of a sentence is no state: a state ends its clause.
    @Test func theStateIsTheOneThatEndsAClause() {
        #expect(diagnosed(GitHubFailureSamples.ghMissing)?.state == "gh_missing")
        #expect(diagnosed(GitHubFailureSamples.ghTooOld)?.state == "gh_too_old")
        #expect(diagnosed(GitHubFailureSamples.notFoundWithoutGh)?.state == "not_found_or_private")
        #expect(diagnosed(GitHubFailureSamples.notFoundOldGh)?.state == "not_found_or_private")
        #expect(GitHubFailure.state(in: "a (b) c") == nil)
        #expect(GitHubFailure.state(in: "a (Not_A_State); b") == nil)
        #expect(GitHubFailure.state(in: "a (unclosed") == nil)
        #expect(GitHubFailure.state(in: "a () (timed_out)") == "timed_out")
    }

    @Test func theMessageIsMetabsLineWithoutItsPrefix() throws {
        let failure = try #require(diagnosed(GitHubFailureSamples.notFound))
        #expect(failure.message == String(GitHubFailureSamples.notFound.dropFirst("Error: ".count)))
        #expect(failure.repository == repository)
    }

    @Test func otherFailuresAreNotGitHubs() {
        for line in [
            "Error: https://github.com/octo/demo does not fit on the cache's volume for a first clone (too_large); GitHub reports 2,000,000 KB; nothing was published",
            "Error: the source could not be read as a Git repository; nothing was published",
            "Error: ROOT does not exist",
            "Traceback (most recent call last):",
            "https://github.com/octo/demo could not be reached (network_unreachable); nothing was published",
        ] {
            #expect(diagnosed(line) == nil, "\(line)")
        }
        #expect(GitHubFailure.diagnose([], repository: repository) == nil)
    }

    /// Only the line `metab` exits with: an earlier one is not why the server stopped.
    @Test func onlyTheLastLineCounts() {
        let output = [GitHubFailureSamples.unreachable, "INFO: the server went on, then crashed"]
        #expect(GitHubFailure.diagnose(output, repository: repository) == nil)
    }

    @Test func eachKindNamesTheCommandsThatFixIt() throws {
        let commands = { (line: String) in self.diagnosed(line)?.steps.map(\.command) ?? [] }
        #expect(commands(GitHubFailureSamples.notSignedIn) == ["gh auth login --hostname github.com"])
        #expect(commands(GitHubFailureSamples.ghMissing) == ["gh auth login --hostname github.com"])
        #expect(commands(GitHubFailureSamples.ghTooOld) == ["brew upgrade gh"])
        #expect(commands(GitHubFailureSamples.notFoundOldGh) == ["brew upgrade gh"])
        #expect(commands(GitHubFailureSamples.notFound) == [
            "gh auth status --hostname github.com",
            "gh auth login --hostname github.com",
            "gh auth refresh --hostname github.com --scopes repo",
        ])
        #expect(commands(GitHubFailureSamples.notFoundWithoutGh) == ["gh auth login --hostname github.com"])
        #expect(commands(GitHubFailureSamples.unreachable) == ["metab fetch https://github.com/octo/absent"])
        #expect(commands(GitHubFailureSamples.rateLimited) == [])
        #expect(commands(GitHubFailureSamples.serverError) == [])
        for line in [
            GitHubFailureSamples.notFound, GitHubFailureSamples.notFoundWithoutGh, GitHubFailureSamples.notFoundOldGh,
            GitHubFailureSamples.unreachable, GitHubFailureSamples.rateLimited, GitHubFailureSamples.serverError,
            GitHubFailureSamples.ghMissing, GitHubFailureSamples.ghTooOld,
        ] {
            let failure = try #require(diagnosed(line))
            #expect(!failure.headline.isEmpty && !failure.explanation.isEmpty)
            #expect(failure.steps.allSatisfy { $0.purpose.hasSuffix(":") })
        }
        for line in [
            GitHubFailureSamples.ghMissing, GitHubFailureSamples.notFoundWithoutGh,
            GitHubFailureSamples.ghTooOld, GitHubFailureSamples.notFoundOldGh,
        ] {
            let failure = try #require(diagnosed(line))
            #expect(failure.explanation.contains("CLI Setup…"))
            #expect(!failure.explanation.contains("Settings > Setup"))
        }
        for line in [GitHubFailureSamples.ghTooOld, GitHubFailureSamples.notFoundOldGh] {
            let failure = try #require(diagnosed(line))
            #expect(failure.headline == "GitHub CLI needs an update")
            #expect(failure.explanation.contains("https://cli.github.com"))
            #expect(failure.steps.first?.purpose.contains("https://cli.github.com") == true)
        }
    }

    /// GitHub answered a rate-limited or failed request, so the window does not send the
    /// user to their network; and a not-found without `gh` says both possible causes.
    @Test func theHeadlineSaysWhatIsKnown() throws {
        let headline = { (line: String) in try #require(self.diagnosed(line)).headline }
        #expect(try headline(GitHubFailureSamples.rateLimited) == "GitHub is limiting the rate of requests")
        #expect(try headline(GitHubFailureSamples.serverError) == "GitHub answered with an error")
        for line in [GitHubFailureSamples.rateLimited, GitHubFailureSamples.serverError] {
            let failure = try #require(diagnosed(line))
            #expect(!failure.explanation.contains("network") && failure.explanation.contains("Retry"))
        }
        #expect(try headline(GitHubFailureSamples.notFoundWithoutGh)
            == "Not found, or private, and Metabrowser did not find GitHub CLI")
    }

    @Test func copyMessageCopiesTheFailureMetabsMessageAndTheCommands() throws {
        let failure = try #require(diagnosed(GitHubFailureSamples.notSignedIn))
        #expect(failure.copiedText(location: "github.com/octo/absent") == """
            Metabrowser could not open github.com/octo/absent: GitHub CLI is not signed in.
            pull request 42 of https://github.com/octo/absent cannot be read: GitHub CLI is not signed in to github.com. Run gh auth login --hostname github.com, then retry. Run metab doctor for full setup guidance. (not_logged_in); nothing was cloned

            Sign in to GitHub:
            gh auth login --hostname github.com
            """)
        let waiting = try #require(diagnosed(GitHubFailureSamples.rateLimited))
        #expect(waiting.copiedText(location: "github.com/octo/demo") == """
            Metabrowser could not open github.com/octo/demo: GitHub is limiting the rate of requests.
            https://github.com/octo/demo is limiting the rate of requests; try again later (rate_limited); nothing was published
            """)
    }

    /// Only a failure a sign-in in Terminal can fix starts again when the app becomes
    /// active: a network failure can be minutes into a clone, which a retry fetches from
    /// zero; a rate limit asks for fewer requests; and without `gh` (or with an older `gh`)
    /// nothing changes until `gh` is installed or upgraded and refreshed.
    @Test func onlyWhatASignInFixesRechecksOnActivation() {
        #expect(GitHubFailure.Kind.allCases.filter(\.rechecksOnActivation) == [.notSignedIn, .notFound])
        let rechecks = { (line: String) in self.diagnosed(line)?.rechecksOnActivation }
        #expect(rechecks(GitHubFailureSamples.notFound) == true)
        #expect(rechecks(GitHubFailureSamples.notSignedIn) == true)
        for line in [
            GitHubFailureSamples.notFoundWithoutGh, GitHubFailureSamples.notFoundOldGh,
            GitHubFailureSamples.ghMissing, GitHubFailureSamples.ghTooOld,
            GitHubFailureSamples.unreachable, GitHubFailureSamples.timedOut,
            GitHubFailureSamples.rateLimited, GitHubFailureSamples.serverError,
        ] {
            #expect(rechecks(line) == false, "\(line)")
            let failed = ServerFailure(summary: "exit status 1", recentOutput: [line])
            #expect(!failed.diagnosingGitHub(repository: repository).rechecksOnActivation, "\(line)")
        }
    }

    /// Only a failure GitHub caused can start again when the app becomes active.
    @Test func onlyAGitHubFailureRechecksOnActivation() {
        let output = ["cloning https://github.com/octo/absent into ~/.cache/metabrowser", GitHubFailureSamples.notFound]
        let failed = ServerFailure(summary: "The server exited before it was ready (exit status 1).", recentOutput: output)
        #expect(!failed.rechecksOnActivation)
        let diagnosed = failed.diagnosingGitHub(repository: repository)
        #expect(diagnosed.gitHub?.kind == .notFound)
        #expect(diagnosed.rechecksOnActivation)
        #expect(diagnosed.summary == failed.summary && diagnosed.recentOutput == output)
        let crashed = ServerFailure(summary: "The server stopped unexpectedly (signal 9).", recentOutput: ["INFO: serving"])
        #expect(!crashed.diagnosingGitHub(repository: repository).rechecksOnActivation)
    }

    /// Network and transient server failures recheck on reconnect/wake; permanent auth,
    /// setup, missing-repository, and rate-limit failures wait for explicit user action.
    @Test func onlyConnectivityAndServerErrorsRecheckOnReconnect() {
        #expect(GitHubFailure.Kind.allCases.filter(\.rechecksOnReconnect) == [.network, .serverError])
        for line in [GitHubFailureSamples.unreachable, GitHubFailureSamples.timedOut, GitHubFailureSamples.serverError] {
            #expect(diagnosed(line)?.rechecksOnReconnect == true, "\(line)")
            let failed = ServerFailure(summary: "exit status 1", recentOutput: [line])
            #expect(failed.diagnosingGitHub(repository: repository).rechecksOnReconnect, "\(line)")
        }
        for line in [
            GitHubFailureSamples.notSignedIn, GitHubFailureSamples.ghMissing, GitHubFailureSamples.ghTooOld,
            GitHubFailureSamples.notFound, GitHubFailureSamples.notFoundWithoutGh,
            GitHubFailureSamples.notFoundOldGh, GitHubFailureSamples.rateLimited,
        ] {
            #expect(diagnosed(line)?.rechecksOnReconnect == false, "\(line)")
            let failed = ServerFailure(summary: "exit status 1", recentOutput: [line])
            #expect(!failed.diagnosingGitHub(repository: repository).rechecksOnReconnect, "\(line)")
        }
        let nonGitHub = ServerFailure(summary: "signal 9", recentOutput: ["INFO: serving"])
        #expect(!nonGitHub.diagnosingGitHub(repository: repository).rechecksOnReconnect)
    }
}
