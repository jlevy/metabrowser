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
        "refs": {
          "matched": true,
          "section": "refs",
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
        "refs": "activity-refs",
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
        "refPill": {
          "name": "main",
          "label": "main",
          "kind": "local",
          "ref": "refs/heads/main"
        },
        "detailText": "main",
        "expandable": true,
        "memberCount": 3
      },
      "feedRefAndShaPills": {
        "commitSha": "1111111",
        "releaseTagPill": {
          "name": "v2.0.0",
          "label": "v2.0.0",
          "kind": "tag",
          "ref": "refs/tags/v2.0.0"
        }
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
        "showNotice": false,
        "coverageSummary": "Local Git only — sign in with gh for PR and GitHub activity"
      },
      "localNonGithub": {
        "releaseCount": 0,
        "tagColumnCount": 1,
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
        "rootRefs": "activity",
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
        "activityHref": "https://github.com/octo/demo/pulse",
        "restoredHref": "https://github.com/octo/demo",
        "requestedViewActivity": true
      }
    },
    {
      "step": "mounted activity view: 4 bands, paginated releases, two-column refs with inline menus, inert release notes, clumped disclosure, load more, cadence click, refresh, fragment handoff, local-only",
      "sheetInjected": true,
      "toolbarHasRefreshBtn": false,
      "releasesScrolled": true,
      "releasesPagination": {
        "previewCount": 5,
        "afterShowAll": 6,
        "afterLoadMore": 7
      },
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
          "title": "feat: Add Activity tab",
          "number": "#52",
          "more": "+1"
        }
      },
      "feedPillSummary": {
        "refChips": [
          "main",
          "v2.0.0"
        ]
      },
      "clumpedDisclosure": {
        "revealedMembers": [
          "feat(activity): add feed pagination",
          "feat(activity): add cadence click filter"
        ],
        "revealedMemberActors": [
          {
            "name": "Alice Octocat",
            "login": "@OctoAlice",
            "avatar": "https://avatars.githubusercontent.com/u/1?s=40"
          },
          {
            "name": "Alice Octocat",
            "login": "@OctoAlice",
            "avatar": "https://avatars.githubusercontent.com/u/1?s=40"
          }
        ]
      },
      "kpiStripUsesSharedPrimitive": true,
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
      "ghActivityCalled": true,
      "localOnly": {
        "githubCalls": 0,
        "releasesHidden": true,
        "branchChip": "main",
        "tagChip": "v0.9.0",
        "tagHasAgeLabel": true,
        "tagCommitHref": "/commit/3333333333333333333333333333333333333333",
        "coverageSummary": "Local Git only",
        "noticeCount": 0
      }
    },
    {
      "step": "overview shared updates upgrade, clickable sparkline, zero-duplicate switch, and contributors -> activity handoff",
      "overview": {
        "fullActivityHref": "/view/#activity",
        "releasesCountHref": "/view/#activity-releases",
        "railReleaseHref": "/view/#activity-releases",
        "recentHeadingHasTally": false,
        "recentTitles": [
          "Merge pull request #52: Add Activity tab",
          "Pushes to main",
          "Published release v2.0.0"
        ],
        "recentRefChips": [
          "main",
          "v2.0.0"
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
            "path": "",
            "fragment": "activity-releases"
          },
          "opts": {
            "viewId": "activity"
          }
        },
        {
          "target": {
            "path": "",
            "fragment": "activity-releases"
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
    },
    {
      "step": "activity identity normalization: deduplicated KPI contributor totals and normalized feed/filter actors",
      "dedupedContributors": {
        "active": 2,
        "total": 7,
        "href": "/view/#contributors"
      },
      "resolvedAliasActorFilterLabel": "Alice Octocat (@OctoAlice)",
      "normalizedFeedRowActor": {
        "name": "Alice Octocat",
        "login": "OctoAlice",
        "avatarUrl": "https://avatars.githubusercontent.com/u/1?s=40"
      },
      "clumpedDisclosureLiveIdentity": {
        "before": {
          "name": "alice-laptop",
          "login": null,
          "avatar": null
        },
        "after": {
          "name": "Alice Octocat",
          "login": "@OctoAlice",
          "avatar": "https://avatars.githubusercontent.com/u/1?s=40"
        },
        "listeners": {
          "beforeExpand": 1,
          "whileOpen": 2,
          "afterClose": 1,
          "afterReopen": 2,
          "afterDispose": 0
        }
      }
    },
    {
      "step": "stacked per-commit bars on Activity: PR #N & Stack #S hierarchy brackets, mode toggle, local-only fallback, and shallow degradation",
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
    }
  ]
}
? 0
```
