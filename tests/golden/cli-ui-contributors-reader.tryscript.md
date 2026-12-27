---
cwd: ../..
sandbox: false
env:
  TZ: "UTC"
---
# Golden Test: A Reader’s Refresh, Retry, and Reset on the Contributors Tab

What a reader’s own hand does to the Contributors tab’s standing question about its
rows’ GitHub accounts (`createIdentityAsk` in
`builtin_plugins/folder/contributors-model.js`). This is the `reader` part of the
session `cli-ui-contributors.tryscript.md` pins, with the same recorded server and
clock, in a transcript of its own so that each stays short enough to review.

A reader’s Refresh or Retry names the first batch of the tab’s rows only
(`CONTRIBUTORS_ENRICH_BATCH_SIZE`), so the first stories are told in a directory one
batch and two rows long: Alice and Bob, the rest of the batch each with a commit under
their own account, then Uma and Val, who have not pushed.
Their scenes print `firstBatchAnswered`, how many rows of the first batch show an
account or a badge, and `rowsPastTheFirstBatch` in full.
A story says `the reader refreshes the page` among the requests, since the tab sends a
Refresh as it sends a Retry.

A Refresh that is answered has the tab put again the question it could not name, so a
row past the first batch whose commit is pushed later gets its account.
A question the Refresh’s own answer changed is put once.
A Refresh that gets no answer leaves the question asked, and so does a Retry.
A reset of saved GitHub data (`POST cache-clear`) leaves the server nothing of its
answers, and the tab asks again.

