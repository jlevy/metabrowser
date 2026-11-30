---
cwd: ../..
sandbox: false
---
# Golden Test: The Retry an Inventory Answer Asks For

A route that reads the inventory answers 503 when it could not answer now: no single
version of the inventory could give the answer (`inventory_version_moved`), its provider
failed or is being replaced (`inventory_provider_failed`), or the inventory is
unavailable (`inventory_unavailable`), as a root left failed is until the server probes
it again and a closed inventory is for good.
The body’s `code` starts with `inventory_`, its `error` is a sentence for the reader,
and `Retry-After` says how long to wait when asking again can help; a closed inventory’s
answer has none (`src/metabrowser/inventory_moved.py`; `cli-api-inventory-moved.txt`
pins the answers). The shell and the SDK make every inventory-backed request through
`fetchInventory` in `static/plugin-sdk.js`, which hands such an answer to
`static/inventory-retry.js`, fetched on demand at a page’s first 503.

This browserless session runs those production scripts, with app.js’s `loadTree`,
`filesMetadataBand`, and index progress poll extracted verbatim, and the SDK’s
`watchRollup` for a folder view’s totals.
Only the server and the clock are doubles.
`answers` lists each inventory answer the server double gave, its `Retry-After` and
body, which `tests/test_inventory_retry_session.py` ties to the server’s
`InventoryOutcome` for its code and hint.
Each step lists what the page `did`, in order, and what the Files panel’s metadata band
then shows (`status`) and which timers are pending; `limits` are the policy’s constants,
`INVENTORY_RETRY_MAX_ATTEMPTS` and `INVENTORY_RETRY_MAX_WAIT_MS`. The transcript pins
these behaviors:

- An inventory 503 with `Retry-After` waits that long and asks again; a request is asked
  again at most `maxAttempts` times, and no wait is longer than `maxWaitMs`.
- A moved version or a provider being replaced says nothing at its first wait; a wait
  after a retry that did not answer says “The folder’s index is busy; retrying…”. A root
  left failed says at once that the index is unavailable and when it will retry.
- An answer with no `Retry-After`, or the last of the attempts, stands as `fetch` would
  have given it, and the Files panel shows the server’s sentence with the one remedy.
- An answer that is not a 503, or a 503 that is not the inventory’s, is left as it came;
  only a 503 loads the retry.
- The retry’s own signal, which a newer Files tree load aborts, and the request’s
  signal, which a disposed folder view’s watch aborts, end the retries at once: the
  timer is cleared, the status goes, nothing more is asked, and the older load paints
  nothing.
- Requests waiting at once share one status line in the band, which the latest writes
  and which goes when the last of them ends.
- A root left failed answers the progress poll with a 200 whose status is `failed`, not
  a 503: the poll stops, its row goes, and no retry loads.

