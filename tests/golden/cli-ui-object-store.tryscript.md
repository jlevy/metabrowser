---
cwd: ../..
sandbox: false
---
# Golden Test: Shared Object Store, Projection Handles, and SDK View-Header Frame

The browser object store (`mb.objects` in `static/plugin-sdk-views.js`) holds canonical
objects keyed by `(type, id)`, merges updates by `(feed, generation)` or `updated_at`,
keeps per-object facet lanes independent, coalesces concurrent `ensure()` reads with
independent per-caller cancellation, shares ref-counted collection and projection
handles across views, isolates revision-scoped entries across pin switches while
retaining repository-scoped entries, and bridges into `static/refresh-plan.js`. Beside
it, `static/view-header.js` exposes `renderFrameHtml` and `mountFrame` (reached through
`mb.mountViewHeaderFrame`) for shell-independent view headers.

```console
$ node tests/dom/object-store-session.js
{
  "steps": [
    {
      "step": "strict normalizer, merge precedence, and atomic keyed facets",
      "rejected": [
        {
          "label": "missing number",
          "error": "TypeError"
        },
        {
          "label": "invalid type token",
          "error": "TypeError"
        },
        {
          "label": "non-UTC timestamp",
          "error": "TypeError"
        }
      ],
      "titleAfterStale": "Initial title",
      "idempotentDelta": 0,
      "finalSummaryAndFacets": {
        "title": "Updated title",
        "readiness": {
          "verdict": "ready"
        },
        "changes": {
          "files": 3,
          "additions": 20,
          "deletions": 4
        }
      },
      "notificationCount": 4
    },
    {
      "step": "coalesced ensure with independent caller cancellation",
      "loadCalls": 1,
      "p1Aborted": true,
      "abortedWhileWaiterRemains": false,
      "company": "Analytical Engine",
      "cachedSame": true
    },
    {
      "step": "ref-counted shared projection handle and embedded object seeding",
      "reads": 1,
      "refreshes": 2,
      "initialStates": [
        "pending",
        "current"
      ],
      "seededContributor": "Ada",
      "refreshErrored": true,
      "afterFailure": {
        "freshness": "stale",
        "commits": 42
      },
      "afterSuccess": {
        "freshness": "current",
        "commits": 45
      }
    },
    {
      "step": "pin scoping, repository persistence, refresh-plan bridge, and closed shapes",
      "afterPinSwitch": {
        "commitPresent": false,
        "pullPresent": true
      },
      "afterRepoSwitch": {
        "pullPresent": false
      },
      "providedParts": [
        "pulls",
        "released:pulls"
      ],
      "badShapeRejected": true,
      "afterCursorRejected": true
    },
    {
      "step": "ref-counted shared collection handle: paging, refresh, live facet propagation, and release",
      "afterFirstPage": {
        "opened": 1,
        "ids": [
          "1"
        ],
        "freshness": "current"
      },
      "afterLoadMore": {
        "ids": [
          "1",
          "2"
        ],
        "pageCalls": 2
      },
      "facetNotifiedCollection": true,
      "afterRefresh": {
        "ids": [
          "3",
          "1"
        ],
        "refreshCalls": 1,
        "readinessKept": "ready"
      },
      "releasedAfterFirst": 0,
      "releasedAfterLast": 1
    },
    {
      "step": "SDK view-header frame renders, updates in place, and disposes cleanly",
      "htmlEscapedTitle": true,
      "htmlHasRuled": true,
      "initialHadRuled": true,
      "initialCounterpart": true,
      "sameElementAfterUpdate": true,
      "tabbedAfterUpdate": true,
      "ruledAfterClearingTabs": true,
      "hostEmptyAfterDispose": true
    }
  ]
}
```
