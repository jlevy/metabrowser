---
cwd: ../..
sandbox: false
env:
  NO_COLOR: "1"
  TZ: "UTC"
---
# Browser UI: GitHub Issue Page and Pull Request Detail Metadata

Exercises `builtin_plugins/github/issue-page.js` (`describeIssue`,
`createIssueController`, `issuePartText`, `mountIssuePage`), `automatic-asks.js`
(`rateLimitLifts`), `issues-panel.js` (`createIssuesController.prefetchVisible`),
`pull-page.js` (`describePullMetadata`), `metadata-rail.js` (`describeMetadataRail`),
and `conversation-view.js` (`parseUnifiedTimelineProjection`) directly in Node without a
browser.

```console
$ node tests/dom/github-issue-page-session.js
{
  "absentCanRefresh": true,
  "absentAutoRefreshBodies": [
    {
      "number": 55,
      "retry": true
    }
  ],
  "staleAutoRefreshBodies": [
    {
      "number": 42,
      "retry": false,
      "held": "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"
    }
  ],
  "redirectTo": "/pull/7",
  "after304Freshness": "Updated just now",
  "issueDisplayState": "completed",
  "issueLabelColor": "d73a4a",
  "crossRepoLinkedPrHref": "https://github.com/other/repo/pull/120",
  "issueCommentCount": 1,
  "renderedParts": [
    {
      "part": "body",
      "html": "<p>rendered:body</p>"
    },
    {
      "part": "issue_comment/501",
      "html": "<p>rendered:issue_comment/501</p>"
    }
  ],
  "timelineKinds": [
    "labeled",
    "comment",
    "closed"
  ],
  "requestLog": [
    "GET /api/plugin/github/issue?number=42",
    "POST /api/plugin/github/issue-timeline",
    "GET /api/plugin/github/issue-markdown?number=42&part=body",
    "GET /api/plugin/github/issue-markdown?number=42&part=issue_comment%2F501",
    "GET /api/plugin/github/issue?number=42",
    "POST /api/plugin/github/issue-refresh",
    "GET /api/plugin/github/issue?number=42"
  ],
  "prefetchPayloads": [
    {
      "records": [
        42,
        41
      ],
      "changed": true
    }
  ],
  "prRailSections": [
    "reviewers:3",
    "assignees:1",
    "milestone:1",
    "development:1",
    "participants:2"
  ],
  "links": [
    {
      "page": "issue",
      "when": "what is linked was not read",
      "says": "Not fetched yet"
    },
    {
      "page": "issue",
      "when": "nothing is linked",
      "says": null
    },
    {
      "page": "pull",
      "when": "its timeline was not read",
      "says": "Not fetched yet"
    },
    {
      "page": "pull",
      "when": "its timeline could not be read",
      "says": "Not fetched yet"
    },
    {
      "page": "pull",
      "when": "nothing is linked",
      "says": null
    }
  ],
  "prDescriptionEditedAt": "2026-12-24T11:10:00Z",
  "prComment201EditedAt": "2026-12-24T11:40:00Z",
  "prReview10Minimized": true,
  "domMount": {
    "shellWideForRail": true,
    "mainHasReadingColumn": true,
    "preservedDomOn304": true,
    "diagramsBalanced": true,
    "remedies": [
      {
        "when": "no read was answered",
        "button": "Retry",
        "sends": "GET /api/plugin/github/issue"
      },
      {
        "when": "the issue is not saved",
        "button": "Fetch issue",
        "sends": "POST /api/plugin/github/issue-refresh"
      },
      {
        "when": "the issue is saved, and its refresh failed",
        "button": "Retry",
        "sends": "POST /api/plugin/github/issue-refresh"
      }
    ]
  }
}
? 0
```
