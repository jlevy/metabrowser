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
        },
        "cappedBatch": [
          "1111111111111111111111111111111111111111",
          "3333333333333333333333333333333333333333"
        ],
        "cappedBatchWithSelection": [
          "4444444444444444444444444444444444444444",
          "1111111111111111111111111111111111111111"
        ]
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
        "postSpeculative": false,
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

## GitHub Identities

What the tab asks GitHub about its rows’ accounts, and what it says of each row
meanwhile. The production view, store, and `"github-contributors"` source run against
`tests/dom/contributors-recorded-server.js`, which answers the two contributors routes
as the server does, on a clock the session moves.
Each scene prints the requests since the scene before, with the time since the tab
opened, and then the rows: a row carries `@login` once GitHub has named its account,
`[Unlinked]` once GitHub has answered that its commit has none, and nothing while that
is not known. `identitiesOnTheirWay` is the tab’s one mark for an answer in flight, and
`notice` is what the tab says when it waits with no account on screen.
A tab `inView` asks as the reader’s page, and a tab kept behind another asks
speculatively.

```console
$ node tests/dom/contributors-session.js identities
{
  "freshnessWindowSeconds": 60,
  "stories": [
    {
      "story": "GitHub is slow: no row is called unlinked before GitHub says so",
      "scenes": [
        {
          "when": "the tab opens",
          "inView": true,
          "asked": [
            "+0.00s GET contributors -> stale",
            "+0.00s POST {\"sample_oids\":[\"a11ce00\",\"b0b0000\",\"fae0000\"]} -> started"
          ],
          "rows": [
            "Alice",
            "Bob",
            "Fae"
          ],
          "identitiesOnTheirWay": true,
          "notice": null
        },
        {
          "when": "a second later",
          "inView": true,
          "asked": [
            "+0.25s GET contributors -> stale, a job is running (4 times, the last at +1.00s)"
          ],
          "rows": [
            "Alice",
            "Bob",
            "Fae"
          ],
          "identitiesOnTheirWay": true,
          "notice": null
        },
        {
          "when": "GitHub has answered",
          "inView": true,
          "asked": [
            "+1.25s GET contributors -> stale, a job is running (3 times, the last at +1.75s)",
            "+2.00s GitHub is asked about [\"a11ce00\",\"b0b0000\",\"fae0000\"] and answers",
            "+2.00s GET contributors -> current",
            "+2.00s POST {\"sample_oids\":[\"fae0000\"]} -> not_due",
            "+2.00s GET contributors?login=octo-alice&recent_limit=10 -> current"
          ],
          "rows": [
            "Alice @octo-alice",
            "Bob [Unlinked]",
            "Fae"
          ],
          "identitiesOnTheirWay": false,
          "notice": null
        },
        {
          "when": "ten minutes later",
          "inView": true,
          "asked": [],
          "rows": [
            "Alice @octo-alice",
            "Bob [Unlinked]",
            "Fae"
          ],
          "identitiesOnTheirWay": false,
          "notice": null
        }
      ]
    },
    {
      "story": "a commit not pushed yet is asked about once, and again when the reader comes back",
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
            "+2.00s POST {\"sample_oids\":[\"fae0000\"]} -> not_due",
            "+2.00s GET contributors?login=octo-alice&recent_limit=10 -> current"
          ],
          "rows": [
            "Alice @octo-alice",
            "Bob [Unlinked]",
            "Fae"
          ],
          "identitiesOnTheirWay": false,
          "notice": null
        },
        {
          "when": "Fae pushes, and the reader comes back to the tab at once",
          "inView": true,
          "asked": [
            "+2.50s POST {\"sample_oids\":[\"fae0000\"]} -> not_due"
          ],
          "rows": [
            "Alice @octo-alice",
            "Bob [Unlinked]",
            "Fae"
          ],
          "identitiesOnTheirWay": false,
          "notice": null
        },
        {
          "when": "the server's freshness window passes",
          "inView": true,
          "asked": [],
          "rows": [
            "Alice @octo-alice",
            "Bob [Unlinked]",
            "Fae"
          ],
          "identitiesOnTheirWay": false,
          "notice": null
        },
        {
          "when": "the reader comes back to the tab again",
          "inView": true,
          "asked": [
            "+62.50s POST {\"sample_oids\":[\"fae0000\"]} -> started",
            "+62.75s GET contributors -> current, a job is running (7 times, the last at +64.25s)",
            "+64.50s GitHub is asked about [\"fae0000\"] and answers",
            "+64.50s GET contributors -> current"
          ],
          "rows": [
            "Alice @octo-alice",
            "Bob [Unlinked]",
            "Fae @octo-fae"
          ],
          "identitiesOnTheirWay": false,
          "notice": null
        }
      ]
    },
    {
      "story": "a reader's Refresh asks about a commit pushed since at once",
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
            "+2.00s POST {\"sample_oids\":[\"fae0000\"]} -> not_due",
            "+2.00s GET contributors?login=octo-alice&recent_limit=10 -> current"
          ],
          "rows": [
            "Alice @octo-alice",
            "Bob [Unlinked]",
            "Fae"
          ],
          "identitiesOnTheirWay": false,
          "notice": null
        },
        {
          "when": "Fae pushes, and the reader refreshes the page",
          "inView": true,
          "asked": [
            "+2.50s POST {\"sample_oids\":[\"a11ce00\",\"b0b0000\",\"fae0000\"],\"retry\":true} -> started",
            "+2.50s POST {\"logins\":[\"octo-alice\"],\"retry\":true,\"selected\":true} -> started",
            "+2.75s GET contributors -> current, a job is running (7 times, the last at +4.25s)",
            "+2.75s GET contributors?login=octo-alice&recent_limit=10 -> current, a job is running (7 times, the last at +4.25s)",
            "+4.50s GitHub is asked about [\"b0b0000\",\"fae0000\"] and answers",
            "+4.50s GitHub is asked about [\"octo-alice\"] and answers",
            "+4.50s GET contributors -> current",
            "+4.50s GET contributors?login=octo-alice&recent_limit=10 -> current"
          ],
          "rows": [
            "Alice @octo-alice",
            "Bob [Unlinked]",
            "Fae @octo-fae"
          ],
          "identitiesOnTheirWay": false,
          "notice": null
        }
      ]
    },
    {
      "story": "a job fails: the tab says so, and asks again when the backoff lifts",
      "scenes": [
        {
          "when": "the tab opens and its job fails",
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
          ],
          "identitiesOnTheirWay": false,
          "notice": "GitHub is temporarily unavailable. [Retry]"
        },
        {
          "when": "a second before the backoff lifts",
          "inView": true,
          "asked": [],
          "rows": [
            "Alice",
            "Bob",
            "Fae"
          ],
          "identitiesOnTheirWay": false,
          "notice": "GitHub is temporarily unavailable. [Retry]"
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
            "+64.00s POST {\"sample_oids\":[\"fae0000\"]} -> not_due",
            "+64.00s GET contributors?login=octo-alice&recent_limit=10 -> current"
          ],
          "rows": [
            "Alice @octo-alice",
            "Bob [Unlinked]",
            "Fae"
          ],
          "identitiesOnTheirWay": false,
          "notice": null
        }
      ]
    },
    {
      "story": "over the hourly ceiling: the tab says why it waits, and Retry asks",
      "scenes": [
        {
          "when": "the tab opens",
          "inView": true,
          "asked": [
            "+0.00s GET contributors -> stale, held (self_ceiling)"
          ],
          "rows": [
            "Alice",
            "Bob",
            "Fae"
          ],
          "identitiesOnTheirWay": false,
          "notice": "Background GitHub updates are paused for this hour. [Retry]"
        },
        {
          "when": "the reader presses Retry",
          "inView": true,
          "asked": [
            "+0.00s POST {\"sample_oids\":[\"a11ce00\",\"b0b0000\",\"fae0000\"],\"retry\":true} -> started",
            "+0.25s GET contributors -> stale, a job is running (7 times, the last at +1.75s)",
            "+2.00s GitHub is asked about [\"a11ce00\",\"b0b0000\",\"fae0000\"] and answers",
            "+2.00s GET contributors -> current, held (self_ceiling)",
            "+2.00s GET contributors?login=octo-alice&recent_limit=10 -> current, held (self_ceiling)"
          ],
          "rows": [
            "Alice @octo-alice",
            "Bob [Unlinked]",
            "Fae"
          ],
          "identitiesOnTheirWay": false,
          "notice": null
        },
        {
          "when": "ten minutes later",
          "inView": true,
          "asked": [],
          "rows": [
            "Alice @octo-alice",
            "Bob [Unlinked]",
            "Fae"
          ],
          "identitiesOnTheirWay": false,
          "notice": null
        }
      ]
    },
    {
      "story": "behind another tab the ask is speculative, and in view it is the reader's page asking",
      "scenes": [
        {
          "when": "the tab is mounted behind another, the speculative share spent",
          "inView": false,
          "asked": [
            "+0.00s GET contributors -> stale",
            "+0.00s POST {\"sample_oids\":[\"a11ce00\",\"b0b0000\",\"fae0000\"],\"speculative\":true} -> not_due"
          ],
          "rows": [
            "Alice",
            "Bob",
            "Fae"
          ],
          "identitiesOnTheirWay": false,
          "notice": null
        },
        {
          "when": "the reader opens the tab",
          "inView": true,
          "asked": [
            "+0.00s POST {\"sample_oids\":[\"a11ce00\",\"b0b0000\",\"fae0000\"]} -> started",
            "+0.25s GET contributors -> stale, a job is running (7 times, the last at +1.75s)",
            "+2.00s GitHub is asked about [\"a11ce00\",\"b0b0000\",\"fae0000\"] and answers",
            "+2.00s GET contributors -> current",
            "+2.00s POST {\"sample_oids\":[\"fae0000\"]} -> not_due",
            "+2.00s GET contributors?login=octo-alice&recent_limit=10 -> current"
          ],
          "rows": [
            "Alice @octo-alice",
            "Bob [Unlinked]",
            "Fae"
          ],
          "identitiesOnTheirWay": false,
          "notice": null
        }
      ]
    },
    {
      "story": "an ask that joins another page's job is sent again when that job ends",
      "scenes": [
        {
          "when": "the tab's ask arrives just after another page's",
          "inView": true,
          "asked": [
            "+0.00s GET contributors -> stale",
            "+0.00s POST {\"sample_oids\":[\"a11ce00\",\"b0b0000\",\"fae0000\"]} is on its way",
            "+0.00s (another page) POST {\"logins\":[\"octo-zed\"],\"speculative\":true} -> started",
            "+0.00s POST {\"sample_oids\":[\"a11ce00\",\"b0b0000\",\"fae0000\"]} -> joined"
          ],
          "rows": [
            "Alice",
            "Bob",
            "Fae"
          ],
          "identitiesOnTheirWay": true,
          "notice": null
        },
        {
          "when": "the other page's job ends",
          "inView": true,
          "asked": [
            "+0.25s GET contributors -> stale, a job is running (7 times, the last at +1.75s)",
            "+2.00s GitHub is asked about [\"octo-zed\"] and answers",
            "+2.00s GET contributors -> current",
            "+2.00s POST {\"sample_oids\":[\"a11ce00\",\"b0b0000\",\"fae0000\"]} -> started",
            "+2.25s GET contributors -> current, a job is running"
          ],
          "rows": [
            "Alice",
            "Bob",
            "Fae"
          ],
          "identitiesOnTheirWay": true,
          "notice": null
        },
        {
          "when": "the tab's own job ends",
          "inView": true,
          "asked": [
            "+2.50s GET contributors -> current, a job is running (6 times, the last at +3.75s)",
            "+4.00s GitHub is asked about [\"a11ce00\",\"b0b0000\",\"fae0000\"] and answers",
            "+4.00s GET contributors -> current",
            "+4.00s POST {\"sample_oids\":[\"fae0000\"]} -> not_due",
            "+4.00s GET contributors?login=octo-alice&recent_limit=10 -> current"
          ],
          "rows": [
            "Alice @octo-alice",
            "Bob [Unlinked]",
            "Fae"
          ],
          "identitiesOnTheirWay": false,
          "notice": null
        }
      ]
    },
    {
      "story": "an ask abandoned on its way is asked again",
      "scenes": [
        {
          "when": "the tab's ask is on its way",
          "inView": true,
          "asked": [
            "+0.00s GET contributors -> stale",
            "+0.00s POST {\"sample_oids\":[\"a11ce00\",\"b0b0000\",\"fae0000\"]} is on its way"
          ],
          "rows": [
            "Alice",
            "Bob",
            "Fae"
          ],
          "identitiesOnTheirWay": true,
          "notice": null
        },
        {
          "when": "another surface refreshes the same data, which abandons it",
          "inView": true,
          "asked": [
            "+0.00s GET contributors -> stale",
            "+0.00s POST {\"sample_oids\":[\"a11ce00\",\"b0b0000\",\"fae0000\"]} is abandoned before it arrives",
            "+0.00s POST {\"sample_oids\":[\"a11ce00\",\"b0b0000\",\"fae0000\"]} -> started",
            "+0.25s GET contributors -> stale, a job is running (7 times, the last at +1.75s)",
            "+2.00s GitHub is asked about [\"a11ce00\",\"b0b0000\",\"fae0000\"] and answers",
            "+2.00s GET contributors -> current",
            "+2.00s POST {\"sample_oids\":[\"fae0000\"]} -> not_due",
            "+2.00s GET contributors?login=octo-alice&recent_limit=10 -> current"
          ],
          "rows": [
            "Alice @octo-alice",
            "Bob [Unlinked]",
            "Fae"
          ],
          "identitiesOnTheirWay": false,
          "notice": null
        }
      ]
    },
    {
      "story": "a server whose clock is behind: nothing is asked until its own hold lifts",
      "scenes": [
        {
          "when": "the tab opens and its job fails",
          "inView": true,
          "asked": [
            "+0.00s GET contributors -> stale",
            "+0.00s POST {\"sample_oids\":[\"a11ce00\",\"b0b0000\",\"fae0000\"]} -> started",
            "+0.25s GET contributors -> stale, a job is running (7 times, the last at +1.75s)",
            "+2.00s GitHub is asked about [\"a11ce00\",\"b0b0000\",\"fae0000\"] and answers HTTP 500",
            "+2.00s GET contributors -> stale, held (backoff) until +32.00s"
          ],
          "rows": [
            "Alice",
            "Bob",
            "Fae"
          ],
          "identitiesOnTheirWay": false,
          "notice": "GitHub is temporarily unavailable. [Retry]"
        },
        {
          "when": "the page's clock passes the hold's time, the server's has not",
          "inView": true,
          "asked": [
            "+32.00s GET contributors -> stale, held (backoff) until +32.00s (4 times, the last at +46.00s)"
          ],
          "rows": [
            "Alice",
            "Bob",
            "Fae"
          ],
          "identitiesOnTheirWay": false,
          "notice": "GitHub is temporarily unavailable. [Retry]"
        },
        {
          "when": "the server's clock passes it",
          "inView": true,
          "asked": [
            "+62.00s GET contributors -> stale",
            "+62.00s POST {\"sample_oids\":[\"a11ce00\",\"b0b0000\",\"fae0000\"]} -> started",
            "+62.25s GET contributors -> stale, a job is running (7 times, the last at +63.75s)",
            "+64.00s GitHub is asked about [\"a11ce00\",\"b0b0000\",\"fae0000\"] and answers",
            "+64.00s GET contributors -> current",
            "+64.00s POST {\"sample_oids\":[\"fae0000\"]} -> not_due",
            "+64.00s GET contributors?login=octo-alice&recent_limit=10 -> current"
          ],
          "rows": [
            "Alice @octo-alice",
            "Bob [Unlinked]",
            "Fae"
          ],
          "identitiesOnTheirWay": false,
          "notice": null
        }
      ]
    }
  ]
}
? 0
```
