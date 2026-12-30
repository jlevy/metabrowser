---
cwd: ../..
sandbox: false
env:
  TZ: "UTC"
---
# Golden Test: Activity Folder View, Chronological Feed, Shared Projections, and Counterpart Routing

The streamlined `Activity` (`Y`) root folder view
(`builtin_plugins/folder/activity-view.js`, pure model
`builtin_plugins/folder/activity-model.js`), Overview’s upgraded Recent Activity digest
(`builtin_plugins/folder/repo-pulse-panel.js`), the `Contributors` -> `Activity` handoff
(`builtin_plugins/folder/contributors-view.js`), the shared `mb.objects` `"updates"`
projection, `mb.objects.mountList` (`static/object-list.js`), `preferredView`, and
`mountCounterpart(..., { view: "activity" })` (`static/plugin-sdk-views.js`) run
browserlessly against the exact production modules.
This transcript pins fragment parsing and formatting (`#activity`,
`#activity&actor=...`), UTC day-section grouping, clumped update counts, kind filter
pre-counts, actor identity normalization and live clumped-member disclosure hydration,
`409 updates_stale` pagination restarts, bare `refresh()` superseding in-flight
pagination, release row navigation to `#pulse-releases`, avatar `<img>` preservation
across `refresh()`, zero-duplicate Overview -> Activity projection sharing, GitHub
`/activity` counterpart URL switching and restoration, listener cleanup on `dispose()`,
and offline local-only Git repositories.

