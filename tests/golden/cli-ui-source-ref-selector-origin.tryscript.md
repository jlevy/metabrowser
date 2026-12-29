---
cwd: ../..
sandbox: false
env:
  TZ: "UTC"
---
# Golden Test: Source Ref Selector, a Checkout’s Origin

A folder that is a repository’s root lists its origin’s branches and tags from a store
Metabrowser keeps beside the checkout, as it last fetched them.
The checkout itself is never fetched into.

This browserless session loads the production `static/source-ref-selector.js` and
replays the answers a real checkout gave, recorded in
`tests/fixtures/source-ref-selector-origin-responses.json` by
`tests/test_source_ref_selector_origin_session.py`. The checkout’s own `origin/trunk` is
where its last fetch left it, and the origin has moved on.

- Entering Remotes or Tags requests a real background fetch even inside the page’s
  freshness window. Both lists share a request or fetch already running; filters and
  polls only read the list.
  The checkout’s own branches read no store.
- Cached rows remain usable while the shared operation shows progress or failure.
  Ordinary success leaves only the last successful fetch timestamp.
- The navigation’s Refresh reads an open list again in place (`reread`), and one that
  says the same is not drawn again (`drawnAgain`). On the working tree’s page it also
  asks for the origin’s fetch as the reader’s own (`fetchOrigin`), whatever the store’s
  age, and the open list follows that fetch to its end; a closed list is fetched for and
  reads nothing until it opens.
- An origin branch is chosen by its ref and is named as the checkout names it.
- A row of the origin’s branches says where the reader’s own `origin/<branch>` is not
  where the origin’s is: “yours differs”, with the checkout’s commit in the row’s
  tooltip (`own`), and “not in checkout” for a branch the reader never fetched.
  The server says only that the two differ.
  `ownDifference` is what the tooltip says when the checkout’s commit is dated earlier
  or later than the origin’s, which the recording’s commits, all of one pinned date, are
  not.
- With no store, while it is first fetched, or when the origin needs credentials
  Metabrowser lacks, the list is the checkout’s own and says why.
- A checkout that keeps no origin store asks for no fetch and shows no origin state.