```console
$ node tests/dom/contributors-session.js reader
{
  "stories": [
    {
      "story": "a commit past the first batch is pushed: the reader's Refresh has the tab ask about it again",
      "scenes": [
        {
          "when": "GitHub has answered for the first batch",
          "inView": true,
          "asked": [
            "+0.00s GET contributors -> stale",
            "+0.00s POST {\"sample_oids\":[\"a11ce00\",\"b0b0000\",\"c003000\",\"c004000\",\"c005000\",\"c006000\",\"c007000\",\"c008000\",\"c009000\",\"c010000\",\"c011000\",\"c012000\",\"c013000\",\"c014000\",\"c015000\",\"c016000\",\"c017000\",\"c018000\",\"c019000\",\"c020000\"]} -> started",
            "+0.25s GET contributors -> stale, a job is running (7 times, the last at +1.75s)",
            "+2.00s GitHub is asked about [\"a11ce00\",\"b0b0000\",\"c003000\",\"c004000\",\"c005000\",\"c006000\",\"c007000\",\"c008000\",\"c009000\",\"c010000\",\"c011000\",\"c012000\",\"c013000\",\"c014000\",\"c015000\",\"c016000\",\"c017000\",\"c018000\",\"c019000\",\"c020000\"] and answers",
            "+2.00s GET contributors -> current",
            "+2.00s POST {\"sample_oids\":[\"e100000\",\"e200000\"]} -> started",
            "+2.00s GET contributors?login=octo-alice&recent_limit=10 -> current, a job is running (3 times, the last at +2.50s)",
            "+2.25s GET contributors -> current, a job is running (2 times, the last at +2.50s)"
          ],
          "identitiesOnTheirWay": true,
          "notice": null,
          "firstBatchAnswered": 20,
          "rowsPastTheFirstBatch": [
            "Uma",
            "Val"
          ]
        },
        {
          "when": "and has neither commit past it",
          "inView": true,
          "asked": [
            "+2.75s GET contributors -> current, a job is running (5 times, the last at +3.75s)",
            "+2.75s GET contributors?login=octo-alice&recent_limit=10 -> current, a job is running (5 times, the last at +3.75s)",
            "+4.00s GitHub is asked about [\"e100000\",\"e200000\"] and answers",
            "+4.00s GET contributors -> current",
            "+4.00s GET contributors?login=octo-alice&recent_limit=10 -> current"
          ],
          "identitiesOnTheirWay": false,
          "notice": null,
          "firstBatchAnswered": 20,
          "rowsPastTheFirstBatch": [
            "Uma",
            "Val"
          ]
        },
        {
          "when": "Uma pushes, and the server's freshness window passes",
          "inView": true,
          "asked": [],
          "identitiesOnTheirWay": false,
          "notice": null,
          "firstBatchAnswered": 20,
          "rowsPastTheFirstBatch": [
            "Uma",
            "Val"
          ]
        },
        {
          "when": "the reader refreshes the page",
          "inView": true,
          "asked": [
            "+65.00s the reader refreshes the page",
            "+65.00s POST {\"sample_oids\":[\"a11ce00\",\"b0b0000\",\"c003000\",\"c004000\",\"c005000\",\"c006000\",\"c007000\",\"c008000\",\"c009000\",\"c010000\",\"c011000\",\"c012000\",\"c013000\",\"c014000\",\"c015000\",\"c016000\",\"c017000\",\"c018000\",\"c019000\",\"c020000\"],\"retry\":true} -> started",
            "+65.00s POST {\"logins\":[\"octo-alice\"],\"retry\":true,\"selected\":true} -> started",
            "+65.25s GET contributors -> current, a job is running (7 times, the last at +66.75s)",
            "+65.25s GET contributors?login=octo-alice&recent_limit=10 -> current, a job is running (7 times, the last at +66.75s)",
            "+67.00s GitHub is asked about [\"b0b0000\"] and answers",
            "+67.00s GitHub is asked about [\"octo-alice\"] and answers",
            "+67.00s GET contributors -> current",
            "+67.00s GET contributors?login=octo-alice&recent_limit=10 -> current",
            "+67.00s POST {\"sample_oids\":[\"e100000\",\"e200000\"]} -> started",
            "+67.25s GET contributors -> current, a job is running (2 times, the last at +67.50s)"
          ],
          "identitiesOnTheirWay": true,
          "notice": null,
          "firstBatchAnswered": 20,
          "rowsPastTheFirstBatch": [
            "Uma",
            "Val"
          ]
        },
        {
          "when": "GitHub has answered again",
          "inView": true,
          "asked": [
            "+67.75s GET contributors -> current, a job is running (5 times, the last at +68.75s)",
            "+69.00s GitHub is asked about [\"e100000\",\"e200000\"] and answers",
            "+69.00s GET contributors -> current",
            "+69.00s POST {\"sample_oids\":[\"e200000\"]} -> not_due"
          ],
          "identitiesOnTheirWay": false,
          "notice": null,
          "firstBatchAnswered": 20,
          "rowsPastTheFirstBatch": [
            "Uma @octo-uma",
            "Val"
          ]
        }
      ]
    },
    {
      "story": "the Refresh's own answer changes what the tab lacks: the question that follows is put once",
      "scenes": [
        {
          "when": "GitHub has answered what it can",
          "inView": true,
          "asked": [
            "+0.00s GET contributors -> stale",
            "+0.00s POST {\"sample_oids\":[\"a11ce00\",\"b0b0000\",\"c003000\",\"c004000\",\"c005000\",\"c006000\",\"c007000\",\"c008000\",\"c009000\",\"c010000\",\"c011000\",\"c012000\",\"c013000\",\"c014000\",\"c015000\",\"c016000\",\"c017000\",\"c018000\",\"c019000\",\"c020000\"]} -> started",
            "+0.25s GET contributors -> stale, a job is running (7 times, the last at +1.75s)",
            "+2.00s GitHub is asked about [\"a11ce00\",\"b0b0000\",\"c003000\",\"c004000\",\"c005000\",\"c006000\",\"c007000\",\"c008000\",\"c009000\",\"c010000\",\"c011000\",\"c012000\",\"c013000\",\"c014000\",\"c015000\",\"c016000\",\"c017000\",\"c018000\",\"c019000\",\"c020000\"] and answers",
            "+2.00s GET contributors -> current",
            "+2.00s POST {\"sample_oids\":[\"c020000\",\"e100000\",\"e200000\"]} -> started",
            "+2.00s GET contributors?login=octo-alice&recent_limit=10 -> current, a job is running (8 times, the last at +3.75s)",
            "+2.25s GET contributors -> current, a job is running (7 times, the last at +3.75s)",
            "+4.00s GitHub is asked about [\"e100000\",\"e200000\"] and answers",
            "+4.00s GET contributors -> current",
            "+4.00s GET contributors?login=octo-alice&recent_limit=10 -> current"
          ],
          "identitiesOnTheirWay": false,
          "notice": null,
          "firstBatchAnswered": 19,
          "rowsPastTheFirstBatch": [
            "Uma",
            "Val"
          ]
        },
        {
          "when": "the last of the first batch pushes, and the reader refreshes the page",
          "inView": true,
          "asked": [
            "+65.00s the reader refreshes the page",
            "+65.00s POST {\"sample_oids\":[\"a11ce00\",\"b0b0000\",\"c003000\",\"c004000\",\"c005000\",\"c006000\",\"c007000\",\"c008000\",\"c009000\",\"c010000\",\"c011000\",\"c012000\",\"c013000\",\"c014000\",\"c015000\",\"c016000\",\"c017000\",\"c018000\",\"c019000\",\"c020000\"],\"retry\":true} -> started",
            "+65.00s POST {\"logins\":[\"octo-alice\"],\"retry\":true,\"selected\":true} -> started",
            "+65.25s GET contributors -> current, a job is running (7 times, the last at +66.75s)",
            "+65.25s GET contributors?login=octo-alice&recent_limit=10 -> current, a job is running (7 times, the last at +66.75s)",
            "+67.00s GitHub is asked about [\"b0b0000\",\"c020000\"] and answers",
            "+67.00s GitHub is asked about [\"octo-alice\"] and answers",
            "+67.00s GET contributors -> current",
            "+67.00s POST {\"sample_oids\":[\"e100000\",\"e200000\"]} -> started",
            "+67.00s GET contributors?login=octo-alice&recent_limit=10 -> current, a job is running (8 times, the last at +68.75s)",
            "+67.25s GET contributors -> current, a job is running (7 times, the last at +68.75s)",
            "+69.00s GitHub is asked about [\"e100000\",\"e200000\"] and answers",
            "+69.00s GET contributors -> current",
            "+69.00s GET contributors?login=octo-alice&recent_limit=10 -> current"
          ],
          "identitiesOnTheirWay": false,
          "notice": null,
          "firstBatchAnswered": 20,
          "rowsPastTheFirstBatch": [
            "Uma",
            "Val"
          ]
        }
      ]
    },
    {
      "story": "a Refresh that gets no answer leaves the tab's question asked, and the next one is answered",
      "scenes": [
        {
          "when": "GitHub has answered what it can",
          "inView": true,
          "asked": [
            "+0.00s GET contributors -> stale",
            "+0.00s POST {\"sample_oids\":[\"a11ce00\",\"b0b0000\",\"c003000\",\"c004000\",\"c005000\",\"c006000\",\"c007000\",\"c008000\",\"c009000\",\"c010000\",\"c011000\",\"c012000\",\"c013000\",\"c014000\",\"c015000\",\"c016000\",\"c017000\",\"c018000\",\"c019000\",\"c020000\"]} -> started",
            "+0.25s GET contributors -> stale, a job is running (7 times, the last at +1.75s)",
            "+2.00s GitHub is asked about [\"a11ce00\",\"b0b0000\",\"c003000\",\"c004000\",\"c005000\",\"c006000\",\"c007000\",\"c008000\",\"c009000\",\"c010000\",\"c011000\",\"c012000\",\"c013000\",\"c014000\",\"c015000\",\"c016000\",\"c017000\",\"c018000\",\"c019000\",\"c020000\"] and answers",
            "+2.00s GET contributors -> current",
            "+2.00s POST {\"sample_oids\":[\"e100000\",\"e200000\"]} -> started",
            "+2.00s GET contributors?login=octo-alice&recent_limit=10 -> current, a job is running (8 times, the last at +3.75s)",
            "+2.25s GET contributors -> current, a job is running (7 times, the last at +3.75s)",
            "+4.00s GitHub is asked about [\"e100000\",\"e200000\"] and answers",
            "+4.00s GET contributors -> current",
            "+4.00s GET contributors?login=octo-alice&recent_limit=10 -> current"
          ],
          "identitiesOnTheirWay": false,
          "notice": null,
          "firstBatchAnswered": 20,
          "rowsPastTheFirstBatch": [
            "Uma",
            "Val"
          ]
        },
        {
          "when": "Uma pushes, the server stops, and the reader refreshes the page",
          "inView": true,
          "asked": [
            "+65.00s the reader refreshes the page",
            "+65.00s POST {\"sample_oids\":[\"a11ce00\",\"b0b0000\",\"c003000\",\"c004000\",\"c005000\",\"c006000\",\"c007000\",\"c008000\",\"c009000\",\"c010000\",\"c011000\",\"c012000\",\"c013000\",\"c014000\",\"c015000\",\"c016000\",\"c017000\",\"c018000\",\"c019000\",\"c020000\"],\"retry\":true} gets no answer",
            "+65.00s POST {\"logins\":[\"octo-alice\"],\"retry\":true,\"selected\":true} gets no answer"
          ],
          "identitiesOnTheirWay": false,
          "notice": null,
          "health": "offline: Could not load GitHub contributor profiles; showing local Git data.",
          "firstBatchAnswered": 20,
          "rowsPastTheFirstBatch": [
            "Uma",
            "Val"
          ]
        },
        {
          "when": "the server is back, and the reader refreshes again",
          "inView": true,
          "asked": [
            "+125.00s the reader refreshes the page",
            "+125.00s POST {\"sample_oids\":[\"a11ce00\",\"b0b0000\",\"c003000\",\"c004000\",\"c005000\",\"c006000\",\"c007000\",\"c008000\",\"c009000\",\"c010000\",\"c011000\",\"c012000\",\"c013000\",\"c014000\",\"c015000\",\"c016000\",\"c017000\",\"c018000\",\"c019000\",\"c020000\"],\"retry\":true} -> started",
            "+125.00s POST {\"logins\":[\"octo-alice\"],\"retry\":true,\"selected\":true} -> started",
            "+125.25s GET contributors -> current, a job is running (7 times, the last at +126.75s)",
            "+125.25s GET contributors?login=octo-alice&recent_limit=10 -> current, a job is running (7 times, the last at +126.75s)",
            "+127.00s GitHub is asked about [\"b0b0000\"] and answers",
            "+127.00s GitHub is asked about [\"octo-alice\"] and answers",
            "+127.00s GET contributors -> current",
            "+127.00s GET contributors?login=octo-alice&recent_limit=10 -> current",
            "+127.00s POST {\"sample_oids\":[\"e100000\",\"e200000\"]} -> started",
            "+127.25s GET contributors -> current, a job is running (7 times, the last at +128.75s)",
            "+129.00s GitHub is asked about [\"e100000\",\"e200000\"] and answers",
            "+129.00s GET contributors -> current",
            "+129.00s POST {\"sample_oids\":[\"e200000\"]} -> not_due"
          ],
          "identitiesOnTheirWay": false,
          "notice": null,
          "firstBatchAnswered": 20,
          "rowsPastTheFirstBatch": [
            "Uma @octo-uma",
            "Val"
          ]
        }
      ]
    },
    {
      "story": "the tab's ask gets no answer, and Retry's finds nothing new: the tab's question stays asked",
      "scenes": [
        {
          "when": "the server stops as the tab asks",
          "inView": true,
          "asked": [
            "+0.00s GET contributors -> stale",
            "+0.00s POST {\"sample_oids\":[\"fae0000\"]} is on its way",
            "+0.00s POST {\"sample_oids\":[\"fae0000\"]} gets no answer"
          ],
          "rows": [
            "Fae"
          ],
          "identitiesOnTheirWay": false,
          "notice": null,
          "health": "offline: Could not load GitHub contributor profiles; showing local Git data."
        },
        {
          "when": "the server is back, and the reader refreshes",
          "inView": true,
          "asked": [
            "+0.00s the reader refreshes the page",
            "+0.00s POST {\"sample_oids\":[\"fae0000\"],\"retry\":true} -> started",
            "+0.25s GET contributors -> stale, a job is running (7 times, the last at +1.75s)",
            "+2.00s GitHub is asked about [\"fae0000\"] and answers",
            "+2.00s GET contributors -> stale"
          ],
          "rows": [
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
            "Fae"
          ],
          "identitiesOnTheirWay": false,
          "notice": null
        }
      ]
    },
    {
      "story": "saved GitHub data is reset: the tab asks again about a commit GitHub lacked",
      "scenes": [
        {
          "when": "GitHub has no commit of Fae's",
          "inView": true,
          "asked": [
            "+0.00s GET contributors -> stale",
            "+0.00s POST {\"sample_oids\":[\"fae0000\"]} -> started",
            "+0.25s GET contributors -> stale, a job is running (7 times, the last at +1.75s)",
            "+2.00s GitHub is asked about [\"fae0000\"] and answers",
            "+2.00s GET contributors -> stale"
          ],
          "rows": [
            "Fae"
          ],
          "identitiesOnTheirWay": false,
          "notice": null
        },
        {
          "when": "Fae pushes",
          "inView": true,
          "asked": [],
          "rows": [
            "Fae"
          ],
          "identitiesOnTheirWay": false,
          "notice": null
        },
        {
          "when": "the reader resets saved GitHub data",
          "inView": true,
          "asked": [
            "+3.50s POST cache-clear -> cleared",
            "+3.50s GET contributors -> absent",
            "+3.50s POST {\"sample_oids\":[\"fae0000\"]} -> started",
            "+3.75s GET contributors -> absent, a job is running (7 times, the last at +5.25s)",
            "+5.50s GitHub is asked about [\"fae0000\"] and answers",
            "+5.50s GET contributors -> current",
            "+5.50s GET contributors?login=octo-fae&recent_limit=10 -> current"
          ],
          "rows": [
            "Fae @octo-fae"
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
