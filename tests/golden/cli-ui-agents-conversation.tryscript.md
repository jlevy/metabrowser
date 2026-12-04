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
    "pending": null
  }
}
? 0
```
