---
cwd: ../..
sandbox: false
---
# Golden Test: `/pulls` Wide-Row Page and Pull-Request Object Bindings

The `/pulls` page (`builtin_plugins/github/pulls-page.js`) registers the `pull-request`
object type, the shared `pulls` collection, and the `("pull-request", "wide-row")` view
on `mb.objects`, then mounts inside the SDK view-header frame
(`mb.mountViewHeaderFrame`) over `mb.objects.mountList`. This browserless session pins
strict normalizer validation, pure `describePullWideRow` projections (branches, labels,
facets, ghost author, compact mode), in-place atomic facet updates preserving avatar
`<img>` identity, filter tab switching, and disposal.

Its last four steps open the page under a filter, the second over a route that fails for
the filter alone, the third over that route beside a list that says a failure of its
own, and the fourth over a stale list that its controller has not asked for yet, under a
filter that none of it matches.
They give, for each change of the list the rows come from, how often the page read them,
its header, its list, its status, and its foot, and in the last two how often the list’s
refresh was asked for.
The rules it follows have a session of their own,
`cli-ui-github-filtered-pulls.tryscript.md`.

```console
$ node tests/dom/github-pulls-page-session.js
{
  "steps": [
    {
      "step": "strict pull-request normalizer",
      "acceptedNumber": 42,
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
          "label": "missing base.ref",
          "error": "TypeError"
        },
        {
          "label": "non-array labels",
          "error": "TypeError"
        }
      ]
    },
    {
      "step": "pure describePullWideRow projections",
      "sameRepo": {
        "number": 42,
        "state": "open",
        "headLabel": "feat/item-42",
        "baseLabel": "main",
        "avatarAccepted": true,
        "labelColor": "d73a4a",
        "labelTip": "Something broken",
        "changes": {
          "files": 3,
          "additions": 24,
          "deletions": 5,
          "exact": true
        },
        "readiness": {
          "verdict": "ready",
          "tone": "success",
          "label": "Ready to merge"
        },
        "contributorId": "gh:ada"
      },
      "forkDraft": {
        "number": 41,
        "state": "draft",
        "authorName": "ghost",
        "headLabel": "forker/demo:patch-1",
        "baseLabel": "main",
        "density": "compact"
      },
      "staleGating": {
        "mergedReadiness": null,
        "headMismatchChanges": null,
        "headMismatchReadiness": null
      },
      "avatarAllowlist": {
        "arbitraryHttpsRejected": true,
        "dataUrlRejected": true
      },
      "labelTipUpdated": true
    },
    {
      "step": "/pulls wide-row page mount, counts, activation, live facets, filter URL sync, and disposal",
      "headerTitle": "Pull requests",
      "headerLineText": "",
      "headerSummaryNumbers": [],
      "headerTabs": [
        "Open 2",
        "Closed 1",
        "All 3"
      ],
      "counterpartPage": "/pulls",
      "initialRowNumbers": [
        "#42",
        "#41"
      ],
      "openedRoutes": [
        "/pull/42",
        "/pull/42"
      ],
      "assignedHrefs": [],
      "avatarPreserved": true,
      "imgCreationsDeltaAfterFacets": 0,
      "changesText": "+31−7",
      "readinessVerdict": "ready",
      "readinessTone": "success",
      "closedRowNumbers": [
        "#9"
      ],
      "pushedHrefs": [
        "/pulls?state=closed"
      ],
      "retelledAges": true,
      "labelRetriedAfter500": true,
      "pendingLabelAborted": true,
      "emptyAfterDispose": true
    },
    {
      "step": "attachSurface keeps polling and probes live across hidden Pulls tab",
      "refreshesBeforeAttach": 0,
      "refreshesAfterAttach": 1,
      "refreshesAfterProbe": 2,
      "timersKeptAfterHide": [
        "poll",
        "probe"
      ],
      "timersAfterDetach": 0
    },
    {
      "step": "publishPullFacets clears stale readiness/changes on merge, label update, and head push",
      "initialReadinessLabel": "Ready to merge",
      "initialChangesHeadPresent": true,
      "updatedReadinessLabel": "Approved to merge",
      "mergedReadiness": null,
      "headPushClearedChanges": true,
      "headPushClearedReadiness": true
    },
    {
      "step": "Load More paginates past DISPLAY_ROWS with stable button node and scrolled facets",
      "visibleAt500": true,
      "requestedPastIndex100": true,
      "stableButtonNode": true,
      "hiddenAt550": true,
      "reachedRow550": true,
      "expectedCount": 550
    },
    {
      "step": "cold ?state=closed, panel handoff, deferred pulls collection, and generation/feed isolation",
      "coldFirstState": "closed",
      "closedTabActiveOnColdLoad": true,
      "deferredInitialCount": 0,
      "deferredInitialFreshness": "pending",
      "deferredWokeUp": true,
      "panelFilterNotClobbered": true,
      "sidebarWantNotClobbered": true,
      "activatedViaShownPanel": true,
      "activatedViaOpenRouteWhenPanelHidden": true,
      "fallbackPreservedClosed": true,
      "titleUpdatedAtSameTimestamp": true,
      "titleProtectedAcrossFilterSwitch": true,
      "droppedPrunedFromFallbackMap": true
    },
    {
      "step": "parameterized pulls collection reports per-filter freshness and guards cross-filter actions",
      "invalidCollectionRejected": true,
      "invalidSourceRejected": true,
      "openInitialCount": 500,
      "openInitialFreshness": "current",
      "unfetchedClosedCount": 0,
      "unfetchedClosedFreshness": "absent",
      "crossFilterGuarded": true,
      "closedAfterSwitchCount": 1,
      "closedAfterSwitchFreshness": "stale",
      "openWhileClosedActiveCount": 500,
      "openWhileClosedActiveFreshness": "current",
      "openRefreshBlockedWhileClosedActive": true,
      "closedRefreshTargetedClosed": true,
      "emptyFetchedAllCount": 0,
      "emptyFetchedAllFreshness": "current"
    },
    {
      "step": "hidden attachSurface prefetch watch reads GET pulls-prefetch and emits listedFiles",
      "prefetchPosts": 1,
      "listingCalled": true,
      "watchScheduled": true,
      "prefetchGets": 1,
      "listedCalls": [
        {
          "numbers": [
            10
          ],
          "idle": true
        }
      ],
      "timersAfterOffline": 0
    },
    {
      "step": "panel handoff avoids duplicate history push and handles direct activeSession replacement",
      "pushedBeforeHandoff": [
        "/pulls?state=closed"
      ],
      "pushedAfterHandoff": [
        "/pulls?state=closed"
      ],
      "panel1FilterChangedCount": 0,
      "panel1FilterAfterHandoff": "closed",
      "rowsOnPanel1": [
        "#90"
      ],
      "rowsAfterDirectReplace": [
        "#99"
      ],
      "rowsAfterPanel2FilterSwitch": [
        "#98"
      ]
    },
    {
      "step": "a filtered page follows its list",
      "entries": [
        {
          "when": "an earlier version saved the list, which is being read again",
          "reads": 1,
          "header": "Refreshing…",
          "list": "skeleton",
          "status": ""
        },
        {
          "when": "the list is checked, and has not moved",
          "reads": 0,
          "header": "Refreshing…",
          "list": "skeleton",
          "status": ""
        },
        {
          "when": "it is read, and the row stored without its milestone has it",
          "reads": 1,
          "header": "1 matching pull request",
          "list": "#2 v1",
          "status": ""
        },
        {
          "when": "five minutes at rest",
          "reads": 0,
          "header": "1 matching pull request",
          "list": "#2 v1",
          "status": ""
        },
        {
          "when": "the list moves, and the read for it ends at its deadline",
          "reads": 1,
          "header": "1 matching pull request",
          "list": "#2 v1",
          "status": "The server did not answer. Showing the pull requests last loaded. [Retry]",
          "waits": true
        },
        {
          "when": "five minutes later",
          "reads": 0,
          "header": "1 matching pull request",
          "list": "#2 v1",
          "status": "The server did not answer. Showing the pull requests last loaded. [Retry]"
        },
        {
          "when": "Retry",
          "reads": 1,
          "header": "1 matching pull request",
          "list": "#2 v1",
          "status": ""
        },
        {
          "when": "the milestone of the one that matched is changed",
          "reads": 1,
          "header": "0 matching pull requests",
          "list": "No pull requests match the current filters. [Clear filters]",
          "status": ""
        },
        {
          "when": "five more minutes at rest",
          "reads": 0,
          "header": "0 matching pull requests",
          "list": "No pull requests match the current filters. [Clear filters]",
          "status": "",
          "sameButton": true
        },
        {
          "when": "GitHub cannot be reached, and is asked again",
          "reads": 0,
          "header": "0 matching pull requests·Refreshing…",
          "list": "No pull requests match the current filters. [Clear filters]",
          "status": "",
          "sameButton": true
        },
        {
          "when": "Clear filters",
          "reads": 0,
          "header": "",
          "list": "#3, #2 v2, #1",
          "status": "",
          "address": "/pulls"
        },
        {
          "when": "every one is closed",
          "reads": 0,
          "header": "",
          "list": "No open pull requests.",
          "status": ""
        },
        {
          "when": "GitHub is asked again",
          "reads": 0,
          "header": "Refreshing…",
          "list": "No open pull requests.",
          "status": "",
          "asked": true
        }
      ]
    },
    {
      "step": "a filtered page whose route fails",
      "entries": [
        {
          "when": "it opens, and the list is not answered yet",
          "reads": 1,
          "header": "Refreshing…",
          "list": "",
          "status": "The list could not be loaded. [Retry]"
        },
        {
          "when": "the list is answered",
          "reads": 0,
          "header": "",
          "list": "",
          "status": "The list could not be loaded. [Retry]"
        },
        {
          "when": "five minutes later",
          "reads": 0,
          "header": "",
          "list": "",
          "status": "The list could not be loaded. [Retry]"
        },
        {
          "when": "Retry, once the route answers",
          "reads": 1,
          "header": "150 matching pull requests",
          "list": "18 rows, #150 v1 to #133 v1",
          "status": "",
          "foot": "[Load more pull requests]"
        },
        {
          "when": "the list moves",
          "reads": 1,
          "header": "150 matching pull requests",
          "list": "18 rows, #150 v1 to #133 v1",
          "status": "The list could not be loaded. Showing the pull requests last loaded. [Retry]",
          "foot": "[Load more pull requests]"
        },
        {
          "when": "five minutes after that",
          "reads": 0,
          "header": "150 matching pull requests",
          "list": "18 rows, #150 v1 to #133 v1",
          "status": "The list could not be loaded. Showing the pull requests last loaded. [Retry]",
          "foot": "[Load more pull requests]"
        },
        {
          "when": "it moves again, once the route answers",
          "reads": 1,
          "header": "150 matching pull requests",
          "list": "18 rows, #150 v1 to #133 v1",
          "status": "",
          "foot": "[Load more pull requests]"
        },
        {
          "when": "Load more",
          "reads": 1,
          "header": "150 matching pull requests",
          "list": "18 rows, #150 v1 to #133 v1",
          "status": "The list could not be loaded. Showing the pull requests last loaded. [Retry]",
          "foot": "[Load more pull requests]"
        },
        {
          "when": "five minutes after Load more",
          "reads": 0,
          "header": "150 matching pull requests",
          "list": "18 rows, #150 v1 to #133 v1",
          "status": "The list could not be loaded. Showing the pull requests last loaded. [Retry]",
          "foot": "[Load more pull requests]"
        },
        {
          "when": "Load more, once the server has stopped",
          "reads": 1,
          "header": "150 matching pull requests",
          "list": "18 rows, #150 v1 to #133 v1",
          "status": "The server did not answer. Showing the pull requests last loaded. [Retry]",
          "foot": "[Load more pull requests]"
        },
        {
          "when": "five minutes without it",
          "reads": 0,
          "header": "150 matching pull requests",
          "list": "18 rows, #150 v1 to #133 v1",
          "status": "The server did not answer. Showing the pull requests last loaded. [Retry]",
          "foot": "[Load more pull requests]"
        },
        {
          "when": "it is back",
          "reads": 1,
          "header": "150 matching pull requests",
          "list": "18 rows, #150 v1 to #133 v1",
          "status": ""
        }
      ]
    },
    {
      "step": "a filtered page whose read fails beside the list's",
      "entries": [
        {
          "when": "the list says its own failure, and the filter's read fails",
          "reads": 1,
          "header": "",
          "list": "",
          "status": "The list could not be loaded. [Retry]",
          "asks": 1
        },
        {
          "when": "Retry, once the route answers",
          "reads": 1,
          "header": "150 matching pull requests",
          "list": "18 rows, #150 v1 to #133 v1",
          "status": "GitHub could not find this repository or grant access to it. Showing the pull requests last loaded. [Retry]",
          "foot": "[Load more pull requests]",
          "asks": 1
        }
      ]
    },
    {
      "step": "a filtered page over a stale list not asked for yet",
      "entries": [
        {
          "when": "a stale list, before it is asked for",
          "reads": 1,
          "header": "Refreshing…",
          "list": "skeleton",
          "status": "",
          "asks": 0
        },
        {
          "when": "it is asked for, and nothing is due",
          "reads": 0,
          "header": "0 matching pull requests",
          "list": "No pull requests match the current filters. [Clear filters]",
          "status": "",
          "asks": 1
        }
      ]
    },
    {
      "step": "pulls page applyStateFromSidebar preserves filtered query params",
      "synced": true,
      "url": "/pulls?state=closed&q=filtered&label=bug&density=compact"
    }
  ]
}
? 0
```