```console
$ node tests/dom/inventory-retry-session.js
{
  "limits": {
    "maxAttempts": 5,
    "maxWaitMs": 30000
  },
  "scenarios": [
    {
      "scenario": "a moved version answers at the first retry",
      "steps": [
        {
          "step": "the tree is asked for while its version moves: the retry loads, and its first wait says nothing",
          "did": [
            "GET /api/tree?depth=2 → 503 inventory_version_moved, Retry-After 1",
            "loaded inventory-retry.js, the on-demand bundle",
            "timer: 1000 ms"
          ],
          "after": {
            "status": [],
            "timers": [
              "1000 ms"
            ]
          }
        },
        {
          "step": "a second later it asks again and is answered",
          "did": [
            "clock: 1000 ms passed",
            "GET /api/tree?depth=2 → 200",
            "tree: answered 200"
          ],
          "after": {
            "status": [],
            "timers": []
          }
        }
      ]
    },
    {
      "scenario": "a provider being replaced says the index is busy",
      "steps": [
        {
          "step": "the tree is asked for while the provider is replaced",
          "did": [
            "GET /api/tree?depth=2 → 503 inventory_provider_failed, Retry-After 1",
            "loaded inventory-retry.js, the on-demand bundle",
            "timer: 1000 ms"
          ],
          "after": {
            "status": [],
            "timers": [
              "1000 ms"
            ]
          }
        },
        {
          "step": "the first retry is not answered either: the band says the index is busy",
          "did": [
            "clock: 1000 ms passed",
            "GET /api/tree?depth=2 → 503 inventory_provider_failed, Retry-After 1",
            "timer: 1000 ms"
          ],
          "after": {
            "status": [
              "The folder’s index is busy; retrying…"
            ],
            "timers": [
              "1000 ms"
            ]
          }
        },
        {
          "step": "nor the second: the line stays as it was",
          "did": [
            "clock: 1000 ms passed",
            "GET /api/tree?depth=2 → 503 inventory_provider_failed, Retry-After 1",
            "timer: 1000 ms"
          ],
          "after": {
            "status": [
              "The folder’s index is busy; retrying…"
            ],
            "timers": [
              "1000 ms"
            ]
          }
        },
        {
          "step": "the third is answered, and the line goes",
          "did": [
            "clock: 1000 ms passed",
            "GET /api/tree?depth=2 → 200",
            "tree: answered 200"
          ],
          "after": {
            "status": [],
            "timers": []
          }
        }
      ]
    },
    {
      "scenario": "every attempt is used, and the last answer stands with the server's sentence",
      "steps": [
        {
          "step": "the tree is asked for, and every answer says the version moved",
          "did": [
            "GET /api/tree?depth=2 → 503 inventory_version_moved, Retry-After 1",
            "loaded inventory-retry.js, the on-demand bundle",
            "timer: 1000 ms"
          ],
          "after": {
            "status": [],
            "timers": [
              "1000 ms"
            ]
          }
        },
        {
          "step": "the clock runs until the retries end",
          "did": [
            "clock: 1000 ms passed",
            "GET /api/tree?depth=2 → 503 inventory_version_moved, Retry-After 1",
            "timer: 1000 ms",
            "clock: 1000 ms passed",
            "GET /api/tree?depth=2 → 503 inventory_version_moved, Retry-After 1",
            "timer: 1000 ms",
            "clock: 1000 ms passed",
            "GET /api/tree?depth=2 → 503 inventory_version_moved, Retry-After 1",
            "timer: 1000 ms",
            "clock: 1000 ms passed",
            "GET /api/tree?depth=2 → 503 inventory_version_moved, Retry-After 1",
            "timer: 1000 ms",
            "clock: 1000 ms passed",
            "GET /api/tree?depth=2 → 503 inventory_version_moved, Retry-After 1",
            "console: inventory retry: inventory_version_moved stands after 5 retries (attempts-used)",
            "tree: answered 503, its retries ended; the panel's failure: <div class=\"preview-empty\" role=\"alert\">Inventory changed while this answer was read. Reload the page to try again.</div>"
          ],
          "after": {
            "status": [],
            "timers": []
          }
        }
      ]
    },
    {
      "scenario": "a root left failed says so at once, and a long Retry-After is clamped",
      "steps": [
        {
          "step": "the tree is asked for on a root left failed, which the server probes again in two minutes",
          "did": [
            "GET /api/tree?depth=2 → 503 inventory_unavailable, Retry-After 120",
            "loaded inventory-retry.js, the on-demand bundle",
            "timer: 30000 ms"
          ],
          "after": {
            "status": [
              "The folder’s index is unavailable; retrying in 30 s…"
            ],
            "timers": [
              "30000 ms"
            ]
          }
        },
        {
          "step": "the clamped wait ends, the server probed early, and the tree answers",
          "did": [
            "clock: 30000 ms passed",
            "GET /api/tree?depth=2 → 200",
            "tree: answered 200"
          ],
          "after": {
            "status": [],
            "timers": []
          }
        }
      ]
    },
    {
      "scenario": "an answer with no Retry-After stands at once",
      "steps": [
        {
          "step": "the tree is asked for on an inventory that is closed, which nothing reopens: no Retry-After, and it stands at once",
          "did": [
            "GET /api/tree?depth=2 → 503 inventory_unavailable, no Retry-After",
            "loaded inventory-retry.js, the on-demand bundle",
            "console: inventory retry: inventory_unavailable stands after 0 retries (no-retry-after)",
            "tree: answered 503, its retries ended; the panel's failure: <div class=\"preview-empty\" role=\"alert\">The folder's inventory is unavailable. Reload the page to try again.</div>"
          ],
          "after": {
            "status": [],
            "timers": []
          }
        }
      ]
    },
    {
      "scenario": "a newer load ends the older one's wait",
      "steps": [
        {
          "step": "the tree is asked for while the provider is replaced",
          "did": [
            "GET /api/tree?depth=2 → 503 inventory_provider_failed, Retry-After 1",
            "loaded inventory-retry.js, the on-demand bundle",
            "timer: 1000 ms"
          ],
          "after": {
            "status": [],
            "timers": [
              "1000 ms"
            ]
          }
        },
        {
          "step": "its first retry is not answered: the band says the index is busy",
          "did": [
            "clock: 1000 ms passed",
            "GET /api/tree?depth=2 → 503 inventory_provider_failed, Retry-After 1",
            "timer: 1000 ms"
          ],
          "after": {
            "status": [
              "The folder’s index is busy; retrying…"
            ],
            "timers": [
              "1000 ms"
            ]
          }
        },
        {
          "step": "a newer load ends its retries: the timer and the line go at once",
          "did": [
            "timer: cleared",
            "tree: rejected, AbortError"
          ],
          "after": {
            "status": [],
            "timers": []
          }
        },
        {
          "step": "time passes: nothing more is asked",
          "did": [],
          "after": {
            "status": [],
            "timers": []
          }
        }
      ]
    },
    {
      "scenario": "the request's own signal ends its retries",
      "steps": [
        {
          "step": "the tree is asked for on a root left failed",
          "did": [
            "GET /api/tree?depth=2 → 503 inventory_unavailable, Retry-After 20",
            "loaded inventory-retry.js, the on-demand bundle",
            "timer: 20000 ms"
          ],
          "after": {
            "status": [
              "The folder’s index is unavailable; retrying in 20 s…"
            ],
            "timers": [
              "20000 ms"
            ]
          }
        },
        {
          "step": "the request itself is aborted, as a disposed view's is",
          "did": [
            "timer: cleared",
            "tree: rejected, AbortError"
          ],
          "after": {
            "status": [],
            "timers": []
          }
        },
        {
          "step": "time passes: nothing more is asked",
          "did": [],
          "after": {
            "status": [],
            "timers": []
          }
        }
      ]
    },
    {
      "scenario": "a load ended before its 503 arrives never waits",
      "steps": [
        {
          "step": "the tree is asked for, and the server holds its answer",
          "did": [
            "GET /api/tree?depth=2: held"
          ],
          "after": {
            "status": [],
            "timers": []
          }
        },
        {
          "step": "a newer load ends its retries before the answer arrives",
          "did": [],
          "after": {
            "status": [],
            "timers": []
          }
        },
        {
          "step": "the held answer says the version moved: it waits for nothing",
          "did": [
            "GET /api/tree?depth=2 → 503 inventory_version_moved, Retry-After 1",
            "loaded inventory-retry.js, the on-demand bundle",
            "tree: rejected, AbortError"
          ],
          "after": {
            "status": [],
            "timers": []
          }
        }
      ]
    },
    {
      "scenario": "answers that are not the inventory's pass through",
      "steps": [
        {
          "step": "an answer that is not a 503 does not load the retry",
          "did": [
            "GET /api/fine → 200",
            "fine: answered 200",
            "GET /api/server-error → 500",
            "server error: answered 500"
          ],
          "after": {
            "status": [],
            "timers": []
          }
        },
        {
          "step": "a 503 that is not the inventory's stands as it came",
          "did": [
            "GET /api/other-503 → 503",
            "loaded inventory-retry.js, the on-demand bundle",
            "another 503: answered 503",
            "GET /api/not-json → 503",
            "a 503 with no JSON: answered 503"
          ],
          "after": {
            "status": [],
            "timers": []
          }
        }
      ]
    },
    {
      "scenario": "two waiting requests share the band's one status line",
      "steps": [
        {
          "step": "the tree and the folder's totals are both asked for",
          "did": [
            "GET /api/tree?depth=2 → 503 inventory_provider_failed, Retry-After 1",
            "GET /api/rollup?path= → 503 inventory_unavailable, Retry-After 10",
            "loaded inventory-retry.js, the on-demand bundle",
            "timer: 1000 ms",
            "timer: 10000 ms"
          ],
          "after": {
            "status": [
              "The folder’s index is unavailable; retrying in 10 s…"
            ],
            "timers": [
              "1000 ms",
              "10000 ms"
            ]
          }
        },
        {
          "step": "a second passes: the tree's retry is not answered, and its line is shown",
          "did": [
            "clock: 1000 ms passed",
            "GET /api/tree?depth=2 → 503 inventory_provider_failed, Retry-After 1",
            "timer: 1000 ms"
          ],
          "after": {
            "status": [
              "The folder’s index is busy; retrying…"
            ],
            "timers": [
              "10000 ms",
              "1000 ms"
            ]
          }
        },
        {
          "step": "the tree's next retry is answered: the totals' line is shown again",
          "did": [
            "clock: 1000 ms passed",
            "GET /api/tree?depth=2 → 200",
            "tree: answered 200"
          ],
          "after": {
            "status": [
              "The folder’s index is unavailable; retrying in 10 s…"
            ],
            "timers": [
              "10000 ms"
            ]
          }
        },
        {
          "step": "the totals' wait ends and they are answered: the note goes",
          "did": [
            "clock: 10000 ms passed",
            "GET /api/rollup?path= → 200",
            "rollup: answered 200"
          ],
          "after": {
            "status": [],
            "timers": []
          }
        }
      ]
    },
    {
      "scenario": "the Files tree paints once a retry is answered",
      "steps": [
        {
          "step": "the Files tree loads while the provider is replaced",
          "did": [
            "GET /api/tree?depth=2 → 503 inventory_provider_failed, Retry-After 1",
            "loaded inventory-retry.js, the on-demand bundle",
            "timer: 1000 ms"
          ],
          "after": {
            "status": [],
            "timers": [
              "1000 ms"
            ]
          }
        },
        {
          "step": "the first retry is not answered: the band says the index is busy",
          "did": [
            "clock: 1000 ms passed",
            "GET /api/tree?depth=2 → 503 inventory_provider_failed, Retry-After 1",
            "timer: 1000 ms"
          ],
          "after": {
            "status": [
              "The folder’s index is busy; retrying…"
            ],
            "timers": [
              "1000 ms"
            ]
          }
        },
        {
          "step": "the second is answered: the tree paints, and the line goes",
          "did": [
            "clock: 1000 ms passed",
            "GET /api/tree?depth=2 → 200",
            "tree: painted docs, README.md",
            "loadTree: settled"
          ],
          "after": {
            "status": [],
            "timers": []
          }
        }
      ]
    },
    {
      "scenario": "the Files tree whose retries run out shows the server's sentence",
      "steps": [
        {
          "step": "the Files tree loads, and every answer says the version moved",
          "did": [
            "GET /api/tree?depth=2 → 503 inventory_version_moved, Retry-After 1",
            "loaded inventory-retry.js, the on-demand bundle",
            "timer: 1000 ms"
          ],
          "after": {
            "status": [],
            "timers": [
              "1000 ms"
            ]
          }
        },
        {
          "step": "the retries end: the panel says what the server said, with the one remedy",
          "did": [
            "clock: 1000 ms passed",
            "GET /api/tree?depth=2 → 503 inventory_version_moved, Retry-After 1",
            "timer: 1000 ms",
            "clock: 1000 ms passed",
            "GET /api/tree?depth=2 → 503 inventory_version_moved, Retry-After 1",
            "timer: 1000 ms",
            "clock: 1000 ms passed",
            "GET /api/tree?depth=2 → 503 inventory_version_moved, Retry-After 1",
            "timer: 1000 ms",
            "clock: 1000 ms passed",
            "GET /api/tree?depth=2 → 503 inventory_version_moved, Retry-After 1",
            "timer: 1000 ms",
            "clock: 1000 ms passed",
            "GET /api/tree?depth=2 → 503 inventory_version_moved, Retry-After 1",
            "console: inventory retry: inventory_version_moved stands after 5 retries (attempts-used)",
            "console: loadTree: could not load the tree",
            "#tree-content: <div class=\"preview-empty\" role=\"alert\">Inventory changed while this answer was read. Reload the page to try again.</div>",
            "loadTree: settled"
          ],
          "after": {
            "status": [],
            "timers": []
          }
        }
      ]
    },
    {
      "scenario": "a newer Files tree load ends the older one's retries",
      "steps": [
        {
          "step": "the Files tree loads while the provider is replaced",
          "did": [
            "GET /api/tree?depth=2 → 503 inventory_provider_failed, Retry-After 1",
            "loaded inventory-retry.js, the on-demand bundle",
            "timer: 1000 ms"
          ],
          "after": {
            "status": [],
            "timers": [
              "1000 ms"
            ]
          }
        },
        {
          "step": "its first retry is not answered: the band says the index is busy",
          "did": [
            "clock: 1000 ms passed",
            "GET /api/tree?depth=2 → 503 inventory_provider_failed, Retry-After 1",
            "timer: 1000 ms"
          ],
          "after": {
            "status": [
              "The folder’s index is busy; retrying…"
            ],
            "timers": [
              "1000 ms"
            ]
          }
        },
        {
          "step": "the reader filters to Markdown: the newer load ends the older's retries and paints",
          "did": [
            "timer: cleared",
            "GET /api/tree?depth=2&types=.md → 200",
            "first load: settled",
            "tree: painted notes.md",
            "newer load: settled"
          ],
          "after": {
            "status": [],
            "timers": []
          }
        },
        {
          "step": "time passes: the older load asks nothing more and paints nothing",
          "did": [],
          "after": {
            "status": [],
            "timers": []
          }
        }
      ]
    },
    {
      "scenario": "a folder view's totals stop retrying when the view is disposed",
      "steps": [
        {
          "step": "a folder view watches its totals while the provider is replaced",
          "did": [
            "GET /api/rollup?path=docs&ext_rank=bytes → 503 inventory_provider_failed, Retry-After 1",
            "loaded inventory-retry.js, the on-demand bundle",
            "timer: 1000 ms"
          ],
          "after": {
            "status": [],
            "timers": [
              "1000 ms"
            ]
          }
        },
        {
          "step": "the view is replaced, and its watch disposed, while it waits",
          "did": [
            "timer: cleared"
          ],
          "after": {
            "status": [],
            "timers": []
          }
        },
        {
          "step": "time passes: nothing more is asked, and the view is told nothing",
          "did": [
            "folder view: 0 errors reported"
          ],
          "after": {
            "status": [],
            "timers": []
          }
        }
      ]
    },
    {
      "scenario": "a root left failed ends the progress poll and shows no scan",
      "steps": [
        {
          "step": "the progress poll starts while the supervisor reopens the root",
          "did": [
            "GET /api/index/progress → 200",
            "interval: every 1000 ms",
            "#index-progress: shown, “Scanning…”"
          ],
          "after": {
            "status": [],
            "timers": [
              "every 1000 ms"
            ]
          }
        },
        {
          "step": "the root is left failed: its 200 ends the poll and the row, and no retry loads",
          "did": [
            "clock: 1000 ms passed",
            "GET /api/index/progress → 200",
            "#index-progress: hidden",
            "announced: the scan ended",
            "tree: pending totals refreshed",
            "interval: cleared"
          ],
          "after": {
            "status": [],
            "timers": []
          }
        },
        {
          "step": "time passes: nothing more is asked",
          "did": [],
          "after": {
            "status": [],
            "timers": []
          }
        }
      ]
    }
  ],
  "answers": {
    "503 inventory_version_moved, Retry-After 1": {
      "Retry-After": "1",
      "body": {
        "error": "Inventory changed while this answer was read",
        "code": "inventory_version_moved",
        "retry_after_s": 1
      }
    },
    "503 inventory_provider_failed, Retry-After 1": {
      "Retry-After": "1",
      "body": {
        "error": "The inventory provider failed while this answer was read",
        "code": "inventory_provider_failed",
        "retry_after_s": 1
      }
    },
    "503 inventory_unavailable, Retry-After 120": {
      "Retry-After": "120",
      "body": {
        "error": "The folder's inventory is unavailable",
        "code": "inventory_unavailable",
        "retry_after_s": 120
      }
    },
    "503 inventory_unavailable, no Retry-After": {
      "Retry-After": null,
      "body": {
        "error": "The folder's inventory is unavailable",
        "code": "inventory_unavailable",
        "retry_after_s": null
      }
    },
    "503 inventory_unavailable, Retry-After 20": {
      "Retry-After": "20",
      "body": {
        "error": "The folder's inventory is unavailable",
        "code": "inventory_unavailable",
        "retry_after_s": 20
      }
    },
    "503 inventory_unavailable, Retry-After 10": {
      "Retry-After": "10",
      "body": {
        "error": "The folder's inventory is unavailable",
        "code": "inventory_unavailable",
        "retry_after_s": 10
      }
    }
  }
}
? 0
```

<!-- This document follows common-doc-guidelines.md.
See github.com/jlevy/practical-prose and review guidelines before editing.
-->
