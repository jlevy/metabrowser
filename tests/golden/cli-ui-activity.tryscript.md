---
cwd: ../..
sandbox: false
env:
  TZ: "UTC"
---
# Golden Test: Activity Folder View, Unified Feed, Shared Projections, and Counterpart Routing

The `Activity` (`Y`) root folder view (`builtin_plugins/folder/activity-view.js`, pure
model `builtin_plugins/folder/activity-model.js`), Overview’s upgraded Recent Activity
digest (`builtin_plugins/folder/repo-pulse-panel.js`), the `Contributors` -> `Activity`
handoff (`builtin_plugins/folder/contributors-view.js`), the root `.view-header` latest
release link (`static/view-header.js`), the shared `mb.objects` projections (`"updates"`
and `"github-activity"`), `mb.objects.mountList` (`static/object-list.js`),
`preferredView`, and `mountCounterpart(..., { view: "activity" })`
(`static/plugin-sdk-views.js`) run browserlessly against the exact production modules.
This transcript pins fragment parsing and formatting, UTC day-section grouping, clumped
update counts, churn window gating, weekday pending states, offline tag fallback,
rate-limit notices, `409 updates_stale` pagination restarts, inert KPress release notes
with plain-text fallback, guarded branch pinning, inline clumped-member disclosure,
cadence histogram bar narrowing, avatar `<img>` preservation across `refresh()`,
zero-duplicate Overview -> Activity projection sharing, counterpart URL switching and
restoration, listener cleanup on `dispose()`, and offline local-only Git repositories.

