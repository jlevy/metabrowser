---
cwd: ../..
sandbox: false
env:
  TZ: "UTC"
---
# Golden Test: Pulse Folder View, Telemetry, Releases, Refs, and Counterpart Routing

The `Pulse` (`L`) root folder view (`builtin_plugins/folder/pulse-view.js`, pure model
`builtin_plugins/folder/pulse-model.js`, stacked commit chart
`builtin_plugins/folder/pulse-timeline-chart.js`), the root `.view-header` latest
release link (`static/view-header.js`), the shared `mb.objects` projections
(`"github-activity"` and `"github-releases"`), `preferredView`, and
`mountCounterpart(..., { view: "pulse" })` (`static/plugin-sdk-views.js`) run
browserlessly against the exact production modules.
This transcript pins fragment parsing and formatting (`#pulse`, `#pulse-releases`,
`#pulse-refs`), KPIs and deduplicated contributor totals, churn window gating, weekday
pending states, 24h hourly continuity and multi-month `bucket_step` cadence axes,
stacked per-commit bars with pull request and stack grouping brackets and `Per commit` /
`By period` toggling, paginated GitHub releases with inert KPress notes and cache-cap
captions, two-column Branches and Tags with standalone inline ref menus and guarded
branch pinning, avatar `<img>` preservation across `refresh()`, GitHub `/pulse`
counterpart routing and restoration, listener cleanup on `dispose()`, and offline
local-only Git repositories.

Its last step gives the window’s pull request and issue counts from a whole list and
from the part of one that is held: there each is a lower bound, “5+”, and a zero is left
out.

