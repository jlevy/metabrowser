---
cwd: ../..
sandbox: false
---
# Golden Test for Conversation Branches

Run the state the browser uses for every Conversation branch.
Earlier pages preserve the follow cursor.
A cancelled request cannot paint.
Resuming continues from the same cursor and skips overlapping records.
A source reset starts a fresh window.
The initial file view paints its tail, then walks back within a page budget to find a
prompt.
Overlapping assistant representations keep their original source without a second
bubble. Grouped activity keeps record order.

```console
$ node tests/dom/agents-conversation-session.js
{
  "requests": [
    {
      "agent": "codex",
      "id": "child",
      "home": ".codex",
      "cancelled": false
    },
    {
      "agent": "codex",
      "id": "child",
      "home": ".codex",
      "before": "older",
      "cancelled": false
    },
    {
      "agent": "codex",
      "id": "child",
      "home": ".codex",
      "after": "tail",
      "cancelled": true
    },
    {
      "agent": "codex",
      "id": "child",
      "home": ".codex",
      "after": "tail",
      "cancelled": false
    },
    {
      "agent": "codex",
      "id": "child",
      "home": ".codex",
      "after": "next",
      "cancelled": false
    },
    {
      "agent": "codex",
      "id": "child",
      "home": ".codex",
      "before": "replacement-older",
      "cancelled": true
    }
  ],
  "painted": [
    {
      "direction": "latest",
      "rows": [
        "b",
        "c"
      ]
    },
    {
      "direction": "before",
      "rows": [
        "a"
      ]
    },
    {
      "direction": "after",
      "rows": [
        "d"
      ]
    },
    {
      "direction": "after",
      "rows": [
        "b"
      ]
    }
  ],
  "final": {
    "before": "replacement-older",
    "after": "replacement-tail",
    "pending": null,
    "findingPrompt": false
  },
  "opening": {
    "requests": [
      {
        "path": "session.jsonl"
      },
      {
        "path": "session.jsonl",
        "before": "back-one",
        "limit": "120"
      },
      {
        "path": "session.jsonl",
        "before": "back-two",
        "limit": "120"
      }
    ],
    "painted": [
      {
        "direction": "latest",
        "openingOlder": false,
        "rows": [
          [
            "tool",
            "tool-call"
          ],
          [
            "report",
            "text"
          ]
        ]
      },
      {
        "direction": "before",
        "openingOlder": true,
        "rows": [
          [
            "report-source",
            "context"
          ]
        ]
      },
      {
        "direction": "before",
        "openingOlder": true,
        "rows": [
          [
            "question",
            "prompt"
          ]
        ]
      }
    ]
  },
  "canceledOpening": [
    "report"
  ],
  "automatedOpening": [
    {
      "path": "review.jsonl"
    }
  ],
  "search": [
    [
      "recent",
      {
        "active": true,
        "count": 1,
        "position": 1
      }
    ],
    [
      "prepended",
      {
        "active": true,
        "count": 2,
        "position": 2
      }
    ],
    [
      "earlier",
      {
        "active": true,
        "count": 2,
        "position": 1
      }
    ],
    [
      "latest",
      {
        "active": true,
        "count": 3,
        "position": 3
      }
    ],
    [
      "reset",
      {
        "active": true,
        "count": 0,
        "position": 0
      }
    ]
  ],
  "toolLinks": [
    "result-row",
    "call-row"
  ],
  "groups": [
    [
      "message",
      [
        "question"
      ]
    ],
    [
      "message",
      [
        "report"
      ]
    ],
    [
      "activity",
      [
        "tool",
        "report-source"
      ]
    ],
    [
      "message",
      [
        "conclusion"
      ]
    ]
  ]
}
? 0
```