```console
$ node tests/dom/activity-session.js
{
  "steps": [
    {
      "step": "pure activity-model: fragments, day sections, feed rows, kind counts, actor labels & notices",
      "parsedFragments": {
        "plain": {
          "matched": true,
          "actor": null
        },
        "actorAmp": {
          "matched": true,
          "actor": "gh:OctoAlice"
        },
        "actorQuery": {
          "matched": true,
          "actor": "git:aaaaaaaaaaaa"
        },
        "legacyReleases": {
          "matched": false,
          "actor": null
        },
        "legacyRefs": {
          "matched": false,
          "actor": null
        },
        "pulse": {
          "matched": false,
          "actor": null
        },
        "unrelated": {
          "matched": false,
          "actor": null
        }
      },
      "formattedFragments": {
        "base": "activity",
        "actor": "activity&actor=gh%3AOctoAlice"
      },
      "daySections": {
        "live": {
          "id": "age:live",
          "label": "Live",
          "collapsible": false
        },
        "pastHour": {
          "id": "age:1h",
          "label": "Past hour",
          "collapsible": false
        },
        "pastDay": {
          "id": "age:24h",
          "label": "Past day",
          "collapsible": false
        },
        "pastWeek": {
          "id": "age:7d",
          "label": "Past week",
          "collapsible": false
        },
        "pastMonth": {
          "id": "age:30d",
          "label": "Past month",
          "collapsible": false
        },
        "older": {
          "id": "age:older",
          "label": "Older",
          "collapsible": false
        }
      },
      "forcePushBadge": "Force-pushed",
      "mergedTone": "merged",
      "updateCountsText": "3 pushes, 2 comments",
      "updateCountsSingular": "1 push, 1 comment",
      "clumpedRow": {
        "kind": "push",
        "badge": "Pushed",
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
      "overviewClumpedKinds": [
        {
          "id": "update:pull-request/52@2026-12-20T15:00:00Z",
          "kind": "pull",
          "icon": "messageSquare"
        },
        {
          "id": "update:ref/refs/heads/main@2026-12-20T13:00:00Z",
          "kind": "commit",
          "icon": "gitCommitHorizontal"
        },
        {
          "id": "update:issue/9@2026-12-20T14:00:00Z",
          "kind": "issue",
          "icon": "messageSquare"
        }
      ],
      "enrichedGitActorLabels": {
        "withName": "Alice Octocat (@OctoAlice)",
        "loginOnly": "@OctoAlice"
      },
      "unsafeRowHref": "#",
      "ghFeedSummary": {
        "status": "ready",
        "kindChipLabels": [
          "all:9",
          "pulls:2",
          "comments:0",
          "issues:1",
          "releases:1",
          "commits:6",
          "refs:2"
        ],
        "hasMore": true
      },
      "offlineSignedOut": {
        "showNotice": false,
        "coverageSummary": "Local Git only — sign in with gh for PR and GitHub activity"
      },
      "localNonGithub": {
        "coverageSummary": "Local Git only",
        "showNotice": false
      },
      "rateLimitedNotice": {
        "show": false,
        "severity": null,
        "message": null,
        "actionLabel": null
      },
      "rateLimitedHealth": {
        "level": "degraded",
        "summary": "GitHub rate limit reached.",
        "resetAt": null,
        "refreshing": false
      },
      "rateLimitedEmptyNotice": {
        "show": true,
        "severity": "warning",
        "message": "GitHub rate limit reached.",
        "actionLabel": "Retry",
        "actionKind": "retry"
      },
      "newerCacheNotice": {
        "show": true,
        "severity": "error",
        "message": "Saved GitHub data was written by a newer version of Metabrowser.",
        "actionLabel": "Reset saved data",
        "actionKind": "reset_data"
      },
      "heldGithubActivity": {
        "coverageSummary": "GitHub activity not loaded yet",
        "notice": {
          "show": true,
          "severity": "warning",
          "message": "Background GitHub updates are paused to keep rate limit for your own requests. Next attempt after 12/20/26, 4:00 PM.",
          "actionLabel": "Retry",
          "actionKind": "retry"
        },
        "expected": "Background GitHub updates are paused to keep rate limit for your own requests. Next attempt after 12/20/26, 4:00 PM."
      },
      "inFlightGithubActivity": {
        "coverageSummary": "Showing local Git activity while GitHub activity refreshes.",
        "showNotice": false
      },
      "coverageBar": {
        "all read": {
          "sources": {
            "Git commits": "ready",
            "Branches and tags": "ready",
            "Issues": "ready",
            "GitHub activity": "ready"
          },
          "bar": null,
          "feed": "No matching activity for the current filters."
        },
        "issues not fetched, the rest read": {
          "sources": {
            "Git commits": "ready",
            "Branches and tags": "ready",
            "Pull requests": "ready",
            "Issues": "pending"
          },
          "bar": "Pull requests since Nov 20, 2026 · Issues not loaded yet",
          "feed": "Issues not loaded yet."
        },
        "issues not read, the rest read": {
          "sources": {
            "Git commits": "ready",
            "Branches and tags": "ready",
            "Pull requests": "ready",
            "Issues": "failed"
          },
          "bar": "Pull requests since Nov 20, 2026 · Issues could not be loaded",
          "feed": "Issues could not be loaded."
        },
        "nothing of GitHub fetched, and nothing on its way": {
          "sources": {
            "Git commits": "ready",
            "Branches and tags": "ready",
            "Pull requests": "pending",
            "Issues": "pending",
            "GitHub activity": "held"
          },
          "bar": "Pull requests, Issues, GitHub activity not loaded yet",
          "feed": "Pull requests, Issues, GitHub activity not loaded yet."
        },
        "nothing of GitHub fetched, and it is on its way": {
          "sources": {
            "Git commits": "ready",
            "Branches and tags": "ready",
            "Issues": "pending"
          },
          "bar": "Showing local Git activity while GitHub activity refreshes.",
          "feed": "Issues not loaded yet."
        },
        "nobody signed in": {
          "sources": {
            "Git commits": "ready",
            "Branches and tags": "ready",
            "Issues": "pending",
            "GitHub activity": "failed"
          },
          "bar": "Local Git only — sign in with gh for PR and GitHub activity",
          "feed": "Issues not loaded yet. GitHub activity could not be loaded."
        },
        "nobody signed in, and Issues were asked for": {
          "sources": {
            "Git commits": "ready",
            "Branches and tags": "ready",
            "Issues": "failed",
            "GitHub activity": "failed"
          },
          "bar": "Local Git only — sign in with gh for PR and GitHub activity",
          "feed": "Issues, GitHub activity could not be loaded."
        },
        "nobody signed in, and only Issues were asked for": {
          "sources": {
            "Git commits": "ready",
            "Branches and tags": "ready",
            "Pull requests": "ready",
            "Issues": "failed",
            "GitHub activity": "ready"
          },
          "bar": "Local Git only — sign in with gh for PR and GitHub activity",
          "feed": "Issues could not be loaded."
        },
        "no repository on GitHub, and Git not read": {
          "sources": {
            "Git commits": "failed",
            "Branches and tags": "ready"
          },
          "bar": "Local Git only · Git commits could not be loaded",
          "feed": "Git commits could not be loaded."
        }
      }
    },
    {
      "step": "shared updates projection, preferredView, and counterpart /activity routing",
      "preferredView": {
        "rootActivity": "activity",
        "rootActorAmp": "activity",
        "rootActorQuery": "activity",
        "subfolderActivity": null,
        "legacyReleases": null,
        "legacyRefs": null
      },
      "updatesProjection": {
        "afterInitialPoll": {
          "rowCount": 3,
          "anchoredNow": 1766246399,
          "seededEventTitle": "Add Activity tab",
          "seededUpdateTitle": "Pushes to main"
        },
        "afterStaleRestart": {
          "generation": "upd-gen-2",
          "rowCount": 3
        },
        "afterPage2": {
          "rowCount": 4,
          "nextAfter": null,
          "anchoredNowPinnedOnPage2": true
        },
        "preserveOnStaleResult": {
          "rowCount": 3,
          "staleUpdateAvailable": true
        },
        "bareRefreshSupersededLoadMore": {
          "issuedFreshPage1WhileLoadMoreInFlight": true,
          "genAfterBareRefresh": "upd-gen-superseded-p1",
          "rowsAfterBareRefresh": 3,
          "genAfterLateLoadMoreResolved": "upd-gen-superseded-p1",
          "rowsAfterLateLoadMoreResolved": 3
        }
      },
      "counterpart": {
        "defaultHref": "https://github.com/octo/demo",
        "activityHref": "https://github.com/octo/demo/activity",
        "restoredHref": "https://github.com/octo/demo",
        "requestedViewActivity": true
      }
    },
    {
      "step": "mounted streamlined activity view: feed at top, zero telemetry bands, clumped disclosure, load more, refresh, actor handoff, local-only",
      "sheetInjected": true,
      "toolbarHasRefreshBtn": false,
      "telemetryBandsAboveFeed": 0,
      "pulseOrRefRequests": 0,
      "initialSectionHeadings": [
        "Past day",
        "Past week"
      ],
      "feedPillSummary": {
        "refChips": [
          "main",
          "main",
          "v2.0.0"
        ]
      },
      "releaseClickNav": {
        "target": {
          "path": "",
          "fragment": "pulse-releases"
        },
        "opts": {
          "viewId": "pulse"
        }
      },
      "clumpedDisclosure": {
        "revealedMembers": [
          "feat(activity): add feed pagination",
          "feat(activity): add kind filter chips"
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
      "pagination": {
        "rowsBeforeLoadMore": 3,
        "rowsAfterLoadMore": 4
      },
      "refresh": {
        "returnedTrue": true,
        "avatarImgPreserved": true,
        "updatesCallsDeltaDuringRefresh": 1
      },
      "actorHandoff": {
        "actorChipText": "Contributor: Alice Octocat (@OctoAlice)",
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
        "pulseCalls": 0,
        "coverageSummary": "Local Git only",
        "noticeCount": 0
      },
      "staleNotDue": {
        "whilePosting": {
          "feedReads": 1,
          "coverage": "Git commits since Nov 20, 2026 · Branches and tags since Nov 20, 2026 · Pull requests since Nov 20, 2026 · GitHub activity since Dec 1, 2026"
        },
        "feedReadsAfter": 1,
        "posts": 1
      }
    },
    {
      "step": "overview shared updates upgrade, clickable sparkline, zero-duplicate switch, and contributors -> activity handoff",
      "overview": {
        "allActivityHref": "/view/#activity",
        "releasesCountHref": "/view/#pulse-releases",
        "railReleaseHref": "/view/#pulse-releases",
        "recentHeadingHasTally": false,
        "recentTitles": [
          "Add Activity tab",
          "Pushes to main",
          "Version 2.0"
        ],
        "recentRefChips": [
          "main",
          "v2.0.0"
        ],
        "updatesGetsBeforeSwitchTo30d": 2,
        "updatesGetsAfterSwitchTo30d": 2,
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
            "viewId": "pulse"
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
      "step": "activity identity normalization: normalized feed/filter actors and live clumped disclosure hydration",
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
      "step": "activity review regressions: default branch hint, stale load-more guard, and fallback release href",
      "defaultBranchScope": {
        "beforeCache": "Default branch",
        "afterRepoMetadata": "Default branch (trunk)",
        "fromCachedPulse": "Default branch (main)",
        "extraPulseFetchesByActivity": 0
      },
      "staleLoadMoreGuard": {
        "disabledAfterStaleResolve": true,
        "allPage2FetchesBeforeResolveB": 1,
        "disabledAfterActiveResolve": false,
        "rowsAfterActiveResolve": 2
      },
      "fallbackReleaseHref": {
        "describedHref": "/view/#pulse-releases",
        "mountedAnchorHref": "/view/#pulse-releases"
      }
    },
    {
      "step": "mb-qdt9 flicker kill, zero duplicate updates race, 304 ETag polling, and speculative refresh",
      "recreatedLoading": 0,
      "updatesGetsWhileStalePrePost": 1,
      "updatesGetsAfterGhSettled": 2,
      "ghGetCount": 2,
      "speculativePostBody": {
        "speculative": true
      },
      "ifNoneMatchCount": 3,
      "refreshingNotificationCount": 2,
      "settledState": "current",
      "settledRev": "rev-2",
      "midReadUpgradePosts": [
        {}
      ],
      "concurrentSpecPostAborted": true,
      "stylesheetRetrySucceeded": true,
      "switchedUpdatesKeyRefreshed": true
    },
    {
      "step": "mb-05s5 mount settlement after Overview idle preload and Load more stale-cursor recovery",
      "updatesBeforeMount": 1,
      "updatesAfterFirstMount": 2,
      "rowsAfterFirstMount": 3,
      "updatesAfterSecondMount": 2,
      "window7dUpdatesCalls": 1,
      "staleLoadMoreAttempts": 1,
      "freshPage2Calls": 1,
      "rowsAfterStaleLoadMore": 4,
      "spuriousPage2AfterSupersede": 0
    },
    {
      "step": "events UI: verb-first rows, associated events (inline/lazy/stack), chips, Raw toggle, provenance, horizon, and end-of-window",
      "defaultWindowChipChecked": true,
      "chipSummary": [
        "all:All 5",
        "pulls:Pull Requests 2",
        "stacks:Stacks 1",
        "comments:Comments 2",
        "issues:Issues",
        "releases:Releases",
        "commits:Commits 4",
        "refs:Branches and Tags 3"
      ],
      "horizonDividerText": "GitHub comment and branch events end here; showing commits, pull requests, issues, and releases",
      "pr42MergedCheckGlyph": true,
      "pr42CommentText": "4",
      "stackDisclosureLabel": "Associated events (4)",
      "itemCallsAfterInlineExpand": 0,
      "stackPrTitles": [
        "Fix header 2-line title overlap",
        "Polish buttons and guide"
      ],
      "stackSubLabel": "1 merge commit, 1 deleted branch",
      "stackSubHasAriaControls": true,
      "stackSubRevealedCount": 2,
      "lazyItemRequestPinnedNow": true,
      "pr42ExpandedChildCount": 2,
      "pr42CollapsedAfterLeft": true,
      "pr42FocusKeptAfterLeft": true,
      "rowsPreservedOnScrolledStale": 3,
      "commitsAutoUngroupedUrl": true,
      "commitsProvenanceLabel": "via #42",
      "rawProvenanceLabels": [
        "via #42",
        "via Release v2.0.0"
      ],
      "navigatedRoutes": [
        "/pull/42#conversation",
        "/pull/42"
      ],
      "endFooterLabel30d": "End of 30d window",
      "endExpandButtons30d": [
        "Switch to 90d",
        "Show all history"
      ],
      "switchedTo90d": true
    }
  ]
}
? 0
```
