---
cwd: ../..
sandbox: false
env:
  TZ: "UTC"
---
# Golden Test: Root View-Header Repository Standing and Repository Pulse Overview Panel

The root `.view-header` standing line (`RP-3 = A`, `static/view-header.js` and
`static/plugin-sdk-views.js`) and the `Repository Pulse` Overview panel (`RP-1 = B`,
`builtin_plugins/folder/repo-pulse-panel.js`, ordered ahead of `File Overview` via
`overview-registry.js`) share one `"git-pulse"` (`revision`-scoped) and one
`"repo-metadata"` (`repository`-scoped) projection in `mb.objects`. This browserless
session pins compact count formatting, standing badge/license/release/CI description and
provisional honesty, deterministic panel `order` sorting, pure local-Git vs GitHub pulse
descriptions, single-POST background refresh, idempotent same-revision updates,
image-preserving repaints, pin-switch scope isolation, and plain-folder zero-request
exclusion on the exact production modules.

```console
$ node tests/dom/repo-pulse-session.js
{
  "steps": [
    {
      "step": "root header describeRepoStanding and compact counts",
      "githubRootCheck": {
        "root": true,
        "subfolder": false,
        "none": false
      },
      "compactSamples": [
        [
          0,
          "0"
        ],
        [
          42,
          "42"
        ],
        [
          999,
          "999"
        ],
        [
          1000,
          "1k"
        ],
        [
          12400,
          "12.4k"
        ],
        [
          1250000,
          "1.3M"
        ]
      ],
      "ready": {
        "mode": "ready",
        "badges": [
          "Public:muted",
          "Archived:warning",
          "Template:muted"
        ],
        "forkParent": {
          "name": "upstream/demo",
          "url": "https://github.com/upstream/demo"
        },
        "counters": [
          {
            "key": "stars",
            "display": "12.4k",
            "label": "stars",
            "tooltip": "12,400 stars"
          },
          {
            "key": "forks",
            "display": "342",
            "label": "forks",
            "tooltip": null
          },
          {
            "key": "watchers",
            "display": "1.1k",
            "label": "watchers",
            "tooltip": "1,050 watchers"
          }
        ],
        "license": {
          "label": "MIT",
          "spdxId": "MIT",
          "href": "/view/LICENSE",
          "tooltip": "MIT License"
        },
        "latestReleaseTag": "v1.2.0",
        "ci": {
          "state": "success",
          "label": "Passing",
          "tone": "success",
          "icon": "circleCheck"
        }
      },
      "unsafeAndFailure": {
        "forkUrl": null,
        "releaseHref": null,
        "licenseLabel": "Custom License",
        "licenseSpdx": null,
        "ci": {
          "state": "failure",
          "label": "Failing",
          "tone": "error",
          "icon": "circleX"
        },
        "singularStar": "star"
      },
      "pendingCiTone": "warning",
      "provisionalModes": {
        "pendingCold": "pending",
        "pendingCounters": 0,
        "quietSignedOut": "quiet",
        "quietCounters": 0,
        "hiddenLocal": "hidden"
      },
      "renderedContainsSvgAndSummaryNumber": true
    },
    {
      "step": "panel order and pure describeRepoPulse (local Git vs GitHub)",
      "ordered": [
        "repo.pulse",
        "folder.file-overview",
        "folder.readme"
      ],
      "rejectedOrder": true,
      "timeframeSample": {
        "label": "Nov 2024 – Dec 2024",
        "duration": "43 days"
      },
      "communityFiles": [
        [
          "License",
          "/view/LICENSE"
        ],
        [
          "Contributing",
          "/view/CONTRIBUTING.md"
        ],
        [
          "Security",
          "/view/SECURITY.md"
        ],
        [
          "Code of Conduct",
          "/view/CODE_OF_CONDUCT.md"
        ]
      ],
      "local": {
        "state": "ready",
        "commitsDefault": 10,
        "commitsAll": 14,
        "showAllCommits": true,
        "shallowSince": "2024-06-01",
        "counts": [
          "branches:3",
          "tags:2"
        ],
        "cadenceHeights": [
          67,
          0,
          100
        ],
        "cadenceFirstTip": "Nov 11 – Nov 17, 2024 · 4 commits (2 authors)",
        "contributorCount": 5,
        "contributorsTotal": 7,
        "recentKinds": [
          "commit:add pulse panel",
          "branch:Branch feature"
        ],
        "metadataNotice": false
      },
      "github": {
        "description": "Fast offline-first repository browser.",
        "homepage": {
          "url": "https://example.com/demo",
          "label": "example.com/demo"
        },
        "topics": [
          "git",
          "python"
        ],
        "hasRail": true,
        "counts": [
          "branches:3:/view/#activity-refs",
          "tags:2:/view/#activity-refs",
          "releases:3:/view/#activity-releases",
          "pulls:2:/pulls",
          "issues:5:https://github.com/octo/demo/issues"
        ],
        "recentKinds": [
          "pull:/pull/41",
          "commit:/commit/abcdef1234567890abcdef1234567890abcdef12",
          "release:/view/#activity-releases",
          "branch:/commit/1111111234567890abcdef1234567890abcdef12"
        ]
      },
      "failureNotice": {
        "showNotice": true,
        "severity": "error",
        "actionLabel": "Retry",
        "noticeText": "Could not reach GitHub."
      },
      "signedOutNotice": false
    },
    {
      "step": "live shared projections, polling, idempotent repaint, image preservation, pin switch, plain folder",
      "sharedNoDuplicatePost": true,
      "initialGetBeforeAutoPost": true,
      "gitPulsePolledToReady": true,
      "idempotentSameRevisionDelta": 0,
      "standingContains124kBefore": true,
      "standingContains125kAfter": true,
      "avatarImgPreserved": true,
      "repoStillCachedAfterPin": 12500,
      "contributorEvictedAfterPin": true,
      "pulseRefetchedAfterPin": true,
      "metaNotRefetchedAfterPin": true,
      "subfolderResolved": null,
      "plainFolderResolved": null,
      "plainFolderExtraRequests": 0
    },
    {
      "step": "A1: 409 pin_changed stops unbounded fetch loop and deduplicates pin-changed events",
      "requestsAfterInitial409": 1,
      "requestsAfterDuplicateEvent": 1,
      "hasChangedFlag": true,
      "renderedErrorWithoutLoading": true,
      "errorHasRetryButton": false,
      "duplicatePinInvalidationNotifications": 0
    },
    {
      "step": "A2: repo-metadata refresh() wakes on cancelWork() during poll sleep and next refresh succeeds",
      "firstOutcome": "settled",
      "secondOutcome": "settled",
      "starsAfterSecondRefresh": 250,
      "freshnessAfterSecondRefresh": "current"
    },
    {
      "step": "A3: onIdle()/re-acquire handles aborted read, mid-poll indexing/refreshing, and aborted cold POST",
      "sub1Settled": {
        "calls": 2,
        "freshnessOnReacquire": "pending",
        "freshnessAfterSettled": "current",
        "commits": 10
      },
      "sub2Resumed": {
        "idlePollsWhileAway": {
          "git": 1,
          "meta": 1
        },
        "gitStateAfterReturn": "ready",
        "metaStarsAfterReturn": 777
      },
      "sub3Recovered": {
        "postAttempts": 2,
        "starsAfterReturn": 999
      }
    },
    {
      "step": "A4: HTTP 500 surfaces error+Retry on Repository Pulse and quiet fallback on standing, recovering on retry",
      "during500": {
        "standingMode": "quiet",
        "hasLoadingSkeleton": false,
        "hasPulseError": true,
        "pulseRetryText": "Retry",
        "hasMetaNotice": true,
        "metaRetryText": "Retry"
      },
      "afterRecovery": {
        "standingMode": "ready",
        "standingHas124k": true,
        "hasPulseError": false,
        "hasMetaNotice": false,
        "hasCommitsBtn": true
      }
    },
    {
      "step": "A5-A9: topic cap, Treemap standing refresh & coalescing, href/tally/openCount hygiene, row replacement",
      "a7": {
        "latestCommitFallbackHref": "/commit/deadbeefdeadbeefdeadbeefdeadbeefdeadbeef",
        "contributorFallbackHref": "/view/#contributor=git%3Au1",
        "safePullHrefsOnly": [
          "/pull/4"
        ],
        "openPullsOmittedWithoutStanding": true,
        "contributorsHeadingHasTally": true,
        "activityHeadingHasTally": false
      },
      "a5": {
        "totalTopicChipsRendered": 7,
        "moreChipText": "+4 more",
        "moreChipTip": "topic-7, topic-8, topic-9, topic-10"
      },
      "a6": {
        "standingBefore124k": true,
        "standingAfter125k": true,
        "vcRefreshOutcome": true,
        "treemapRefreshes": 2,
        "postsAfterTreemapOnlyRefresh": 1,
        "coalescedAddedOnePost": true
      },
      "a9": {
        "rowOrderIds": [
          "git:u1",
          "git:u2"
        ],
        "secondContributorImgPreserved": true
      }
    },
    {
      "step": "B1-B2: failed refresh on unsettled snapshots preserves Retry/quiet fallback and maxPolls fails cleanly",
      "afterRetryStill500": {
        "calls": {
          "git": 2,
          "metaGet": 1,
          "metaPost": 2
        },
        "pulseFreshness": "stale",
        "pulseErrorHas500": true,
        "metaFreshness": "stale",
        "metaErrorHas500": true,
        "standingMode": "quiet",
        "hasMetaNotice": true,
        "metaRetryText": "Retry",
        "hasLoadingSkeleton": false,
        "hasPulseError": true,
        "pulseRetryText": "Retry"
      },
      "afterRefreshPoll500": {
        "calls": {
          "git": 3,
          "metaGet": 2,
          "metaPost": 3
        },
        "metaFreshness": "stale",
        "metaErrorHas500": true,
        "standingMode": "quiet",
        "hasMetaNotice": true,
        "metaRetryText": "Retry"
      },
      "afterMaxPolls": {
        "calls": {
          "git": 3,
          "metaGet": 3,
          "metaPost": 0
        },
        "pulseFreshness": "error",
        "pulseErrorTimedOut": true,
        "metaFreshness": "error",
        "metaErrorTimedOut": true,
        "standingMode": "quiet",
        "hasLoadingSkeleton": false,
        "hasPulseError": true,
        "pulseRetryText": "Retry",
        "hasMetaNotice": true,
        "metaRetryText": "Retry"
      },
      "afterRefreshMaxPolls": {
        "calls": {
          "git": 3,
          "metaGet": 5,
          "metaPost": 1
        },
        "metaFreshness": "stale",
        "metaErrorTimedOut": true,
        "standingMode": "quiet",
        "hasMetaNotice": true,
        "metaRetryText": "Retry"
      }
    },
    {
      "step": "shared pulse-timeline-chart: describeBucketUnit, responsive pickAxisTicks, and Overview timeline DOM",
      "captions": {
        "h24": "Commits per hour · Last 24h (UTC)",
        "d7": "Commits per day · Last 7d",
        "d30": "Commits per day · Last 30d",
        "w90d": "Commits per week · Last 90d",
        "w1y": "Commits per week · Last 1y",
        "m1All": "Commits per month · All time",
        "m2All": "Commits per 2 months · All time",
        "m3All": "Commits per quarter · All time",
        "m6All": "Commits per 6 months · All time",
        "inferredQuarter": "Commits per quarter · All time",
        "inferredTwoMonth": "Commits per 2 months · All time"
      },
      "ticks24h": {
        "counts": {
          "narrow": 3,
          "medium": 5,
          "wide": 7
        },
        "narrowLabels": [
          "00:00",
          "12:00",
          "23:00"
        ],
        "mediumLabels": [
          "00:00",
          "06:00",
          "12:00",
          "18:00",
          "23:00"
        ],
        "wideLabels": [
          "00:00",
          "04:00",
          "08:00",
          "12:00",
          "16:00",
          "20:00",
          "23:00"
        ],
        "allUnique": true
      },
      "ticks7d": {
        "counts": {
          "narrow": 3,
          "medium": 4,
          "wide": 7
        },
        "narrowLabels": [
          "Dec 1",
          "Dec 4",
          "Dec 7"
        ],
        "mediumLabels": [
          "Dec 1",
          "Dec 3",
          "Dec 5",
          "Dec 7"
        ],
        "wideLabels": [
          "Dec 1",
          "Dec 2",
          "Dec 3",
          "Dec 4",
          "Dec 5",
          "Dec 6",
          "Dec 7"
        ],
        "allUnique": true
      },
      "ticks30dSameMonth": {
        "counts": {
          "narrow": 3,
          "medium": 5,
          "wide": 7
        },
        "narrowLabels": [
          "Dec 1",
          "Dec 16",
          "Dec 30"
        ],
        "mediumLabels": [
          "Dec 1",
          "Dec 9",
          "Dec 16",
          "Dec 24",
          "Dec 30"
        ],
        "wideLabels": [
          "Dec 1",
          "Dec 6",
          "Dec 11",
          "Dec 16",
          "Dec 21",
          "Dec 26",
          "Dec 30"
        ],
        "allUnique": true
      },
      "ticks1y": {
        "counts": {
          "narrow": 3,
          "medium": 5,
          "wide": 7
        },
        "narrowLabels": [
          "Jan 2026",
          "Jul 2026",
          "Dec 2026"
        ],
        "mediumLabels": [
          "Jan 2026",
          "Apr 2026",
          "Jul 2026",
          "Oct 2026",
          "Dec 2026"
        ],
        "wideLabels": [
          "Jan 2026",
          "Mar 2026",
          "May 2026",
          "Jul 2026",
          "Sep 2026",
          "Nov 2026",
          "Dec 2026"
        ],
        "allUnique": true
      },
      "ticksQuarters": {
        "counts": {
          "narrow": 3,
          "medium": 5,
          "wide": 7
        },
        "narrowLabels": [
          "Jan 2020",
          "Jul 2022",
          "Oct 2024"
        ],
        "mediumLabels": [
          "Jan 2020",
          "Apr 2021",
          "Jul 2022",
          "Oct 2023",
          "Oct 2024"
        ],
        "wideLabels": [
          "Jan 2020",
          "Oct 2020",
          "Jul 2021",
          "Jul 2022",
          "Apr 2023",
          "Jan 2024",
          "Oct 2024"
        ],
        "allUnique": true
      },
      "overviewDom": {
        "caption": "Commits per quarter · All time",
        "sparkBucketsVar": "20",
        "tickCount": 9,
        "firstTick": {
          "index": 0,
          "label": "Jan 2020",
          "align": "start",
          "densities": "narrow medium wide"
        },
        "lastTick": {
          "index": 19,
          "label": "Oct 2024",
          "align": "end",
          "densities": "narrow medium wide"
        }
      }
    },
    {
      "step": "shared pulse-kpi-strip and pulse-digest-rows: Overview KPI navigation and alias identity normalization",
      "aliasNormalized": {
        "id": "gh:OctoAlice",
        "name": "Alice Octocat",
        "login": "OctoAlice",
        "avatarUrl": "https://avatars.githubusercontent.com/u/1?s=40",
        "isBot": false
      },
      "deduped": {
        "active": 2,
        "total": 4,
        "mergedWindowDuplicates": 1,
        "mergedTotalDuplicates": 1
      },
      "fallbackTopContributors": {
        "total": 3,
        "rows": [
          {
            "id": "gh:OctoAlice",
            "name": "Alice Octocat",
            "login": "OctoAlice",
            "commits": 12,
            "sharePct": 60,
            "barPct": 100,
            "lastActiveAt": "2026-12-20T12:00:00Z"
          },
          {
            "id": "git:cccccccccccc",
            "name": "Bob Local",
            "login": null,
            "commits": 8,
            "sharePct": 40,
            "barPct": 67,
            "lastActiveAt": "2026-12-17T08:00:00Z"
          }
        ]
      },
      "hasCompactStripClass": true,
      "standaloneHasClasses": true,
      "kpiCards": [
        {
          "key": "commits",
          "label": "Commits",
          "value": "42",
          "href": "/commit/aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"
        },
        {
          "key": "contributors",
          "label": "Contributors",
          "value": "4",
          "href": "/view/#contributors"
        },
        {
          "key": "pulls",
          "label": "Pulls",
          "value": "3 open",
          "href": "/pulls"
        },
        {
          "key": "issues",
          "label": "Issues",
          "value": "7 open",
          "href": "https://github.com/octo/demo/issues"
        },
        {
          "key": "branches",
          "label": "Branches",
          "value": "4",
          "href": "/view/#activity-refs"
        },
        {
          "key": "releases",
          "label": "Releases",
          "value": "2",
          "href": "/view/#activity-releases"
        }
      ],
      "openedNav": [
        {
          "route": "/commit/aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"
        },
        {
          "target": {
            "path": ""
          },
          "opts": {
            "viewId": "contributors"
          }
        },
        {
          "route": "/pulls"
        },
        {
          "target": {
            "path": "",
            "fragment": "activity-refs"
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
        }
      ],
      "fallbackRecentActor": "Alice Octocat",
      "fallbackRecentAvatar": "https://avatars.githubusercontent.com/u/1?s=40"
    }
  ]
}
? 0
```
