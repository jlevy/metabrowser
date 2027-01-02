---
cwd: ../..
sandbox: false
env:
  TZ: "UTC"
---
# Golden Test: Root View-Header Repository Standing and Overview Two-Section Split (`Pulse Overview` & `Recent Activity`)

The root `.view-header` standing line (`RP-3 = A`, `static/view-header.js` and
`static/plugin-sdk-views.js`) and the sibling `Pulse Overview` (`repo.pulse`,
`data-section="pulse-overview"`) and `Recent Activity` (`repo.recent-activity`,
`data-section="recent-activity"`) Overview panels (amended `RP-1`,
`builtin_plugins/folder/overview.js` and `builtin_plugins/folder/repo-pulse-panel.js`,
ordered ahead of `File Overview` via `overview-registry.js`) share one `"git-pulse"`
(`revision`-scoped), one `"updates"` (`revision`-scoped), and one `"repo-metadata"`
(`repository`-scoped) projection in `mb.objects`. This browserless session pins compact
count formatting, standing badge/license/release/CI description and provisional honesty,
deterministic panel `order` sorting, pure local-Git vs GitHub pulse descriptions,
single-POST background refresh, idempotent same-revision updates, image-preserving
repaints, independent persisted collapse state, sibling heading actions, zero duplicate
fetches, pin-switch scope isolation, and plain-folder zero-request exclusion on the
exact production modules.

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
        }
      },
      "unsafeAndFailure": {
        "forkUrl": null,
        "licenseLabel": "Custom License",
        "licenseSpdx": null,
        "singularStar": "star"
      },
      "provisionalModes": {
        "pendingCold": "pending",
        "pendingCounters": 0,
        "absentIdle": "quiet",
        "absentHeld": "quiet",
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
        "repo.recent-activity",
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
        "contributorCount": 4,
        "contributorsTotal": 7,
        "recentKinds": [
          "commit:add pulse panel"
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
        "fallbackRecentReleaseTags": [
          "v1.2.0"
        ],
        "fallbackReleasesTotal": 3,
        "multiRecentReleases": [
          {
            "tagName": "v1.2.0",
            "title": "Demo 1.2.0",
            "isPrerelease": false,
            "hasPublishedEpoch": true
          },
          {
            "tagName": "v1.1.0",
            "title": "Demo 1.1.0",
            "isPrerelease": false,
            "hasPublishedEpoch": true
          },
          {
            "tagName": "v1.0.0",
            "title": "v1.0.0",
            "isPrerelease": false,
            "hasPublishedEpoch": true
          },
          {
            "tagName": "v0.9.0-rc.1",
            "title": "Release Candidate 1",
            "isPrerelease": true,
            "hasPublishedEpoch": true
          }
        ],
        "multiLatestMatchesFirst": true,
        "multiReleasesTotal": 8,
        "counts": [
          "branches:3:/view/#pulse-refs",
          "tags:2:/view/#pulse-refs",
          "releases:3:/view/#pulse-releases",
          "pulls:2:/pulls",
          "issues:5:/issues"
        ],
        "recentKinds": [
          "pull:/pull/41",
          "commit:/commit/abcdef1234567890abcdef1234567890abcdef12",
          "release:/view/#pulse-releases"
        ]
      },
      "failureNotice": {
        "showNotice": false,
        "level": "offline",
        "summary": "Could not reach GitHub.",
        "withoutLocalShow": true,
        "withoutLocalAction": "Retry"
      },
      "signedOutNotice": false,
      "newerCacheNotice": {
        "showNotice": true,
        "severity": "error",
        "actionKind": "reset_data",
        "actionLabel": "Reset saved data",
        "noticeText": "Saved GitHub data was written by a newer version of Metabrowser.",
        "description": "Fast offline-first repository browser."
      }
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
      "step": "Interleaving: GET absent then automatic POST keeps loading; a hold paints quiet and says why",
      "held": {
        "calls": {
          "metaGet": 1,
          "metaPost": 1
        },
        "beforePostAnswered": [
          {
            "work": "in_flight",
            "standingMode": "pending",
            "hasData": false,
            "descriptionHidden": false
          },
          {
            "work": "in_flight",
            "standingMode": "pending",
            "hasData": false,
            "descriptionHidden": false
          }
        ],
        "seenAfter": [
          {
            "work": "in_flight",
            "standingMode": "pending",
            "hasData": false,
            "descriptionHidden": false
          },
          {
            "work": "held",
            "standingMode": "quiet",
            "hasData": false,
            "descriptionHidden": true
          },
          {
            "work": "held",
            "standingMode": "quiet",
            "hasData": false,
            "descriptionHidden": true
          }
        ],
        "afterPostAnswered": {
          "work": "held",
          "standingMode": "quiet",
          "noticeText": "Background GitHub updates are paused to keep rate limit for your own requests. Next attempt after 12/20/26, 4:00 PM.Retry",
          "noticeButton": "Retry",
          "descriptionHidden": true,
          "descriptionText": "",
          "descriptionTip": null
        }
      },
      "job": {
        "calls": {
          "metaGet": 2,
          "metaPost": 1
        },
        "beforePostAnswered": [
          {
            "work": "in_flight",
            "standingMode": "pending",
            "hasData": false,
            "descriptionHidden": false
          },
          {
            "work": "in_flight",
            "standingMode": "pending",
            "hasData": false,
            "descriptionHidden": false
          }
        ],
        "seenAfter": [
          {
            "work": "in_flight",
            "standingMode": "pending",
            "hasData": false,
            "descriptionHidden": false
          },
          {
            "work": "idle",
            "standingMode": "ready",
            "hasData": true,
            "descriptionHidden": false
          },
          {
            "work": "idle",
            "standingMode": "ready",
            "hasData": true,
            "descriptionHidden": false
          }
        ],
        "afterPostAnswered": {
          "work": "idle",
          "standingMode": "ready",
          "noticeText": null,
          "noticeButton": null,
          "descriptionHidden": false,
          "descriptionText": "Fast local repository browser",
          "descriptionTip": "Fast local repository browser"
        }
      },
      "heldNoticeExpected": "Background GitHub updates are paused to keep rate limit for your own requests. Next attempt after 12/20/26, 4:00 PM."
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
          "href": "/issues"
        },
        {
          "key": "branches",
          "label": "Branches",
          "value": "4",
          "href": "/view/#pulse-refs"
        },
        {
          "key": "releases",
          "label": "Releases",
          "value": "2",
          "href": "/view/#pulse-releases"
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
            "fragment": "pulse-refs"
          },
          "opts": {
            "viewId": "pulse"
          }
        },
        {
          "target": {
            "path": "",
            "fragment": "pulse-releases"
          },
          "opts": {
            "viewId": "pulse"
          }
        }
      ],
      "fallbackRecentActor": "Alice Octocat",
      "fallbackRecentActorTip": "Alice Octocat (@OctoAlice)",
      "fallbackRecentAvatar": "https://avatars.githubusercontent.com/u/1?s=40"
    },
    {
      "step": "stacked per-commit bars: assignCommitGroups, PR/stack hierarchy, scaling, and Overview compact chart + graceful fallback",
      "eligibility": {
        "readyBounded": true,
        "atCap200": true,
        "overCap201": false,
        "zeroCommits": false,
        "shallow": false,
        "truncated": false,
        "indexing": false
      },
      "assignedSummary": {
        "caption": "8 commits · additions / deletions / merges · Last 30d",
        "stats": {
          "totalCommits": 8,
          "mergeCount": 1,
          "totalAdditions": 5043,
          "totalDeletions": 1023
        },
        "bars": [
          {
            "shortOid": "1111111",
            "barKind": "diff",
            "totalHeightPct": 33,
            "addPctOfBar": 67,
            "delPctOfBar": 33,
            "authorName": "Alice Octocat",
            "authorLogin": "OctoAlice",
            "prNumber": 11,
            "prFromCatalog": true,
            "stackNumber": 3
          },
          {
            "shortOid": "2222222",
            "barKind": "diff",
            "totalHeightPct": 100,
            "addPctOfBar": 80,
            "delPctOfBar": 20,
            "authorName": "Alice Octocat",
            "authorLogin": "OctoAlice",
            "prNumber": 11,
            "prFromCatalog": true,
            "stackNumber": 3
          },
          {
            "shortOid": "8888888",
            "barKind": "merge",
            "totalHeightPct": 40,
            "addPctOfBar": 0,
            "delPctOfBar": 0,
            "authorName": "Bob Local",
            "authorLogin": null,
            "prNumber": 12,
            "prFromCatalog": true,
            "stackNumber": 3
          },
          {
            "shortOid": "3333333",
            "barKind": "diff",
            "totalHeightPct": 38,
            "addPctOfBar": 100,
            "delPctOfBar": 0,
            "authorName": "Bob Local",
            "authorLogin": null,
            "prNumber": 13,
            "prFromCatalog": true,
            "stackNumber": null
          },
          {
            "shortOid": "4444444",
            "barKind": "diff",
            "totalHeightPct": 33,
            "addPctOfBar": 0,
            "delPctOfBar": 100,
            "authorName": "Bob Local",
            "authorLogin": null,
            "prNumber": null,
            "prFromCatalog": false,
            "stackNumber": null
          },
          {
            "shortOid": "5555555",
            "barKind": "diff",
            "totalHeightPct": 81,
            "addPctOfBar": 92,
            "delPctOfBar": 8,
            "authorName": "Alice Octocat",
            "authorLogin": "OctoAlice",
            "prNumber": null,
            "prFromCatalog": false,
            "stackNumber": null
          },
          {
            "shortOid": "6666666",
            "barKind": "empty",
            "totalHeightPct": 12,
            "addPctOfBar": 0,
            "delPctOfBar": 0,
            "authorName": "Alice Octocat",
            "authorLogin": "OctoAlice",
            "prNumber": null,
            "prFromCatalog": false,
            "stackNumber": null
          },
          {
            "shortOid": "9999999",
            "barKind": "diff",
            "totalHeightPct": 28,
            "addPctOfBar": 80,
            "delPctOfBar": 20,
            "authorName": "Bob Local",
            "authorLogin": null,
            "prNumber": 99,
            "prFromCatalog": false,
            "stackNumber": null
          }
        ],
        "prBrackets": [
          {
            "number": 11,
            "label": "#11",
            "startIndex": 0,
            "endIndex": 1,
            "fromCatalog": true,
            "linkable": true,
            "stackNumber": 3
          },
          {
            "number": 12,
            "label": "#12",
            "startIndex": 2,
            "endIndex": 2,
            "fromCatalog": true,
            "linkable": true,
            "stackNumber": 3
          },
          {
            "number": 13,
            "label": "#13",
            "startIndex": 3,
            "endIndex": 3,
            "fromCatalog": true,
            "linkable": true,
            "stackNumber": null
          },
          {
            "number": 99,
            "label": "#99",
            "startIndex": 7,
            "endIndex": 7,
            "fromCatalog": false,
            "linkable": true,
            "stackNumber": null
          }
        ],
        "stackBrackets": [
          {
            "number": 3,
            "label": "Stack #3",
            "startIndex": 0,
            "endIndex": 2,
            "linkable": true,
            "pullNumbers": [
              11,
              12
            ]
          }
        ],
        "tickCounts": {
          "narrow": 3,
          "medium": 4,
          "wide": 4
        }
      },
      "degraded": {
        "overCap": {
          "available": false,
          "mode": "bucketed",
          "reason": "over_cap"
        },
        "shallow": {
          "available": false,
          "mode": "bucketed",
          "reason": "shallow"
        },
        "indexing": {
          "available": false,
          "mode": "bucketed",
          "reason": "indexing"
        },
        "empty": {
          "available": false,
          "mode": "bucketed",
          "reason": null
        }
      },
      "overviewCompactDom": {
        "polledToReady": true,
        "barCount": 8,
        "addSegCount": 5,
        "delSegCount": 5,
        "mergeSegCount": 1,
        "emptySegCount": 1,
        "bracketCount": 0,
        "caption": "8 commits · additions / deletions / merges · All time",
        "navCalls": [
          {
            "route": "/commit/1111111111111111111111111111111111111111"
          },
          {
            "target": {
              "path": ""
            },
            "opts": {
              "viewId": "pulse"
            }
          }
        ]
      },
      "busyOverviewFallback": {
        "commitBarCalls": 0,
        "bucketedBarCount": 2,
        "stackedBarCount": 0,
        "caption": "Commits per week · All time"
      },
      "dense200AndLinkable": {
        "prBracketCount": 200,
        "prTrackDensity": "dense",
        "allMicroTier": true,
        "microLabelCount": 0,
        "nonLinkableStackLinkable": false,
        "nonLinkableStackTag": "SPAN"
      }
    },
    {
      "step": "Overview two-section split: sibling Pulse Overview & Recent Activity, independent persisted collapse, heading actions, zero duplicate fetches",
      "panelOrderIds": [
        "repo.pulse",
        "repo.recent-activity",
        "folder.file-overview",
        "folder.readme"
      ],
      "sectionNames": [
        "pulse-overview",
        "recent-activity",
        null,
        null
      ],
      "siblingSectionsNotNested": true,
      "headingActions": {
        "pulseLabel": "Full pulse",
        "pulseHref": "/view/#pulse",
        "pulseActionInsideToggle": false,
        "recentLabel": "All activity",
        "recentHref": "/view/#activity",
        "recentActionInsideToggle": false
      },
      "pulseHasNoActivityRows": true,
      "pulseDigestHasNoReleaseRows": true,
      "pulseBranchRows": 3,
      "railReleases": {
        "hasTally7": true,
        "allReleasesHref": "/view/#pulse-releases",
        "rows": [
          {
            "tag": "v2.0.0",
            "href": "/view/#pulse-releases",
            "rowTip": "Release 2.0",
            "hasAgeText": true,
            "ageHasTip": true
          },
          {
            "tag": "v1.9.0",
            "href": "/view/#pulse-releases",
            "rowTip": "Release 1.9",
            "hasAgeText": true,
            "ageHasTip": true
          },
          {
            "tag": "v1.8.0",
            "href": "/view/#pulse-releases",
            "rowTip": null,
            "hasAgeText": true,
            "ageHasTip": true
          },
          {
            "tag": "v1.7.0-rc.1",
            "href": "/view/#pulse-releases",
            "rowTip": "Release 1.7 RC1 (Pre-release)",
            "hasAgeText": true,
            "ageHasTip": true
          }
        ]
      },
      "recentActivityTitles": [
        "Split Pulse and Activity tabs",
        "Published release v2.0.0"
      ],
      "sharedFetchCounts": {
        "pulse": 1,
        "updates": 1,
        "meta": 1,
        "ghContrib": 1
      },
      "navCalls": [
        {
          "target": {
            "path": ""
          },
          "opts": {
            "viewId": "pulse"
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
            "fragment": "pulse-refs"
          },
          "opts": {
            "viewId": "pulse"
          }
        },
        {
          "target": {
            "path": "",
            "fragment": "pulse-releases"
          },
          "opts": {
            "viewId": "pulse"
          }
        },
        {
          "target": {
            "path": "",
            "fragment": "pulse-releases"
          },
          "opts": {
            "viewId": "pulse"
          }
        }
      ],
      "afterCollapsePulse": {
        "pulseExpanded": "false",
        "recentExpanded": "true"
      },
      "afterRemount1": {
        "pulseExpanded": "false",
        "recentExpanded": "true"
      },
      "afterRemount2": {
        "pulseExpanded": "true",
        "recentExpanded": "false"
      }
    },
    {
      "step": "mb-qdt9 decoupled Recent Activity, Overview loading preservation, and root idle preloading gates",
      "recreatedOverviewLoading": 0,
      "updatesStartedWhilePulseIndexing": true,
      "recentPaintedWhilePulseIndexing": [
        "Early updates row painted while git-pulse indexes"
      ],
      "ghManyReleases": {
        "preloadedSheets": [
          "pulse-tab.css",
          "activity.css",
          "contributors.css"
        ],
        "warmedPulse30dChurn": true,
        "warmedContributors": true,
        "activityPostBody": {
          "speculative": true
        },
        "releasesPostBody": {
          "speculative": true
        },
        "githubRequestCount": 9
      },
      "ghFewReleases": {
        "preloadedSheets": [
          "pulse-tab.css",
          "activity.css",
          "contributors.css"
        ],
        "warmedPulse30dChurn": true,
        "warmedContributors": true,
        "activityPostBody": {
          "speculative": true
        },
        "releasesPostBody": {
          "speculative": true
        },
        "githubRequestCount": 9
      },
      "ghRateLimited": {
        "preloadedSheets": [
          "pulse-tab.css",
          "activity.css",
          "contributors.css"
        ],
        "warmedPulse30dChurn": true,
        "warmedContributors": true,
        "activityPostBody": null,
        "releasesPostBody": null,
        "githubRequestCount": 2
      },
      "ghBudgetHeld": {
        "preloadedSheets": [
          "pulse-tab.css",
          "activity.css",
          "contributors.css"
        ],
        "warmedPulse30dChurn": true,
        "warmedContributors": true,
        "activityPostBody": {
          "speculative": true
        },
        "releasesPostBody": {
          "speculative": true
        },
        "githubRequestCount": 10,
        "githubPostsWhileHeld": 0
      },
      "localGitRoot": {
        "preloadedSheets": [
          "pulse-tab.css",
          "activity.css",
          "contributors.css"
        ],
        "warmedPulse30dChurn": true,
        "warmedContributors": true,
        "activityPostBody": null,
        "releasesPostBody": null,
        "githubRequestCount": 0
      },
      "subfolderCheck": {
        "preloadedSheets": [],
        "warmedPulse30dChurn": false,
        "warmedContributors": false,
        "activityPostBody": null,
        "releasesPostBody": null,
        "githubRequestCount": 2
      },
      "plainFolderCheck": {
        "preloadedSheets": [],
        "warmedPulse30dChurn": false,
        "warmedContributors": false,
        "activityPostBody": null,
        "releasesPostBody": null,
        "githubRequestCount": 0
      }
    }
  ]
}
? 0
```

## Top Contributors’ GitHub Identities

What Overview asks GitHub about its top contributors’ accounts.
The production panel, store, and `"github-contributors"` source run against
`tests/dom/contributors-recorded-server.js`, which answers the two contributors routes
as the server does, on a clock the session moves.
Each scene prints the requests since the scene before, with the time since Overview
opened, and then the Top Contributors rows, which carry `@login` once GitHub has named
an account.
Overview `inView` asks as the reader’s page, and Overview kept behind another
tab asks speculatively.

```console
$ node tests/dom/repo-pulse-session.js identities
{
  "stories": [
    {
      "story": "in view, Overview asks as the reader's page",
      "scenes": [
        {
          "when": "Overview opens",
          "inView": true,
          "asked": [
            "+0.00s GET contributors -> stale",
            "+0.00s POST {\"sample_oids\":[\"a11ce00\",\"b0b0000\",\"fae0000\"]} -> started"
          ],
          "rows": [
            "Alice",
            "Bob",
            "Fae"
          ]
        },
        {
          "when": "GitHub has answered",
          "inView": true,
          "asked": [
            "+0.25s GET contributors -> stale, a job is running (7 times, the last at +1.75s)",
            "+2.00s GitHub is asked about [\"a11ce00\",\"b0b0000\",\"fae0000\"] and answers",
            "+2.00s GET contributors -> current",
            "+2.00s POST {\"sample_oids\":[\"fae0000\"]} -> not_due"
          ],
          "rows": [
            "Alice @octo-alice",
            "Bob",
            "Fae"
          ]
        }
      ]
    },
    {
      "story": "a job fails, and Overview asks again when the backoff lifts",
      "scenes": [
        {
          "when": "Overview opens and its job fails",
          "inView": true,
          "asked": [
            "+0.00s GET contributors -> stale",
            "+0.00s POST {\"sample_oids\":[\"a11ce00\",\"b0b0000\",\"fae0000\"]} -> started",
            "+0.25s GET contributors -> stale, a job is running (7 times, the last at +1.75s)",
            "+2.00s GitHub is asked about [\"a11ce00\",\"b0b0000\",\"fae0000\"] and answers HTTP 500",
            "+2.00s GET contributors -> stale, held (backoff) until +62.00s"
          ],
          "rows": [
            "Alice",
            "Bob",
            "Fae"
          ]
        },
        {
          "when": "a second before the backoff lifts",
          "inView": true,
          "asked": [],
          "rows": [
            "Alice",
            "Bob",
            "Fae"
          ]
        },
        {
          "when": "the backoff lifts",
          "inView": true,
          "asked": [
            "+62.00s GET contributors -> stale",
            "+62.00s POST {\"sample_oids\":[\"a11ce00\",\"b0b0000\",\"fae0000\"]} -> started",
            "+62.25s GET contributors -> stale, a job is running (7 times, the last at +63.75s)",
            "+64.00s GitHub is asked about [\"a11ce00\",\"b0b0000\",\"fae0000\"] and answers",
            "+64.00s GET contributors -> current",
            "+64.00s POST {\"sample_oids\":[\"fae0000\"]} -> not_due"
          ],
          "rows": [
            "Alice @octo-alice",
            "Bob",
            "Fae"
          ]
        }
      ]
    },
    {
      "story": "a reader's Refresh is the ask: Overview puts no question of its own after it",
      "scenes": [
        {
          "when": "GitHub has answered",
          "inView": true,
          "asked": [
            "+0.00s GET contributors -> stale",
            "+0.00s POST {\"sample_oids\":[\"a11ce00\",\"b0b0000\",\"fae0000\"]} -> started",
            "+0.25s GET contributors -> stale, a job is running (7 times, the last at +1.75s)",
            "+2.00s GitHub is asked about [\"a11ce00\",\"b0b0000\",\"fae0000\"] and answers",
            "+2.00s GET contributors -> current",
            "+2.00s POST {\"sample_oids\":[\"fae0000\"]} -> not_due"
          ],
          "rows": [
            "Alice @octo-alice",
            "Bob",
            "Fae"
          ]
        },
        {
          "when": "the reader refreshes the page",
          "inView": true,
          "asked": [
            "+2.50s POST {\"sample_oids\":[\"a11ce00\",\"b0b0000\",\"fae0000\"],\"retry\":true} -> started",
            "+2.75s GET contributors -> current, a job is running (7 times, the last at +4.25s)",
            "+4.50s GitHub is asked about [\"b0b0000\",\"fae0000\"] and answers",
            "+4.50s GET contributors -> current"
          ],
          "rows": [
            "Alice @octo-alice",
            "Bob",
            "Fae"
          ]
        }
      ]
    },
    {
      "story": "Overview's ask gets no answer, then the reader's Refresh fails at GitHub: Overview asks again when that backoff lifts",
      "scenes": [
        {
          "when": "the server stops as Overview asks",
          "inView": true,
          "asked": [
            "+0.00s GET contributors -> stale",
            "+0.00s POST {\"sample_oids\":[\"a11ce00\",\"b0b0000\",\"fae0000\"]} is on its way",
            "+0.00s POST {\"sample_oids\":[\"a11ce00\",\"b0b0000\",\"fae0000\"]} gets no answer"
          ],
          "rows": [
            "Alice",
            "Bob",
            "Fae"
          ]
        },
        {
          "when": "the server is back and GitHub is not: the reader refreshes the page",
          "inView": true,
          "asked": [
            "+0.00s POST {\"sample_oids\":[\"a11ce00\",\"b0b0000\",\"fae0000\"],\"retry\":true} -> started",
            "+0.25s GET contributors -> stale, a job is running (7 times, the last at +1.75s)",
            "+2.00s GitHub is asked about [\"a11ce00\",\"b0b0000\",\"fae0000\"] and answers HTTP 500",
            "+2.00s GET contributors -> stale, held (backoff) until +62.00s"
          ],
          "rows": [
            "Alice",
            "Bob",
            "Fae"
          ]
        },
        {
          "when": "the backoff lifts",
          "inView": true,
          "asked": [
            "+62.00s GET contributors -> stale",
            "+62.00s POST {\"sample_oids\":[\"a11ce00\",\"b0b0000\",\"fae0000\"]} -> started",
            "+62.25s GET contributors -> stale, a job is running (7 times, the last at +63.75s)",
            "+64.00s GitHub is asked about [\"a11ce00\",\"b0b0000\",\"fae0000\"] and answers",
            "+64.00s GET contributors -> current",
            "+64.00s POST {\"sample_oids\":[\"fae0000\"]} -> not_due"
          ],
          "rows": [
            "Alice @octo-alice",
            "Bob",
            "Fae"
          ]
        }
      ]
    },
    {
      "story": "behind another tab Overview asks speculatively, and in view as the reader's page",
      "scenes": [
        {
          "when": "Overview is kept behind another tab, the speculative share spent",
          "inView": false,
          "asked": [
            "+0.00s GET contributors -> stale",
            "+0.00s POST {\"sample_oids\":[\"a11ce00\",\"b0b0000\",\"fae0000\"],\"speculative\":true} -> not_due"
          ],
          "rows": [
            "Alice",
            "Bob",
            "Fae"
          ]
        },
        {
          "when": "the reader opens Overview",
          "inView": true,
          "asked": [
            "+0.00s POST {\"sample_oids\":[\"a11ce00\",\"b0b0000\",\"fae0000\"]} -> started",
            "+0.25s GET contributors -> stale, a job is running (7 times, the last at +1.75s)",
            "+2.00s GitHub is asked about [\"a11ce00\",\"b0b0000\",\"fae0000\"] and answers",
            "+2.00s GET contributors -> current",
            "+2.00s POST {\"sample_oids\":[\"fae0000\"]} -> not_due"
          ],
          "rows": [
            "Alice @octo-alice",
            "Bob",
            "Fae"
          ]
        }
      ]
    }
  ]
}
? 0
```

## Recent Activity Highlights and Verb-First Rows

`selectOverviewEvents` prioritizes Tier-1 workflow milestones (landed stacks, releases,
pull request lifecycle, issues, and comments) and standalone Tier-2 Git events (direct
commits and unsubsumed tags) up to `OVERVIEW_PREVIEW_LIMIT` while suppressing Tier-3 ref
plumbing whenever higher-level events exist, falling back gracefully on local-only
repositories. `paintRecentActivityList` renders crisp verb badges via
`describeEventVerb`, entity refs (`Stack #N`, `#N`, tag chips), `gitMerge` checkmark
glyphs, `[💬 N]` comment tallies (hidden when zero), and preserved actor avatar `<img>`
nodes across repaints.

