import AppKit
import Foundation
import Testing
@testable import Metabrowser

@Suite struct HistoryFallbackTests {
    @Test func historyFallbackCoversPullsIssuesAndDetailRoutes() throws {
        let pulls = BrowserWindowController.historyFallback(
            url: try #require(URL(string: "http://127.0.0.1:8457/pulls?state=closed")),
            title: nil)
        #expect(pulls.title == "Pull requests")
        #expect(pulls.icon == "gitPullRequest")

        let issues = BrowserWindowController.historyFallback(
            url: try #require(URL(string: "http://127.0.0.1:8457/issues?state=all")),
            title: nil)
        #expect(issues.title == "Issues")
        #expect(issues.icon == "circleDot")

        let issue = BrowserWindowController.historyFallback(
            url: try #require(URL(string: "http://127.0.0.1:8457/issue/42")),
            title: nil)
        #expect(issue.title == "Issue #42")
        #expect(issue.icon == "circleDot")

        let pull = BrowserWindowController.historyFallback(
            url: try #require(URL(string: "http://127.0.0.1:8457/pull/7/files")),
            title: nil)
        #expect(pull.title == "PR" + " #7")
        #expect(pull.icon == "gitPullRequest")

        let stack = BrowserWindowController.historyFallback(
            url: try #require(URL(string: "http://127.0.0.1:8457/stack/3/changes")),
            title: nil)
        #expect(stack.title == "Stack #3")
        #expect(stack.icon == "layers")
    }

    @Test func historyIconsResolveDistinctIssueAndPullSymbols() throws {
        let fallbackDoc = try #require(BrowserWindowController.historyIcon("unknown-icon"))
        let circleDot = try #require(BrowserWindowController.historyIcon("circleDot"))
        let circleCheck = try #require(BrowserWindowController.historyIcon("circleCheck"))
        let circleSlash = try #require(BrowserWindowController.historyIcon("circleSlash"))
        let pullReq = try #require(BrowserWindowController.historyIcon("gitPullRequest"))

        for image in [circleDot, circleCheck, circleSlash, pullReq] {
            #expect(image.tiffRepresentation != fallbackDoc.tiffRepresentation)
        }
        #expect(circleDot.tiffRepresentation != circleCheck.tiffRepresentation)
        #expect(circleDot.tiffRepresentation != circleSlash.tiffRepresentation)
        #expect(circleCheck.tiffRepresentation != circleSlash.tiffRepresentation)
    }
}
