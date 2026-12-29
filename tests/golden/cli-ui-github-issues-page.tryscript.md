---
cwd: ../..
sandbox: false
env:
  TZ: "UTC"
---
# Golden Test: Shared GitHub List Chrome, `/issues` Page, and Issues Sidebar Panel

`builtin_plugins/github/github-list-chrome.js`, `builtin_plugins/github/issues-page.js`,
and `builtin_plugins/github/issues-panel.js` run browserlessly against the production
code here: shared query/URL codecs, label overflow partitioning, truthful empty states,
strict `issue` object normalization, pure `describeIssueWideRow` projections, `/issues`
wide-row mounting with faceted filtering, backfill advisories, pagination, and deferred
hidden sidebar startup with `has_issues_enabled === false` removal.

```console
$ node tests/dom/github-issues-page-session.js
{
  "steps": [
    {
      "step": "shared list query codec, label partition, and empty states",
      "parsedIssue": {
        "state": "closed",
        "substate": "not_planned",
        "q": "crash",
        "author": "ada",
        "labels": [
          "bug",
          "ui"
        ],
        "assignee": "none",
        "milestone": "v1.0",
        "type": "Bug",
        "review": null,
        "sort": "comments",
        "order": "asc",
        "density": "compact"
      },
      "issueHref": "/issues?state=closed&substate=not_planned&q=crash&author=ada&label=bug&label=ui&assignee=none&milestone=v1.0&type=Bug&sort=comments&order=asc&density=compact",
      "pullQueryIncludesWindowMode": true,
      "pullReview": "approved",
      "partitionedVisible": [
        "bug",
        "ui",
        "perf"
      ],
      "partitionedOverflowCount": 2,
      "partitionedOverflowTip": "docs, p1",
      "emptyDisabled": {
        "text": "Issues are disabled for this repository.",
        "canClearFilters": false
      },
      "emptyFiltered": {
        "text": "No issues match the current filters.",
        "canClearFilters": true
      },
      "emptyNotCached": {
        "text": "No issues saved yet. Refresh to fetch from GitHub.",
        "canClearFilters": false
      }
    },
    {
      "step": "issue normalizer and pure describeIssueWideRow",
      "acceptedNumber": 10,
      "rejected": [
        {
          "label": "non-integer number",
          "error": "TypeError"
        },
        {
          "label": "invalid state",
          "error": "TypeError"
        },
        {
          "label": "non-array labels",
          "error": "TypeError"
        }
      ],
      "openState": "open",
      "openAgeVerb": "opened",
      "openIssueType": "Bug",
      "openMilestone": "v1.0",
      "openSubIssues": {
        "total": 5,
        "completed": 2,
        "percent_completed": 40
      },
      "completedState": "completed",
      "completedAgeVerb": "closed",
      "completedBot": true,
      "completedEvilAvatarBlocked": true,
      "notPlannedState": "not_planned"
    },
    {
      "step": "/issues wide-row page mount, toolbar filtering, advisory, pagination, and disposal",
      "headerTitle": "Issues",
      "counterpartPage": "/issues",
      "initialRowNumbers": [
        "#10",
        "#9"
      ],
      "overflowBadge": "+1",
      "openedRoutes": [
        "/issue/10"
      ],
      "afterAuthorNumbers": [
        "#10"
      ],
      "pushedHrefs": [
        "/issues?author=ada",
        "/issues",
        "/issues?state=closed",
        "/issues?state=closed&density=compact"
      ],
      "advisoryVisible": true,
      "loadMoreVisibleBefore": true,
      "closedAfterLoadMore": [
        "#8",
        "#7"
      ],
      "loadMoreHiddenAfter": true,
      "compactDensityApplied": true,
      "densityRefetched": false,
      "refreshRegistered": [
        "page"
      ],
      "refreshReleased": [
        "page"
      ],
      "emptyAfterDispose": true
    },
    {
      "step": "issues sidebar panel deferred start, keyboard nav, and disabled callback",
      "requestsBeforeOverviewSettled": 0,
      "requestsAfterOverviewSettled": 1,
      "statusUsesNavMetadata": true,
      "statusSummaryNumbers": [
        "4",
        "2"
      ],
      "toolbarUsesNavRow": true,
      "toolbarHasTabBar": false,
      "moved": true,
      "activated": true,
      "openedFromPanel": [
        20
      ],
      "staleReturned": true,
      "requestsAfterStaleReload": 3,
      "disabledCalls": 1
    },
    {
      "step": "issues sidebar reveal parity, numbered shortcuts, home, and filtered state sync",
      "attachedShortcuts": [
        {
          "id": "github.issues.filter.open",
          "numbered": true,
          "value": "open"
        },
        {
          "id": "github.issues.filter.closed",
          "numbered": true,
          "value": "closed"
        },
        {
          "id": "github.issues.filter.all",
          "numbered": true,
          "value": "all"
        }
      ],
      "ariaCurrent202": "page",
      "tabIndex202": 0,
      "scrolledOnAgain": true,
      "filterAfterOutOfFilter": "closed",
      "ariaCurrent301": "page",
      "filterChanges": [
        "closed"
      ],
      "filterAfterHome": "open",
      "firstTabIndexAfterHome": 0,
      "anySelectedAfterHome": false,
      "synced": true,
      "urlAfterSidebarSync": "/issues?state=closed&q=crash&label=bug&density=compact",
      "sidebarFilterAfterSync": "closed"
    }
  ]
}
? 0
```