```console
$ node tests/dom/source-ref-selector-origin-session.js
{
  "steps": [
    {
      "step": "the working tree's tab reads no store, so it asks nothing",
      "requests": [
        "GET /api/source/refs?kind=working_tree"
      ],
      "filterPending": false,
      "paint": {
        "button": "Working tree · Branch: trunk",
        "open": true,
        "workingTree": "Working tree on trunk: /sandbox/checkout (kept whole: checkout) [current]",
        "lists": [
          "working_tree",
          "branch",
          "remote",
          "tag"
        ],
        "kind": "working_tree",
        "query": "",
        "progress": null,
        "loading": false,
        "switching": false,
        "rows": [],
        "note": "",
        "error": null
      }
    },
    {
      "step": "the checkout's own branches read no store, so their list asks nothing",
      "requests": [
        "GET /api/source/refs?kind=branch"
      ],
      "filterPending": false,
      "paint": {
        "button": "Working tree · Branch: trunk",
        "open": true,
        "pullRequests": "none cached",
        "workingTree": "Working tree on trunk: /sandbox/checkout (kept whole: checkout) [current]",
        "lists": [
          "working_tree",
          "branch",
          "remote",
          "tag"
        ],
        "kind": "branch",
        "query": "",
        "progress": null,
        "loading": false,
        "switching": false,
        "rows": [
          "trunk 0b51e01 2020-01-01T00:00:00Z [checked out] (local chip)"
        ],
        "note": "",
        "error": null
      }
    },
    {
      "step": "entering Remotes fetches even when the store is recently fetched",
      "requests": [
        "GET /api/source/refs?kind=remote",
        "POST /api/source/refresh {\"for\":\"refs\"}"
      ],
      "filterPending": false,
      "paint": {
        "button": "Working tree · Branch: trunk",
        "open": true,
        "pullRequests": "none cached",
        "workingTree": "Working tree on trunk: /sandbox/checkout (kept whole: checkout) [current]",
        "lists": [
          "working_tree",
          "branch",
          "remote",
          "tag"
        ],
        "kind": "remote",
        "query": "",
        "progress": null,
        "loading": false,
        "switching": false,
        "rows": [
          "origin/trunk 38a3045 2020-01-01T00:00:00Z [default] [yours differs] (remote chip)",
          "origin/feature f747860 2020-01-01T00:00:00Z [not in checkout] (remote chip)"
        ],
        "own": [
          "origin/trunk: Your checkout's origin/trunk is at another commit. This row is the origin's, as last fetched.",
          "origin/feature: Your checkout has no origin/feature of its own. This row is the origin's, as last fetched."
        ],
        "note": "",
        "origin": {
          "fetchedAt": "2026-09-17T12:00:00Z",
          "operation": {
            "state": "working",
            "text": "Fetching origin refs…",
            "busy": true,
            "retrying": false,
            "action": null,
            "details": null
          }
        },
        "error": null
      }
    },
    {
      "step": "the accepted fetch rereads the cached list",
      "requests": [
        "GET /api/source/refs?kind=remote"
      ],
      "filterPending": false,
      "paint": {
        "button": "Working tree · Branch: trunk",
        "open": true,
        "pullRequests": "none cached",
        "workingTree": "Working tree on trunk: /sandbox/checkout (kept whole: checkout) [current]",
        "lists": [
          "working_tree",
          "branch",
          "remote",
          "tag"
        ],
        "kind": "remote",
        "query": "",
        "progress": null,
        "loading": false,
        "switching": false,
        "rows": [
          "origin/trunk 38a3045 2020-01-01T00:00:00Z [default] [yours differs] (remote chip)",
          "origin/feature f747860 2020-01-01T00:00:00Z [not in checkout] (remote chip)"
        ],
        "own": [
          "origin/trunk: Your checkout's origin/trunk is at another commit. This row is the origin's, as last fetched.",
          "origin/feature: Your checkout has no origin/feature of its own. This row is the origin's, as last fetched."
        ],
        "note": "",
        "origin": {
          "fetchedAt": "2026-09-17T12:00:00Z",
          "operation": {
            "state": "working",
            "text": "Fetching origin refs…",
            "busy": true,
            "retrying": false,
            "action": null,
            "details": null
          }
        },
        "error": null
      }
    },
    {
      "step": "cached rows and the last successful age stay while the origin is fetched",
      "requests": [],
      "filterPending": false,
      "paint": {
        "button": "Working tree · Branch: trunk",
        "open": true,
        "pullRequests": "none cached",
        "workingTree": "Working tree on trunk: /sandbox/checkout (kept whole: checkout) [current]",
        "lists": [
          "working_tree",
          "branch",
          "remote",
          "tag"
        ],
        "kind": "remote",
        "query": "",
        "progress": null,
        "loading": false,
        "switching": false,
        "rows": [
          "origin/trunk 38a3045 2020-01-01T00:00:00Z [default] [yours differs] (remote chip)",
          "origin/feature f747860 2020-01-01T00:00:00Z [not in checkout] (remote chip)"
        ],
        "own": [
          "origin/trunk: Your checkout's origin/trunk is at another commit. This row is the origin's, as last fetched.",
          "origin/feature: Your checkout has no origin/feature of its own. This row is the origin's, as last fetched."
        ],
        "note": "",
        "origin": {
          "fetchedAt": "2026-09-17T12:00:00Z",
          "operation": {
            "state": "working",
            "text": "Fetching origin refs…",
            "busy": true,
            "retrying": false,
            "action": null,
            "details": null
          }
        },
        "error": null
      },
      "pullsPending": true
    },
    {
      "step": "Tags explicitly joins the running origin operation",
      "requests": [
        "GET /api/source/refs?kind=tag",
        "POST /api/source/refresh {\"for\":\"refs\"}"
      ],
      "filterPending": false,
      "paint": {
        "button": "Working tree · Branch: trunk",
        "open": true,
        "workingTree": "Working tree on trunk: /sandbox/checkout (kept whole: checkout) [current]",
        "lists": [
          "working_tree",
          "branch",
          "remote",
          "tag"
        ],
        "kind": "tag",
        "query": "",
        "progress": null,
        "loading": false,
        "switching": false,
        "rows": [
          "local-only 0b51e01 2020-01-01T00:00:00Z (tag chip)",
          "v2 fbc8399 2020-01-01T00:00:00Z (tag chip)"
        ],
        "note": "",
        "origin": {
          "fetchedAt": "2026-09-17T12:00:00Z",
          "operation": {
            "state": "working",
            "text": "Fetching origin refs…",
            "busy": true,
            "retrying": false,
            "action": null,
            "details": null
          }
        },
        "error": null
      },
      "pullsPending": true
    },
    {
      "step": "returning to Remotes shares the pending join request",
      "requests": [
        "GET /api/source/refs?kind=remote"
      ],
      "filterPending": false,
      "paint": {
        "button": "Working tree · Branch: trunk",
        "open": true,
        "pullRequests": "none cached",
        "workingTree": "Working tree on trunk: /sandbox/checkout (kept whole: checkout) [current]",
        "lists": [
          "working_tree",
          "branch",
          "remote",
          "tag"
        ],
        "kind": "remote",
        "query": "",
        "progress": null,
        "loading": false,
        "switching": false,
        "rows": [
          "origin/trunk 38a3045 2020-01-01T00:00:00Z [default] [yours differs] (remote chip)",
          "origin/feature f747860 2020-01-01T00:00:00Z [not in checkout] (remote chip)"
        ],
        "own": [
          "origin/trunk: Your checkout's origin/trunk is at another commit. This row is the origin's, as last fetched.",
          "origin/feature: Your checkout has no origin/feature of its own. This row is the origin's, as last fetched."
        ],
        "note": "",
        "origin": {
          "fetchedAt": "2026-09-17T12:00:00Z",
          "operation": {
            "state": "working",
            "text": "Fetching origin refs…",
            "busy": true,
            "retrying": false,
            "action": null,
            "details": null
          }
        },
        "error": null
      },
      "pullsPending": true
    },
    {
      "step": "a completed fetch leaves only its successful timestamp",
      "requests": [
        "GET /api/source/refs?kind=remote",
        "GET /api/source/refs?kind=remote"
      ],
      "filterPending": false,
      "paint": {
        "button": "Working tree · Branch: trunk",
        "open": true,
        "pullRequests": "none cached",
        "workingTree": "Working tree on trunk: /sandbox/checkout (kept whole: checkout) [current]",
        "lists": [
          "working_tree",
          "branch",
          "remote",
          "tag"
        ],
        "kind": "remote",
        "query": "",
        "progress": null,
        "loading": false,
        "switching": false,
        "rows": [
          "origin/trunk 38a3045 2020-01-01T00:00:00Z [default] [yours differs] (remote chip)",
          "origin/feature f747860 2020-01-01T00:00:00Z [not in checkout] (remote chip)"
        ],
        "own": [
          "origin/trunk: Your checkout's origin/trunk is at another commit. This row is the origin's, as last fetched.",
          "origin/feature: Your checkout has no origin/feature of its own. This row is the origin's, as last fetched."
        ],
        "note": "",
        "origin": {
          "fetchedAt": "2026-09-17T12:00:00Z",
          "operation": null
        },
        "error": null
      }
    },
    {
      "step": "an unchanged list keeps its rows and focus",
      "requests": [
        "GET /api/source/refs?kind=remote"
      ],
      "filterPending": false,
      "paint": {
        "button": "Working tree · Branch: trunk",
        "open": true,
        "pullRequests": "none cached",
        "workingTree": "Working tree on trunk: /sandbox/checkout (kept whole: checkout) [current]",
        "lists": [
          "working_tree",
          "branch",
          "remote",
          "tag"
        ],
        "kind": "remote",
        "query": "",
        "progress": null,
        "loading": false,
        "switching": false,
        "rows": [
          "origin/trunk 38a3045 2020-01-01T00:00:00Z [default] [yours differs] (remote chip)",
          "origin/feature f747860 2020-01-01T00:00:00Z [not in checkout] (remote chip)"
        ],
        "own": [
          "origin/trunk: Your checkout's origin/trunk is at another commit. This row is the origin's, as last fetched.",
          "origin/feature: Your checkout has no origin/feature of its own. This row is the origin's, as last fetched."
        ],
        "note": "",
        "origin": {
          "fetchedAt": "2026-09-17T12:00:00Z",
          "operation": null
        },
        "error": null
      },
      "drawnAgain": 0
    },
    {
      "step": "Refresh shares one in-flight origin request",
      "requests": [
        "POST /api/source/refresh {\"for\":\"refs\"}"
      ],
      "filterPending": false,
      "paint": {
        "button": "Working tree · Branch: trunk",
        "open": true,
        "pullRequests": "none cached",
        "workingTree": "Working tree on trunk: /sandbox/checkout (kept whole: checkout) [current]",
        "lists": [
          "working_tree",
          "branch",
          "remote",
          "tag"
        ],
        "kind": "remote",
        "query": "",
        "progress": null,
        "loading": false,
        "switching": false,
        "rows": [
          "origin/trunk 38a3045 2020-01-01T00:00:00Z [default] [yours differs] (remote chip)",
          "origin/feature f747860 2020-01-01T00:00:00Z [not in checkout] (remote chip)"
        ],
        "own": [
          "origin/trunk: Your checkout's origin/trunk is at another commit. This row is the origin's, as last fetched.",
          "origin/feature: Your checkout has no origin/feature of its own. This row is the origin's, as last fetched."
        ],
        "note": "",
        "origin": {
          "fetchedAt": "2026-09-17T12:00:00Z",
          "operation": {
            "state": "working",
            "text": "Fetching origin refs…",
            "busy": true,
            "retrying": false,
            "action": null,
            "details": null
          }
        },
        "error": null
      }
    },
    {
      "step": "the refresh observes its latest cached refs",
      "requests": [
        "GET /api/source/refs?kind=remote"
      ],
      "filterPending": false,
      "paint": {
        "button": "Working tree · Branch: trunk",
        "open": true,
        "pullRequests": "none cached",
        "workingTree": "Working tree on trunk: /sandbox/checkout (kept whole: checkout) [current]",
        "lists": [
          "working_tree",
          "branch",
          "remote",
          "tag"
        ],
        "kind": "remote",
        "query": "",
        "progress": null,
        "loading": false,
        "switching": false,
        "rows": [
          "origin/trunk 9ba2923 2020-01-01T00:00:00Z [default] [yours differs] (remote chip)",
          "origin/feature f747860 2020-01-01T00:00:00Z [not in checkout] (remote chip)"
        ],
        "own": [
          "origin/trunk: Your checkout's origin/trunk is at another commit. This row is the origin's, as last fetched.",
          "origin/feature: Your checkout has no origin/feature of its own. This row is the origin's, as last fetched."
        ],
        "note": "",
        "origin": {
          "fetchedAt": "2026-09-17T13:00:00Z",
          "operation": {
            "state": "working",
            "text": "Fetching origin refs…",
            "busy": true,
            "retrying": false,
            "action": null,
            "details": null
          }
        },
        "error": null
      },
      "pullsPending": true
    },
    {
      "step": "after an unshown successful fetch, failure keeps cached rows and that last-success time with Retry",
      "requests": [
        "GET /api/source/refs?kind=remote"
      ],
      "filterPending": false,
      "paint": {
        "button": "Working tree · Branch: trunk",
        "open": true,
        "pullRequests": "none cached",
        "workingTree": "Working tree on trunk: /sandbox/checkout (kept whole: checkout) [current]",
        "lists": [
          "working_tree",
          "branch",
          "remote",
          "tag"
        ],
        "kind": "remote",
        "query": "",
        "progress": null,
        "loading": false,
        "switching": false,
        "rows": [
          "origin/trunk 9ba2923 2020-01-01T00:00:00Z [default] [yours differs] (remote chip)",
          "origin/feature f747860 2020-01-01T00:00:00Z [not in checkout] (remote chip)"
        ],
        "own": [
          "origin/trunk: Your checkout's origin/trunk is at another commit. This row is the origin's, as last fetched.",
          "origin/feature: Your checkout has no origin/feature of its own. This row is the origin's, as last fetched."
        ],
        "note": "",
        "origin": {
          "fetchedAt": "2026-09-17T14:00:00Z",
          "operation": {
            "state": "failed",
            "text": "Could not refresh origin refs.",
            "busy": false,
            "retrying": false,
            "action": {
              "kind": "activate",
              "label": "Retry",
              "disabled": false
            },
            "details": {
              "at": "2026-09-17T14:00:00Z"
            }
          }
        },
        "error": null
      }
    },
    {
      "step": "with the chooser closed Refresh fetches and lists nothing",
      "requests": [
        "POST /api/source/refresh {}"
      ],
      "filterPending": false,
      "paint": {
        "button": "Working tree · Branch: trunk",
        "open": false
      }
    },
    {
      "step": "an origin branch is asked for by its ref",
      "requests": [
        "POST /api/source/pin {\"ref\":\"refs/remotes/origin/trunk\",\"view\":\"/view/m\"}"
      ],
      "filterPending": false,
      "paint": {
        "button": "Working tree · Branch: trunk",
        "open": true,
        "pullRequests": "none cached",
        "workingTree": "Working tree on trunk: /sandbox/checkout (kept whole: checkout) [current]",
        "lists": [
          "working_tree",
          "branch",
          "remote",
          "tag"
        ],
        "kind": "remote",
        "query": "",
        "progress": null,
        "loading": false,
        "switching": true,
        "rows": [
          "origin/trunk 9ba2923 2020-01-01T00:00:00Z [default] [yours differs] (remote chip)",
          "origin/feature f747860 2020-01-01T00:00:00Z [not in checkout] (remote chip)"
        ],
        "own": [
          "origin/trunk: Your checkout's origin/trunk is at another commit. This row is the origin's, as last fetched.",
          "origin/feature: Your checkout has no origin/feature of its own. This row is the origin's, as last fetched."
        ],
        "note": "",
        "origin": {
          "fetchedAt": "2026-09-17T13:00:00Z",
          "operation": null
        },
        "error": null
      }
    },
    {
      "step": "the page goes to the same file in the origin's revision",
      "requests": [],
      "filterPending": false,
      "paint": {
        "button": "Working tree · Branch: trunk",
        "open": true,
        "pullRequests": "none cached",
        "workingTree": "Working tree on trunk: /sandbox/checkout (kept whole: checkout) [current]",
        "lists": [
          "working_tree",
          "branch",
          "remote",
          "tag"
        ],
        "kind": "remote",
        "query": "",
        "progress": null,
        "loading": false,
        "switching": true,
        "rows": [
          "origin/trunk 9ba2923 2020-01-01T00:00:00Z [default] [yours differs] (remote chip)",
          "origin/feature f747860 2020-01-01T00:00:00Z [not in checkout] (remote chip)"
        ],
        "own": [
          "origin/trunk: Your checkout's origin/trunk is at another commit. This row is the origin's, as last fetched.",
          "origin/feature: Your checkout has no origin/feature of its own. This row is the origin's, as last fetched."
        ],
        "note": "",
        "origin": {
          "fetchedAt": "2026-09-17T13:00:00Z",
          "operation": null
        },
        "error": null
      },
      "navigated": [
        "/view/g1-bQ"
      ]
    },
    {
      "step": "an acquisition already running is explicitly joined",
      "requests": [
        "GET /api/source/refs?kind=remote",
        "POST /api/source/refresh {\"for\":\"refs\"}",
        "GET /api/source/refs?kind=remote"
      ],
      "filterPending": false,
      "paint": {
        "button": "Working tree · Branch: trunk",
        "open": true,
        "pullRequests": "none cached",
        "workingTree": "Working tree on trunk: /sandbox/checkout (kept whole: checkout) [current]",
        "lists": [
          "working_tree",
          "branch",
          "remote",
          "tag"
        ],
        "kind": "remote",
        "query": "",
        "progress": null,
        "loading": false,
        "switching": false,
        "rows": [
          "origin/trunk 0b51e01 2020-01-01T00:00:00Z (remote chip)"
        ],
        "note": "",
        "origin": {
          "fetchedAt": null,
          "operation": {
            "state": "working",
            "text": "Fetching origin refs…",
            "busy": true,
            "retrying": false,
            "action": null,
            "details": null
          }
        },
        "error": null
      },
      "pullsPending": true
    },
    {
      "step": "an origin not yet fetched offers its operation without hiding checkout refs",
      "requests": [
        "GET /api/source/refs?kind=remote",
        "POST /api/source/refresh {\"for\":\"refs\"}"
      ],
      "filterPending": false,
      "paint": {
        "button": "Working tree · Branch: trunk",
        "open": true,
        "pullRequests": "none cached",
        "workingTree": "Working tree on trunk: /sandbox/checkout (kept whole: checkout) [current]",
        "lists": [
          "working_tree",
          "branch",
          "remote",
          "tag"
        ],
        "kind": "remote",
        "query": "",
        "progress": null,
        "loading": false,
        "switching": false,
        "rows": [
          "origin/trunk 0b51e01 2020-01-01T00:00:00Z (remote chip)"
        ],
        "note": "",
        "origin": {
          "fetchedAt": null,
          "operation": {
            "state": "failed",
            "text": "The origin refresh request could not be confirmed.",
            "busy": false,
            "retrying": false,
            "action": {
              "kind": "activate",
              "label": "Retry",
              "disabled": false
            },
            "details": {
              "at": null
            }
          }
        },
        "error": null
      }
    },
    {
      "step": "an unavailable origin keeps checkout refs and a recovery action",
      "requests": [
        "GET /api/source/refs?kind=remote",
        "POST /api/source/refresh {\"for\":\"refs\"}"
      ],
      "filterPending": false,
      "paint": {
        "button": "Working tree · Branch: trunk",
        "open": true,
        "pullRequests": "none cached",
        "workingTree": "Working tree on trunk: /sandbox/checkout (kept whole: checkout) [current]",
        "lists": [
          "working_tree",
          "branch",
          "remote",
          "tag"
        ],
        "kind": "remote",
        "query": "",
        "progress": null,
        "loading": false,
        "switching": false,
        "rows": [
          "origin/trunk 0b51e01 2020-01-01T00:00:00Z (remote chip)"
        ],
        "note": "",
        "origin": {
          "fetchedAt": null,
          "operation": {
            "state": "failed",
            "text": "The origin refresh request could not be confirmed.",
            "busy": false,
            "retrying": false,
            "action": {
              "kind": "activate",
              "label": "Retry",
              "disabled": false
            },
            "details": {
              "at": null
            }
          }
        },
        "error": null
      }
    }
  ],
  "quietWithoutAStore": {
    "asked": [],
    "origin": null
  },
  "ownDifference": {
    "asRecorded": [
      "yours differs: Your checkout's origin/trunk is at another commit. This row is the origin's, as last fetched.",
      "not in checkout: Your checkout has no origin/feature of its own. This row is the origin's, as last fetched."
    ],
    "yoursEarlier": "yours differs: Your checkout's origin/trunk is at an earlier commit by date. This row is the origin's, as last fetched.",
    "yoursLater": "yours differs: Your checkout's origin/trunk is at a later commit by date. This row is the origin's, as last fetched.",
    "ownBranches": [
      null
    ]
  }
}
? 0
```

The focused controller invariants also exercise mirror Tags, cancellation, late replies,
and the boundary between an origin request and a local tab:

```console
$ node tests/dom/source-ref-selector-origin-refresh.js
{
  "checked": [
    "forced entry, cached rows, acknowledgment deduplication, read-only polling and filtering",
    "late acknowledgments cannot affect close/reopen or local-tab swaps",
    "late listings cannot start a fetch for another opening",
    "typing over the initial request preserves one origin entry intent",
    "mirror Tags fetch and later Branches visits explicitly join running work",
    "authoritative reads clear status failures without erasing unconfirmed requests",
    "typed cancellation and failures retain last-success time and recovery"
  ]
}
? 0
```

<!-- This document follows common-doc-guidelines.md.
See github.com/jlevy/practical-prose and review guidelines before editing.
-->
