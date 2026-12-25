---
cwd: ../..
sandbox: false
env:
  TZ: "UTC"
---
# Golden Test: Contributors Folder View, Profile Panel, Shared Projections, and Counterpart Routing

The `Contributors` (`C`) root folder view
(`builtin_plugins/folder/contributors-view.js`, pure model
`builtin_plugins/folder/contributors-model.js`), the Overview Top Contributors
drill-down (`builtin_plugins/folder/repo-pulse-panel.js`), and the shared `mb.objects`
projections (`"git-contributors"`, `"git-contributor"`, `"github-contributors"`) plus
`mountCounterpart(..., { view: "contributors" })` and `preferredView`
(`static/plugin-sdk-views.js`) run browserlessly against the exact production modules.
This transcript pins multi-email GitHub identity merging, bot and co-author filtering,
pull-request sorting, `@login` search, enrichment targeting, Contributor Profile
rendering (facts, safe-URL validation, collapsible merged-identities disclosure, touched
areas, recent commits, recent pull requests), Overview Top Contributors merging, cursor
pagination, avatar `<img>` preservation across `refresh()`, live `#contributor=<id>`
fragment handoff, counterpart URL switching and restoration, listener cleanup on
`dispose()`, and offline local-only Git repositories.

```console
$ node tests/dom/contributors-session.js
{
  "steps": [
    {
      "step": "pure model: multi-email GitHub merge, sorts, search, enrichment targets, profile, Overview merge",
      "mergedOrder": [
        {
          "rank": 1,
          "id": "gh:OctoAlice",
          "name": "Alice Octocat",
          "login": "OctoAlice",
          "commits": 7,
          "coauthored": 3,
          "shareLabel": "58.3%",
          "gitIds": [
            "git:aaaaaaaaaaaa",
            "git:cccccccccccc"
          ],
          "emailsCount": 2,
          "identity": "linked",
          "isBot": false,
          "sparklineCounts": [
            3,
            0,
            2,
            2
          ]
        },
        {
          "rank": 2,
          "id": "git:bbbbbbbbbbbb",
          "name": "Bob Local",
          "login": null,
          "commits": 3,
          "coauthored": 0,
          "shareLabel": "25%",
          "gitIds": [
            "git:bbbbbbbbbbbb"
          ],
          "emailsCount": 1,
          "identity": "unlinked",
          "isBot": false,
          "sparklineCounts": [
            1,
            0,
            2,
            0
          ]
        },
        {
          "rank": 3,
          "id": "gh:dependabot[bot]",
          "name": "Dependabot",
          "login": "dependabot[bot]",
          "commits": 2,
          "coauthored": 0,
          "shareLabel": "16.7%",
          "gitIds": [
            "git:dddddddddddd"
          ],
          "emailsCount": 1,
          "identity": "linked",
          "isBot": true,
          "sparklineCounts": [
            0,
            0,
            1,
            1
          ]
        }
      ],
      "noBotsIds": [
        "gh:OctoAlice",
        "git:bbbbbbbbbbbb"
      ],
      "sortPullsIds": [
        "gh:dependabot[bot]",
        "gh:OctoAlice",
        "git:bbbbbbbbbbbb"
      ],
      "sortNameIds": [
        "gh:OctoAlice",
        "git:bbbbbbbbbbbb",
        "gh:dependabot[bot]"
      ],
      "searchLoginIds": [
        "gh:OctoAlice"
      ],
      "hasGitHubQueryMatch": {
        "atHandle": true,
        "profileName": true,
        "unknown": false
      },
      "fragmentRoundTrip": {
        "encoded": "contributor=gh%3AOctoAlice",
        "parsedEncoded": "gh:OctoAlice",
        "parsedPlain": "git:aaaaaaaaaaaa",
        "resolvedMergedFromGitId": "gh:OctoAlice"
      },
      "enrichmentTargets": {
        "sampleOids": [
          "5555555555555555555555555555555555555555"
        ],
        "logins": [
          "dependabot[bot]"
        ]
      },
      "identities": {
        "answered": {
          "rows": [
            "Alice Octocat: linked",
            "Bob Local: unlinked",
            "Dependabot: linked"
          ],
          "onTheirWay": false,
          "notice": null
        },
        "answeredWhileAsking": {
          "rows": [
            "Alice Octocat: linked",
            "Bob Local: unlinked",
            "Dependabot: linked"
          ],
          "onTheirWay": false,
          "notice": null
        },
        "notAsked": {
          "rows": [
            "Alice Work: unknown",
            "Bob Local: unknown",
            "dependabot[bot]: unknown",
            "Alice Personal: unknown"
          ],
          "onTheirWay": false,
          "notice": null
        },
        "beingAsked": {
          "rows": [
            "Alice Work: unknown",
            "Bob Local: unknown",
            "dependabot[bot]: unknown",
            "Alice Personal: unknown"
          ],
          "onTheirWay": true,
          "notice": null
        },
        "heldWithNoneShown": {
          "rows": [
            "Alice Work: unknown",
            "Bob Local: unknown",
            "dependabot[bot]: unknown",
            "Alice Personal: unknown"
          ],
          "onTheirWay": false,
          "notice": "Background GitHub updates are paused for this hour. [Retry]"
        },
        "heldWithSomeShown": {
          "rows": [
            "Alice Octocat: linked",
            "Bob Local: unlinked",
            "Dependabot: linked"
          ],
          "onTheirWay": false,
          "notice": null
        },
        "failedWithNoneShown": {
          "rows": [
            "Alice Work: unknown",
            "Bob Local: unknown",
            "dependabot[bot]: unknown",
            "Alice Personal: unknown"
          ],
          "onTheirWay": false,
          "notice": "GitHub is temporarily unavailable. [Retry]"
        },
        "notOnGitHub": [
          "Alice Work: unknown",
          "Bob Local: unknown",
          "dependabot[bot]: unknown",
          "Alice Personal: unknown"
        ],
        "profileLabel": {
          "unlinked": "1 unlinked Git author identity",
          "unknown": "1 Git author identity"
        }
      },
      "profile": {
        "id": "gh:OctoAlice",
        "avatarUrlLarge": "https://avatars.githubusercontent.com/u/583231?s=80",
        "githubProfileUrl": "https://github.com/OctoAlice",
        "bio": "Maintains octo/demo.",
        "facts": {
          "company": "@octo",
          "location": "San Francisco",
          "website": {
            "url": "https://example.com/alice",
            "label": "example.com/alice"
          },
          "memberSince": "Mar 2018",
          "publicRepos": 18,
          "followers": 42
        },
        "identitiesClosedLabel": "2 Git author identities merged via GitHub",
        "identitiesClosedCount": 0,
        "identitiesOpenEmails": [
          "alice@work.example",
          "alice@home.example"
        ],
        "identitiesStatus": {
          "listed": "ready",
          "detailInFlight": "loading",
          "detailIndexing": "loading",
          "detailFailed": "unavailable",
          "progressFailed": "unavailable",
          "answeredWithout": "unavailable"
        },
        "areas": [
          "src:5:71%",
          "docs:2:29%"
        ],
        "areasTruncated": true,
        "recentCommits": [
          "1111111:/commit/1111111111111111111111111111111111111111",
          "2222222:/commit/2222222222222222222222222222222222222222"
        ],
        "recentPulls": [
          "#42:open:Ready to merge",
          "#41:merged:none"
        ],
        "unsafeWebsiteRejected": true
      },
      "overviewTopMerged": {
        "mergedDuplicates": 1,
        "adjustedTotal": 3,
        "rows": [
          {
            "id": "gh:OctoAlice",
            "name": "Alice Octocat",
            "login": "OctoAlice",
            "commits": 7,
            "href": "/view/#contributor=gh%3AOctoAlice"
          },
          {
            "id": "git:bbbbbbbbbbbb",
            "name": "Bob Local",
            "login": null,
            "commits": 3,
            "href": "/view/#contributor=git%3Abbbbbbbbbbbb"
          },
          {
            "id": "gh:dependabot[bot]",
            "name": "Dependabot",
            "login": "dependabot[bot]",
            "commits": 2,
            "href": "/view/#contributor=gh%3Adependabot%5Bbot%5D"
          }
        ]
      }
    },
    {
      "step": "shared projections and mountCounterpart view routing",
      "preferredView": {
        "rootContributor": "contributors",
        "rootContributors": "contributors",
        "subfolderContributor": null,
        "subfolderContributors": null
      },
      "counterpart": {
        "fetches": [
          "/api/counterpart?page=%2Fview%2F",
          "/api/counterpart?page=%2Fview%2F&view=contributors",
          "/api/counterpart?page=%2Fview%2F"
        ],
        "defaultHref": "https://github.com/octo/demo",
        "contributorsHref": "https://github.com/octo/demo/graphs/contributors",
        "restoredHref": "https://github.com/octo/demo"
      },
      "gitContributors": {
        "polls": 2,
        "freshness": "current",
        "rowCount": 4,
        "seededGitContributorTitle": "Alice Work"
      },
      "gitContributor": {
        "okCommitsCount": 2,
        "missingErrorCode": "contributor_not_found"
      },
      "githubContributors": {
        "beforeRefresh": "absent",
        "afterRefresh": "current",
        "seededGhProfileTitle": "Alice Octocat",
        "pin409Code": "pin_changed",
        "postBodies": [
          {
            "sample_oids": [
              "1111111111111111111111111111111111111111",
              "2222222222222222222222222222222222222222"
            ],
            "logins": [
              "OctoAlice"
            ],
            "retry": true
          },
          {
            "sample_oids": [
              "ffffffffffffffffffffffffffffffffffffffff"
            ]
          }
        ]
      }
    },
    {
      "step": "mounted contributors view: fragment handoff, identities disclosure, pagination, avatar preservation, counterpart, local-only",
      "sheetInjected": true,
      "toolbarHasRefreshBtn": false,
      "initialSelected": "gh:OctoAlice",
      "disclosedEmails": [
        "Alice Work <alice@work.example>5 commits",
        "Alice Personal <alice@home.example>2 commits"
      ],
      "pagination": {
        "beforePageCount": 3,
        "afterPageCount": 4
      },
      "refresh": {
        "returnedTrue": true,
        "dirImgPreserved": true,
        "profileImgPreserved": true,
        "profileImgWidth": "48"
      },
      "afterLiveFragSelected": "git:bbbbbbbbbbbb",
      "counterpartCalls": [
        {
          "page": "/view/",
          "view": "contributors"
        },
        {
          "page": "/view/",
          "view": ""
        }
      ],
      "listenersAddedOnMount": 2,
      "listenersLeakedAfterDispose": 0,
      "includedIdentitiesRequested": true,
      "localOnly": {
        "githubCalls": 0,
        "noticeCount": 0,
        "rowCount": 4
      }
    },
    {
      "step": "regressions A1-A7: Layer 1 pagination, cold-cache race, deep link & identities reset, cold POST errors, client filter pagination, 16-ID detail cap",
      "layer1Pagination": {
        "nextAfter": "v1:gen-1:2",
        "hasMore": true
      },
      "coldCacheDirectMount": {
        "totalPosts": 1,
        "abortedPosts": 0,
        "postSpeculative": true,
        "postOidCount": 2,
        "ghState": "current",
        "ghFreshness": "current",
        "ghError": null,
        "mergedRowIds": [
          "gh:AliceGH",
          "gh:BobGH"
        ],
        "deepLinkSelected": "gh:BobGH"
      },
      "reentrantRunProjection": {
        "invokedBatches": [
          "b",
          "abort"
        ],
        "reentrantWinner": "b",
        "abortPoisonedError": null,
        "abortFreshness": "stale"
      },
      "fallbackIdentitiesReset": {
        "fallbackSelected": "gh:AliceGH",
        "fallbackIdentitiesExpanded": "false",
        "leakedAliceIdentities": false
      },
      "failedIdentities": {
        "loading": false,
        "note": "Git author identities are unavailable.",
        "items": 0
      },
      "coldPostErrors": {
        "http500": {
          "show": true,
          "severity": "error",
          "message": "Could not load GitHub contributor profiles; showing local Git data.",
          "actionLabel": "Retry",
          "actionKind": "retry"
        },
        "http429": {
          "show": true,
          "severity": "warning",
          "message": "GitHub rate limit reached.",
          "actionLabel": "Retry",
          "actionKind": "retry"
        },
        "newerCache": {
          "show": true,
          "severity": "error",
          "message": "Saved GitHub data was written by a newer version of Metabrowser.",
          "actionLabel": "Reset saved data",
          "actionKind": "reset_data"
        }
      },
      "clientFilterPagination": {
        "modelPagination": {
          "hasMore": true,
          "nextAfter": "v1:gen-1:2",
          "loadedCount": 0,
          "totalMatching": 60,
          "scannedCount": 2,
          "clientFiltered": true
        },
        "emptyText": "No matches for \"@zaradev\" in the first 2 loaded contributors.",
        "paginationText": "Showing 0 matches across first 2 of 60 contributors"
      },
      "detailIdCap": {
        "mergedGitIdsTotal": 20,
        "topGitId": "git:000000000020",
        "cappedLength": 16,
        "allRequestsWithinCap": true,
        "finalRequestedIdCount": 16,
        "requestedTopId": "git:000000000020"
      }
    },
    {
      "step": "timeline axes: 30d non-duplicate day ticks, multi-month bucket_step, and aligned per-row sparkline guides",
      "window30d": {
        "caption": "Commits per day · Last 30d",
        "startLabel": "Dec 1",
        "endLabel": "Dec 30",
        "startDiffersFromEnd": true,
        "tickCounts": {
          "narrow": 3,
          "medium": 5,
          "wide": 7
        },
        "mediumLabels": [
          "Dec 1",
          "Dec 9",
          "Dec 16",
          "Dec 24",
          "Dec 30"
        ],
        "allDensitiesUnique": true
      },
      "twoMonthAll": {
        "bucketStep": 2,
        "caption": "Commits per 2 months · All time",
        "firstTooltip": "Jan – Feb 2020 · 4 commits (2 authors)"
      },
      "domCheck": {
        "caption": "Commits per day · Last 30d",
        "tickLabels": [
          "Dec 1",
          "Dec 6",
          "Dec 9",
          "Dec 11",
          "Dec 16",
          "Dec 21",
          "Dec 24",
          "Dec 26",
          "Dec 30"
        ],
        "aggGuideCount": 9,
        "guidesMatchRowSparkline": true
      }
    },
    {
      "step": "contributor_aliases override precedence and deduplicated summary tallies",
      "mergedIds": [
        "gh:OctoAlice",
        "gh:dependabot[bot]"
      ],
      "aliceMergedCommits": 10,
      "aliceMergedGitIds": [
        "git:aaaaaaaaaaaa",
        "git:bbbbbbbbbbbb",
        "git:cccccccccccc"
      ],
      "dedupedSummary": {
        "contributorsTotal": 2,
        "contributorsActive30d": 2
      }
    },
    {
      "step": "mb-qdt9 Contributors flicker kill: loading node preserved across subscriber ticks",
      "recreatedLoading": 0,
      "stylesheetRetrySucceeded": true
    },
    {
      "step": "A held enrichment asks once its hold lifts, mounted or on the next mount",
      "unheld": {
        "postsWhileHeld": 0,
        "enrichment": [
          {
            "logins": [
              "dependabot[bot]"
            ],
            "speculative": true
          },
          {
            "logins": [
              "dependabot[bot]"
            ],
            "speculative": true
          }
        ]
      },
      "liftWhileMounted": {
        "postsWhileHeld": 0,
        "enrichment": [
          {
            "logins": [
              "dependabot[bot]"
            ],
            "speculative": true
          },
          {
            "logins": [
              "dependabot[bot]"
            ],
            "speculative": true
          }
        ]
      },
      "liftBetweenMounts": {
        "postsWhileHeld": 0,
        "enrichment": [
          {
            "logins": [
              "dependabot[bot]"
            ],
            "speculative": true
          },
          {
            "logins": [
              "dependabot[bot]"
            ],
            "speculative": true
          }
        ]
      }
    }
  ]
}
? 0
```