```console
$ node tests/dom/activity-session.js
{
  "steps": [
    {
      "step": "pure activity-model: fragments, day sections, feed rows, KPIs, churn gating, weekday pending, offline tags & notices",
      "parsedFragments": {
        "plain": {
          "matched": true,
          "section": null,
          "actor": null
        },
        "releases": {
          "matched": true,
          "section": "releases",
          "actor": null
        },
        "actorAmp": {
          "matched": true,
          "section": null,
          "actor": "gh:OctoAlice"
        },
        "actorQuery": {
          "matched": true,
          "section": null,
          "actor": "git:aaaaaaaaaaaa"
        },
        "unrelated": {
          "matched": false,
          "section": null,
          "actor": null
        }
      },
      "formattedFragments": {
        "base": "activity",
        "releases": "activity-releases",
        "actor": "activity&actor=gh%3AOctoAlice"
      },
      "daySections": {
        "today": {
          "id": "2026-12-20",
          "label": "Today",
          "collapsible": false
        },
        "yesterday": {
          "id": "2026-12-19",
          "label": "Yesterday",
          "collapsible": false
        },
        "older": {
          "id": "2026-12-09",
          "label": "Dec 9, 2026",
          "collapsible": false
        }
      },
      "forcePushBadge": "History rewrite",
      "updateCountsText": "3 pushes, 2 comments",
      "updateCountsSingular": "1 push, 1 comment",
      "clumpedRow": {
        "kind": "push",
        "badge": "Push",
        "pill": "3 pushes",
        "detailText": "main",
        "expandable": true,
        "memberCount": 3
      },
      "activeBranchNames": [
        "main",
        "feat/activity",
        "release/1,2"
      ],
      "overviewClumpedKinds": [
        {
          "id": "update:pull-request/52@2026-12-20T15:00:00Z",
          "kind": "pull",
          "icon": "pull"
        },
        {
          "id": "update:issue/9@2026-12-20T14:00:00Z",
          "kind": "issue",
          "icon": "issue"
        },
        {
          "id": "update:ref/refs/heads/main@2026-12-20T13:00:00Z",
          "kind": "commit",
          "icon": "gitCommitHorizontal"
        }
      ],
      "enrichedGitActorLabels": {
        "withName": "Alice Octocat (@OctoAlice)",
        "loginOnly": "@OctoAlice"
      },
      "unsafeRowHref": "#",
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
        "cadenceSelectedCount": 1,
        "weekdaysReady": true,
        "weekdaysPendingWhileIndexing": true,
        "releaseTags": [
          "v2.0.0:latest",
          "v2.0.0-rc.1:pre"
        ],
        "branchPrChips": [
          "main:",
          "feat/activity:#52"
        ],
        "kindChipLabels": [
          "all:9",
          "commits:4",
          "pulls:2",
          "refs:1",
          "releases:1",
          "issues:1"
        ],
        "hasMore": true
      },
      "offlineSignedOut": {
        "releaseSource": "tags",
        "fallbackTag": "v1.0.0",
        "fallbackPublishedAt": "2026-12-01T00:00:00Z",
        "fallbackPublishedEpoch": 1796083200,
        "fallbackCommitHref": "/commit/3333333333333333333333333333333333333333",
        "showNotice": false,
        "coverageSummary": "Local Git only — sign in with gh for PR and GitHub activity"
      },
      "localNonGithub": {
        "coverageSummary": "Local Git only",
        "showNotice": false
      },
      "rateLimitedNotice": {
        "show": true,
        "severity": "warning",
        "message": "GitHub rate limit reached.",
        "actionLabel": "Retry"
      }
    },
    {
      "step": "shared projections, preferredView, view-header release link, and counterpart routing",
      "preferredView": {
        "rootActivity": "activity",
        "rootReleases": "activity",
        "rootActorAmp": "activity",
        "rootActorQuery": "activity",
        "subfolderActivity": null
      },
      "viewHeaderRelease": {
        "descExternalHref": "https://github.com/octo/demo/releases/tag/v2.0.0",
        "htmlPointsToInAppFragment": true,
        "clickOpenedTarget": {
          "target": {
            "path": "",
            "fragment": "activity-releases"
          },
          "opts": {
            "viewId": "activity"
          }
        }
      },
      "updatesProjection": {
        "afterInitialPoll": {
          "rowCount": 3,
          "seededEventTitle": "Merge pull request #52: Add Activity tab",
          "seededUpdateTitle": "Pushes to main"
        },
        "afterStaleRestart": {
          "generation": "upd-gen-2",
          "rowCount": 3
        },
        "afterPage2": {
          "rowCount": 4,
          "nextAfter": null
        },
        "bareRefreshSupersededLoadMore": {
          "issuedFreshPage1WhileLoadMoreInFlight": true,
          "genAfterBareRefresh": "upd-gen-superseded-p1",
          "rowsAfterBareRefresh": 3,
          "genAfterLateLoadMoreResolved": "upd-gen-superseded-p1",
          "rowsAfterLateLoadMoreResolved": 3
        }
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
      "counterpart": {
        "defaultHref": "https://github.com/octo/demo",
        "activityHref": "https://github.com/octo/demo/pulse",
        "restoredHref": "https://github.com/octo/demo",
        "requestedViewActivity": true
      }
    },
    {
      "step": "mounted activity view: 3 bands, inert release notes, pin guard, clumped disclosure, load more, cadence click, refresh, fragment handoff, local-only",
      "sheetInjected": true,
      "toolbarHasRefreshBtn": false,
      "releasesScrolled": true,
      "weekdayBarsCount": 7,
      "initialSectionHeadings": [
        "Today",
        "Yesterday"
      ],
      "releaseNotes": {
        "inertKpressRendered": true,
        "plainExcerptFallback": "Plain fallback notes for RC1.",
        "refreshedOnRev2": true,
        "fetchesForV2": 2
      },
      "pin": {
        "holdDelta": 1,
        "postedRef": "main"
      },
      "clumpedDisclosure": {
        "revealedMembers": [
          "feat(activity): add feed pagination",
          "feat(activity): add cadence click filter"
        ]
      },
      "pagination": {
        "rowsBeforeLoadMore": 3,
        "rowsAfterLoadMore": 4
      },
      "cadenceFilter": {
        "narrowedRowCount": 1,
        "bucketChipText": "Dec 20, 2026 ×",
        "requestedBucketStart": true
      },
      "refresh": {
        "returnedTrue": true,
        "avatarImgPreserved": true,
        "updatesCallsDeltaDuringRefresh": 1
      },
      "branchQueryLifecycle": {
        "coldBranchlessGhActivityCalls": 0,
        "firstGhActivityUrl": "GET /api/plugin/github/activity?window=30d&branch=main&branch=feat%2Factivity",
        "clearedBranchesQuery": "GET /api/plugin/github/activity?window=30d"
      },
      "actorHandoff": {
        "actorChipText": "Contributor: Alice Octocat (@OctoAlice) ×",
        "actorFilteredRequest": true
      },
      "counterpartCalls": [
        {
          "page": "/view/",
          "view": "activity"
        },
        {
          "page": "/view/",
          "view": ""
        },
        {
          "page": "/view/",
          "view": "activity"
        },
        {
          "page": "/view/",
          "view": ""
        }
      ],
      "listenersAdded": 2,
      "listenersLeaked": 0,
      "zeroBranchRefsOnGithubMount": true,
      "ghActivityCalled": true,
      "localOnly": {
        "githubCalls": 0,
        "branchRefCalls": 0,
        "tagFallbackTag": "v0.9.0",
        "tagFallbackHasAgeLabel": true,
        "tagFallbackCommitHref": "/commit/3333333333333333333333333333333333333333",
        "coverageSummary": "Local Git only",
        "noticeCount": 0
      }
    },
    {
      "step": "overview shared updates upgrade, clickable sparkline, zero-duplicate switch, and contributors -> activity handoff",
      "overview": {
        "fullActivityHref": "/view/#activity",
        "recentHeadingHasTally": false,
        "recentTitles": [
          "Merge pull request #52: Add Activity tab",
          "Pushes to main",
          "Published release v2.0.0"
        ],
        "updatesGetsBeforeActivity": 1,
        "updatesGetsAfterActivity": 1,
        "zeroExtraUpdatesFetchOnSwitch": true
      },
      "contributorsHandoff": {
        "firstActivityLinkHref": "/view/#activity&actor=git%3Aaaaaaaaaaaaa",
        "secondActivityLinkHref": "/view/#activity&actor=git%3Abbbbbbbbbbbb"
      },
      "openedTargets": [
        {
          "target": {
            "path": ""
          },
          "opts": {
            "viewId": "activity"
          }
        },
        {
          "target": {
            "path": ""
          },
          "opts": {
            "viewId": "activity"
          }
        },
        {
          "target": {
            "path": "",
            "fragment": "contributor=git%3Abbbbbbbbbbbb"
          },
          "opts": {
            "replace": true,
            "viewId": "contributors"
          }
        },
        {
          "target": {
            "path": "",
            "fragment": "activity&actor=git%3Abbbbbbbbbbbb"
          },
          "opts": {
            "viewId": "activity"
          }
        }
      ]
    },
    {
      "step": "timeline axes: 24h hourly continuity & UTC ticks, multi-month bucket_step, and Activity DOM captions",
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
      "actDom": {
        "cadenceCaption": "Commits per hour · Last 24h (UTC)",
        "weekdayCaption": "Commits by weekday · Last 24h (UTC)",
        "slotCount": 24,
        "tickCount": 9,
        "firstTickLabel": "23:00"
      }
    }
  ]
}
? 0
```