```console
$ node tests/dom/pulse-session.js
{
  "steps": [
    {
      "step": "pure pulse-model: fragments, KPIs, churn gating, weekday pending, deduplicated contributors, offline tags & notices",
      "parsedFragments": {
        "plain": {
          "matched": true,
          "section": null
        },
        "releases": {
          "matched": true,
          "section": "releases"
        },
        "refs": {
          "matched": true,
          "section": "refs"
        },
        "sectionAmp": {
          "matched": true,
          "section": "releases"
        },
        "sectionQuery": {
          "matched": true,
          "section": "refs"
        },
        "legacyActivityReleases": {
          "matched": false,
          "section": null
        },
        "legacyActivityRefs": {
          "matched": false,
          "section": null
        },
        "unrelated": {
          "matched": false,
          "section": null
        }
      },
      "formattedFragments": {
        "base": "pulse",
        "releases": "pulse-releases",
        "refs": "pulse-refs"
      },
      "activeBranchNames": [
        "main",
        "feat/activity",
        "release/1,2"
      ],
      "ghSummary": {
        "status": "ready",
        "commitsTotal": 14,
        "nonMergeWindow": 11,
        "churnRequested30d": true,
        "churnState30d": "ready",
        "churnRequested1y": false,
        "prMerged": 5,
        "prOpenReady": 2,
        "issueBounded": true,
        "weekdaysReady": true,
        "weekdaysPendingWhileIndexing": true,
        "releaseTags": [
          "v2.0.0:latest",
          "v2.0.0-rc.1:pre"
        ],
        "branchPrChips": [
          "main:",
          "feat/activity:#52"
        ]
      },
      "dedupedContributors": {
        "active": 2,
        "total": 7,
        "href": "/view/#contributors"
      },
      "offlineSignedOut": {
        "releaseBacking": "none",
        "releaseCount": 0,
        "tagColumnCount": 1,
        "tagItem": {
          "name": "v1.0.0",
          "ref": "refs/tags/v1.0.0",
          "oid": "3333333333333333333333333333333333333333",
          "shortOid": "3333333",
          "commitHref": "/commit/3333333333333333333333333333333333333333",
          "updatedAt": "2026-12-01T00:00:00Z",
          "updatedEpoch": 1796083200,
          "current": false
        },
        "showNotice": false
      },
      "localNonGithub": {
        "releaseCount": 0,
        "tagColumnCount": 1,
        "showNotice": false
      },
      "rateLimitedNotice": {
        "show": true,
        "severity": "warning",
        "message": "GitHub rate limit reached.",
        "actionLabel": "Retry",
        "actionKind": "retry"
      },
      "tier1RateLimitedOverLocal": {
        "showNotice": false,
        "health": {
          "level": "degraded",
          "summary": "GitHub rate limit reached.",
          "resetAt": null,
          "refreshing": false
        }
      },
      "newerCacheNotice": {
        "show": true,
        "severity": "error",
        "message": "Saved GitHub data was written by a newer version of Metabrowser.",
        "actionLabel": "Reset saved data",
        "actionKind": "reset_data"
      }
    },
    {
      "step": "shared projections, preferredView, view-header release link, and counterpart routing",
      "preferredView": {
        "rootPulse": "pulse",
        "rootReleases": "pulse",
        "rootRefs": "pulse",
        "rootPulseQuery": "pulse",
        "subfolderPulse": null,
        "legacyActivityReleases": null,
        "legacyActivityRefs": null
      },
      "viewHeaderRelease": {
        "omitsReleaseLink": true,
        "omitsReleaseItem": true,
        "omitsCiItem": true
      },
      "ghActivityProjection": {
        "state": "current",
        "window": "7d",
        "revision": "gh-act-rev-7d",
        "seededReleaseTitle": "Version 2.0",
        "autoPostIssued": true,
        "customQueryIssued": true,
        "legacyBranchesParamNeverSent": true
      },
      "ghReleasesProjection": {
        "afterRelAuto": {
          "backing": "releases",
          "rowCount": 2,
          "totalCount": 3,
          "nextAfter": "v1:0123456789abcdef:2",
          "seededTitle": "Version 2.0",
          "autoPostIssued": true
        },
        "afterRelStale": {
          "generation": "fedcba9876543210",
          "rowCount": 2
        },
        "afterRelPage2": {
          "rowCount": 3,
          "nextAfter": null,
          "seededPage2Title": "Version 1.0"
        }
      },
      "counterpart": {
        "defaultHref": "https://github.com/octo/demo",
        "pulseHref": "https://github.com/octo/demo/pulse",
        "restoredHref": "https://github.com/octo/demo",
        "requestedViewPulse": true
      }
    },
    {
      "step": "mounted pulse view: 3 bands, paginated releases, two-column refs with inline menus, inert release notes, refresh, fragment handoff, local-only",
      "sheetInjected": true,
      "updatesRequestsMade": 0,
      "toolbarHasRefreshBtn": false,
      "releasesScrolled": true,
      "releasesPagination": {
        "previewCount": 5,
        "afterShowAll": 6,
        "afterLoadMore": 7
      },
      "weekdayBarsCount": 7,
      "kpiStripUsesSharedPrimitive": true,
      "releaseNotes": {
        "inertKpressRendered": true,
        "plainExcerptFallback": "Plain fallback notes for RC1.",
        "refreshedOnRev2": true,
        "fetchesForV2": 2
      },
      "pin": {
        "holdDelta": 1,
        "postedRef": "refs/heads/main"
      },
      "refsSectionSummary": {
        "branchChips": [
          "main",
          "feat/activity"
        ],
        "tagChips": [
          "v2.0.0"
        ],
        "badges": [
          "default"
        ],
        "refMenuItems": [
          "Copy Branch Name",
          "View This Branch"
        ],
        "branchPullSummary": {
          "href": "/pull/52",
          "title": "feat: Add Pulse tab",
          "number": "#52",
          "more": "+1"
        }
      },
      "refsFragmentHandoff": {
        "collapsedBefore": true,
        "expandedAfter": true,
        "scrolled": true
      },
      "refresh": {
        "returnedTrue": true,
        "avatarImgPreserved": true
      },
      "branchQueryLifecycle": {
        "coldBranchlessGhActivityCalls": 0,
        "firstGhActivityUrl": "GET /api/plugin/github/activity?window=30d&branch=main&branch=feat%2Factivity",
        "clearedBranchesQuery": "GET /api/plugin/github/activity?window=30d"
      },
      "counterpartCalls": [
        {
          "page": "/view/",
          "view": "pulse"
        },
        {
          "page": "/view/",
          "view": ""
        },
        {
          "page": "/view/",
          "view": "pulse"
        },
        {
          "page": "/view/",
          "view": ""
        }
      ],
      "listenersAdded": 2,
      "listenersLeaked": 0,
      "ghActivityCalled": true,
      "localOnly": {
        "githubCalls": 0,
        "updatesCalls": 0,
        "releasesHidden": true,
        "branchChip": "main",
        "tagChip": "v0.9.0",
        "tagHasAgeLabel": true,
        "tagCommitHref": "/commit/3333333333333333333333333333333333333333",
        "noticeCount": 0
      }
    },
    {
      "step": "timeline axes: 24h hourly continuity & UTC ticks, multi-month bucket_step, and Pulse DOM captions",
      "h24": {
        "bucketCount": 24,
        "caption": "Commits per hour · Last 24h (UTC)",
        "weekdayCaption": "Commits by weekday · Last 24h (UTC)",
        "tickCounts": {
          "narrow": 3,
          "medium": 5,
          "wide": 7
        },
        "mediumLabels": [
          "23:00",
          "05:00",
          "11:00",
          "17:00",
          "22:00"
        ],
        "nonZero24h": [
          {
            "start": "2026-12-20T02:00:00Z",
            "commits": 2,
            "label": "Dec 20, 02:00–03:00 UTC",
            "tooltip": "Dec 20, 02:00–03:00 UTC · 2 commits (1 author)"
          },
          {
            "start": "2026-12-20T14:00:00Z",
            "commits": 5,
            "label": "Dec 20, 14:00–15:00 UTC",
            "tooltip": "Dec 20, 14:00–15:00 UTC · 5 commits (2 authors)"
          },
          {
            "start": "2026-12-20T22:00:00Z",
            "commits": 1,
            "label": "Dec 20, 22:00–23:00 UTC",
            "tooltip": "Dec 20, 22:00–23:00 UTC · 1 commit (1 author)"
          }
        ]
      },
      "quarter": {
        "bucketStep": 3,
        "caption": "Commits per quarter · All time",
        "firstTooltip": "Jan – Mar 2024 · 4 commits (2 authors)"
      },
      "pulseDom": {
        "cadenceCaption": "Commits per hour · Last 24h (UTC)",
        "weekdayCaption": "Commits by weekday · Last 24h (UTC)",
        "slotCount": 24,
        "tickCount": 9,
        "firstTickLabel": "23:00"
      }
    },
    {
      "step": "stacked per-commit bars on Pulse: PR #N & Stack #S hierarchy brackets, mode toggle, local-only fallback, and shallow degradation",
      "githubStackedDom": {
        "timelineMode": "commits",
        "hasModeSwitcher": true,
        "caption": "5 commits · additions / deletions / merges · Last 30d",
        "barCount": 5,
        "addSegs": 3,
        "delSegs": 3,
        "mergeSegs": 1,
        "emptySegs": 1,
        "prBrackets": [
          {
            "tag": "A",
            "href": "/pull/51",
            "text": "#51",
            "gridColumn": "1 / 3"
          },
          {
            "tag": "A",
            "href": "/pull/52",
            "text": "#52",
            "gridColumn": "3 / 4"
          },
          {
            "tag": "A",
            "href": "/pull/77",
            "text": "#77",
            "gridColumn": "5 / 6"
          }
        ],
        "stackBrackets": [
          {
            "tag": "A",
            "href": "/stack/7",
            "text": "Stack #7",
            "gridColumn": "1 / 4"
          }
        ],
        "openedRoutes": [
          "/commit/aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
          "/pull/51",
          "/stack/7"
        ]
      },
      "afterSwitchToPeriod": {
        "timelineMode": "bucketed",
        "bucketSlots": 3,
        "stackedBars": 0
      },
      "afterSwitchBackToCommits": {
        "timelineMode": "commits",
        "stackedBars": 5
      },
      "localFallbackDom": {
        "githubCalls": 0,
        "barCount": 1,
        "prBracketTag": "SPAN",
        "prBracketHref": null,
        "prBracketText": "#77"
      },
      "shallowDegraded": {
        "commitBarCalls": 0,
        "hasModeSwitcher": false,
        "bucketSlots": 3,
        "stackedBars": 0,
        "noticeCount": 0
      }
    },
    {
      "step": "mb-qdt9 Pulse flicker kill, 304 ETag releases polling, and warm github-activity reuse",
      "recreatedLoading": 0,
      "releasesSpeculativePostBody": {
        "speculative": true
      },
      "releasesIfNoneMatchCount": 3,
      "releasesRefreshingNotifications": 2,
      "releasesSettledState": "current",
      "releasesSettledRev": "rel-2",
      "pullsKpiImmediatelyAvailable": true,
      "repoMetadataSpeculativeNoLoopPosts": 1,
      "releasesMidReadUpgradePosts": [
        {}
      ],
      "pulseStylesheetRetrySucceeded": true
    },
    {
      "step": "counts from a whole list, and from the part of one that is held",
      "whole": {
        "pulls": [
          "5 merged ·,  1,200 opened",
          "1,198 open"
        ],
        "issues": [
          "2 open",
          "4 opened ·,  0 closed"
        ],
        "bars": [
          {
            "said": "5 merged ·,  1,200 opened",
            "spoken": "Pull requests: 5 merged, 1,200 opened",
            "tips": [
              "Merged: 5",
              "Opened: 1,200"
            ]
          },
          {
            "said": "4 opened ·,  0 closed",
            "spoken": "Issues: 4 opened, 0 closed",
            "tips": [
              "Opened: 4"
            ]
          }
        ]
      },
      "part": {
        "pulls": [
          "5+ merged ·,  1,200+ opened",
          "1,198 open"
        ],
        "issues": [
          "2 open",
          "4+ opened"
        ],
        "bars": [
          {
            "said": "5+ merged ·,  1,200+ opened",
            "spoken": "Pull requests: 5+ merged, 1,200+ opened",
            "tips": [
              "Merged: 5+",
              "Opened: 1,200+"
            ]
          },
          {
            "said": "4+ opened",
            "spoken": "Issues: 4+ opened",
            "tips": [
              "Opened: 4+"
            ]
          }
        ]
      },
      "wholeNone": {
        "pulls": [
          "0 merged ·,  0 opened",
          "1,198 open"
        ],
        "issues": [
          "2 open",
          null
        ],
        "bars": []
      },
      "partNone": {
        "pulls": [
          "1,198 open",
          null
        ],
        "issues": [
          "2 open",
          null
        ],
        "bars": []
      }
    }
  ]
}
? 0
```

<!-- This document follows common-doc-guidelines.md.
See github.com/jlevy/practical-prose and review guidelines before editing.
-->