```console
$ node tests/dom/repo-pulse-session.js highlights
{
  "tier1Selection": [
    "stack-merged:pull-stack/12/stack-merged@2026-12-29T12:08:00Z",
    "merged:pull-request/42/merged@2026-12-29T12:06:00Z",
    "opened:pull-request/43/opened@2026-12-29T12:03:00Z",
    "release:release/RE_2/release@2026-12-29T12:02:00Z"
  ],
  "sparseSelection": [
    "tag-created@2026-12-29T12:09:00Z",
    "merged@2026-12-29T12:06:00Z",
    "commit@2026-12-29T12:00:00Z"
  ],
  "localGitMixedSelection": [
    "tag-created:v1.0.0",
    "commit:Local commit on trunk"
  ],
  "branchOnlyFallback": [
    "branch-created:feat/a",
    "branch-deleted:feat/old"
  ],
  "renderedRows": [
    {
      "href": "/stack/12",
      "iconClass": "repo-pulse-inline-icon repo-pulse-activity-icon pulse-digest-tone-merged",
      "iconHasCheckmark": false,
      "badgeText": "Stack landed",
      "badgeClass": "file-header-badge file-header-badge-compact pulse-digest-verb-badge pulse-digest-badge-merged",
      "entityRef": "Stack #12",
      "title": "Unified events model",
      "leadRef": null,
      "trailRef": "main",
      "actorIconOnly": true,
      "actorAriaLabel": "Alice Octocat",
      "actorTip": "Alice Octocat (@OctoAlice)",
      "actorHasAvatarImg": true,
      "actorHasFallbackGlyph": false,
      "commentVisible": true,
      "commentText": "6",
      "commentTip": "6 comments"
    },
    {
      "href": "/pull/42",
      "iconClass": "repo-pulse-inline-icon repo-pulse-activity-icon pulse-digest-tone-merged",
      "iconHasCheckmark": true,
      "badgeText": "Merged",
      "badgeClass": "file-header-badge file-header-badge-compact pulse-digest-verb-badge pulse-digest-badge-merged",
      "entityRef": "#42",
      "title": "Enclose wrapped button text and align Overview rows",
      "leadRef": null,
      "trailRef": null,
      "actorIconOnly": true,
      "actorAriaLabel": "Alice Octocat",
      "actorTip": "Alice Octocat (@OctoAlice)",
      "actorHasAvatarImg": true,
      "actorHasFallbackGlyph": false,
      "commentVisible": true,
      "commentText": "4",
      "commentTip": "4 comments"
    },
    {
      "href": "/pull/43",
      "iconClass": "repo-pulse-inline-icon repo-pulse-activity-icon pulse-digest-tone-neutral",
      "iconHasCheckmark": false,
      "badgeText": "Draft",
      "badgeClass": "file-header-badge file-header-badge-compact pulse-digest-verb-badge pulse-digest-badge-neutral",
      "entityRef": "#43",
      "title": "Draft follow-up cleanup",
      "leadRef": null,
      "trailRef": null,
      "actorIconOnly": true,
      "actorAriaLabel": "Bob",
      "actorTip": "Bob",
      "actorHasAvatarImg": false,
      "actorHasFallbackGlyph": true,
      "commentVisible": false,
      "commentText": null,
      "commentTip": null
    },
    {
      "href": "/view/#pulse-releases",
      "iconClass": "repo-pulse-inline-icon repo-pulse-activity-icon pulse-digest-tone-success",
      "iconHasCheckmark": false,
      "badgeText": "Released",
      "badgeClass": "file-header-badge file-header-badge-compact pulse-digest-verb-badge pulse-digest-badge-success",
      "entityRef": null,
      "title": "Demo 2.0",
      "leadRef": "v2.0.0",
      "trailRef": null,
      "actorIconOnly": true,
      "actorAriaLabel": "Alice Octocat",
      "actorTip": "Alice Octocat (@OctoAlice)",
      "actorHasAvatarImg": false,
      "actorHasFallbackGlyph": true,
      "commentVisible": false,
      "commentText": null,
      "commentTip": null
    }
  ],
  "commentClick": {
    "defaultPrevented": true,
    "propagationStopped": true,
    "navCalls": [
      "/pull/42#conversation"
    ]
  },
  "pr42AvatarPreserved": true
}
? 0
```
