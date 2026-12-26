---
cwd: ../..
sandbox: false
---
# Golden Test: Shared Object Store, Projection Handles, and SDK View-Header Frame

The browser object store (`mb.objects` in `static/plugin-sdk-views.js`) holds canonical
objects keyed by `(type, id)`, merges updates by `(feed, generation)` or `updated_at`,
keeps per-object facet lanes independent, coalesces concurrent `ensure()` reads with
independent per-caller cancellation, shares ref-counted collection and projection
handles across views, tells each caller of a handle’s `refreshRun` how its own run
ended, isolates revision-scoped entries across pin switches while retaining
repository-scoped entries, and bridges into `static/refresh-plan.js`. Beside it,
`static/view-header.js` exposes `mountFrame` (reached through `mb.mountViewHeaderFrame`)
for shell-independent view headers.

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
        },
        {
          "label": "javascript href",
          "error": "TypeError"
        },
        {
          "label": "data href",
          "error": "TypeError"
        },
        {
          "label": "protocol-relative href",
          "error": "TypeError"
        },
        {
          "label": "control-padded href",
          "error": "TypeError"
        },
        {
          "label": "vbscript href",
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
      "parentKeysDistinct": true,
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
      "initialHadRuled": true,
      "initialCounterpart": true,
      "endFollowsTitle": true,
      "slotsFrozenInitially": true,
      "sameElementAfterUpdate": true,
      "tabbedAfterUpdate": true,
      "pathAndClassUpdated": true,
      "slotsFrozenAfterTabs": true,
      "ruledAfterClearingTabs": true,
      "hostEmptyAfterDispose": true
    },
    {
      "step": "scope-guarded async ensure and projection prevent cross-scope poisoning",
      "firstEnsureSignalAborted": true,
      "ensureCalls": 2,
      "poisonedByOldEnsure": false,
      "freshCommitTitle": "Fresh rev-2 commit",
      "afterStaleRead": {
        "freshness": "absent",
        "value": null,
        "seededCount": 0,
        "poisonInStore": false
      },
      "afterStaleRejection": {
        "freshness": "absent",
        "error": null
      },
      "disposedOnInvalidatedRelease": 1
    },
    {
      "step": "aborted ensure relaunches cleanly, direct load caches facets, and cap stays O(1)",
      "p1Outcome": "AbortError",
      "loadsAfterSecondCaller": 2,
      "loadsAfterCacheCheck": 2,
      "directCompany": "Compiler Lab",
      "directCacheHit": true,
      "pinnedSubsIntact": true,
      "unsubsEvictedWhileOverCap": true
    },
    {
      "step": "projection mid-read refresh, bounded idle eviction, collection invalidation, and pin-changed wiring",
      "refreshInvocations": 1,
      "refreshedVersion": 2,
      "valueAfterSupersededRead": 2,
      "postReleaseRefreshSkipped": true,
      "postReleaseNotifications": 0,
      "disposedByIdleCap": [
        "race"
      ],
      "disposedAfterInvalidation": [
        "race",
        "a",
        "b"
      ],
      "invalidatedSawEmpty": true,
      "pinChangedResult": {
        "revision": "sha-next",
        "commitEvicted": true,
        "pullRetained": true
      }
    },
    {
      "step": "idempotent subscribe unsubscribe preserves later subscribers and pinning",
      "sub1Calls": 0,
      "sub2Calls": 1,
      "liveSubRetainedUnderCap": true,
      "evictedAfterLiveUnsub": true
    },
    {
      "step": "facet revision ordering enforces epoch:seq monotonicity and rejects non-finite numbers",
      "rejectedNotifications": 0,
      "verdictAfterRejected": "ready",
      "filesAfterRejected": 5,
      "verdictAfterSeqAdvance": "needs-review",
      "finalVerdict": "merged",
      "finalFiles": 7,
      "acceptedNotifications": 2
    },
    {
      "step": "projection source.dispose() runs at most once on synchronous release during invalidation",
      "zeroIdleDisposes": 1,
      "defaultIdleDisposes": 1
    },
    {
      "step": "restartProjections refreshes held projections past stale answers and drops idle ones",
      "log": [
        "held#1 read",
        "other#2 read",
        "idle#3 read",
        "held#1 refresh",
        "idle#3 dispose",
        "held#1 refresh",
        "idle#4 read"
      ],
      "during": {
        "value": {
          "answer": "before"
        },
        "freshness": "refreshing",
        "settled": false
      },
      "afterStalePoll": {
        "answer": "before"
      },
      "after": {
        "value": {
          "answer": "after"
        },
        "freshness": "current",
        "settled": true
      },
      "other": {
        "answer": "other"
      },
      "reacquiredFreshness": "pending"
    },
    {
      "step": "tracked work belongs to its epoch, so a restart drops what it counted",
      "stories": {
        "restart tracks nothing": {
          "afterRead": "refreshing",
          "duringRestart": "refreshing",
          "afterRestart": "current",
          "afterLateSettle": "current",
          "afterOwnSettle": "current",
          "value": {
            "answer": "restarted"
          },
          "notified": [
            "refreshing",
            "refreshing",
            "current"
          ]
        },
        "restart tracks its own": {
          "afterRead": "refreshing",
          "duringRestart": "refreshing",
          "afterRestart": "refreshing",
          "afterLateSettle": "refreshing",
          "afterOwnSettle": "current",
          "value": {
            "answer": "restarted"
          },
          "notified": [
            "refreshing",
            "refreshing",
            "refreshing",
            "current"
          ]
        }
      }
    },
    {
      "step": "refreshRun tells each caller how its own run ended",
      "stories": {
        "its answer is taken": {
          "ended": "applied",
          "snapshot": {
            "answer": "applied"
          },
          "whenTold": {
            "freshness": "current",
            "error": null,
            "value": {
              "answer": "applied"
            }
          }
        },
        "its request fails": {
          "ended": "failed",
          "error": "no answer",
          "whenTold": {
            "freshness": "stale",
            "error": "no answer",
            "value": {
              "answer": "applied"
            }
          }
        },
        "its request fails, and a subscriber asks next": {
          "ended": "failed",
          "error": "no answer",
          "whenTold": {
            "freshness": "refreshing",
            "error": null,
            "value": {
              "answer": "applied"
            }
          }
        },
        "the subscriber's ask fails after it": {
          "ended": "failed",
          "error": "no answer either",
          "whenTold": {
            "freshness": "stale",
            "error": "no answer either",
            "value": {
              "answer": "applied"
            }
          }
        },
        "another ask overtakes it, and its answer comes late": {
          "ended": "superseded",
          "whenTold": {
            "freshness": "refreshing",
            "error": null,
            "value": {
              "answer": "applied"
            }
          }
        },
        "the ask that overtook it": {
          "ended": "applied",
          "snapshot": {
            "answer": "overtaking"
          },
          "whenTold": {
            "freshness": "current",
            "error": null,
            "value": {
              "answer": "overtaking"
            }
          }
        },
        "another ask overtakes it, and its request fails late": {
          "ended": "superseded",
          "whenTold": {
            "freshness": "refreshing",
            "error": null,
            "value": {
              "answer": "overtaking"
            }
          }
        },
        "two callers share one run": {
          "requests": 1,
          "first": {
            "ended": "failed",
            "error": "no answer",
            "whenTold": {
              "freshness": "stale",
              "error": "no answer",
              "value": {
                "answer": "overtaking again"
              }
            }
          },
          "joined": {
            "ended": "failed",
            "error": "no answer",
            "whenTold": {
              "freshness": "stale",
              "error": "no answer",
              "value": {
                "answer": "overtaking again"
              }
            }
          },
          "refresh": "rejected: no answer"
        },
        "its request is aborted": {
          "ended": "aborted",
          "whenTold": {
            "freshness": "stale",
            "error": null,
            "value": {
              "answer": "overtaking again"
            }
          }
        },
        "a restart overtakes it": {
          "ended": "superseded",
          "whenTold": {
            "freshness": "refreshing",
            "error": null,
            "value": {
              "answer": "overtaking again"
            }
          }
        },
        "an invalidation overtakes it": {
          "ended": "superseded",
          "whenTold": {
            "freshness": "absent",
            "error": null
          }
        },
        "its handle was released": {
          "ended": "aborted",
          "requests": 0
        },
        "its answer arrives, and the source cannot seed from it": {
          "ended": "failed",
          "error": "nothing to seed from",
          "refresh": "rejected: nothing to seed from"
        },
        "its request fails, and the source cannot say when to read again": {
          "ended": "failed",
          "error": "no time to give",
          "refresh": "rejected: no time to give"
        }
      }
    }
  ]
}
? 0
```
