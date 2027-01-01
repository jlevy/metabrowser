---
cwd: ../..
sandbox: false
env:
  TZ: "UTC"
---
# Golden test: Token speedometer, 3-arc OKLCH palette, and Human/Automated grouping

Pins the production browser modules (`usage-colors.js`, `usage-model.js`,
`usage-state.js`, and `session-rows.js#sessionGroupsHtml`) without a browser:

- Three disjoint OKLCH provider arcs (warm Claude, botanical Gemini/Antigravity, cool
  OpenAI/Codex) with order-independent tone reservation and ambiguity labels.
- Live poller, SSE `nudgeLive()` wakeups, optional `pricing=1` on cold ranges
  (`7d`/`30d`/`90d`/`all`), held history clock, live interval switching, visibility
  pause, and disposal aborts.
- Plot bin geometry (`clockBins`), packet splitting (`packetParts`), monotonic ceiling
  expansion (`meterCeilings`, `meterStartCeilings`), and Human/Automated/Unconfirmed
  overview roster grouping (`sessionGroupsHtml`).

```console
$ node tests/dom/agents-usage-session.js
{
  "providers": {
    "claude": [
      "erlang",
      "rust",
      "javascript",
      "scala",
      "sqlite"
    ],
    "gemini": [
      "shell",
      "vue",
      "dart",
      "open-document",
      "org"
    ],
    "openai": [
      "go",
      "php",
      "elixir",
      "python",
      "csharp"
    ]
  },
  "states": [
    "history paused",
    "7d",
    "5m",
    "history following",
    "bar interval 30s",
    "bar interval 10s",
    "all"
  ],
  "historyLoadingCount": 3,
  "historyFailures": [],
  "requests": [
    {
      "folder": "both",
      "range": "live",
      "bucket": "5s",
      "cancelled": false
    },
    {
      "folder": "both",
      "range": "15m",
      "cancelled": false
    },
    {
      "folder": "both",
      "range": "live",
      "bucket": "5s",
      "cancelled": false
    },
    {
      "folder": "both",
      "range": "live",
      "bucket": "5s",
      "cancelled": false
    },
    {
      "folder": "both",
      "range": "7d",
      "now": 101,
      "pricing": "1",
      "cancelled": true
    },
    {
      "folder": "both",
      "range": "5m",
      "now": 101,
      "cancelled": false
    },
    {
      "folder": "both",
      "range": "5m",
      "cancelled": false
    },
    {
      "folder": "both",
      "range": "live",
      "bucket": "30s",
      "cancelled": true
    },
    {
      "folder": "both",
      "range": "live",
      "bucket": "10s",
      "cancelled": false
    },
    {
      "folder": "both",
      "range": "all",
      "pricing": "1",
      "cancelled": false
    },
    {
      "folder": "both",
      "range": "live",
      "bucket": "10s",
      "cancelled": true
    },
    {
      "folder": "both",
      "range": "all",
      "pricing": "1",
      "cancelled": true
    }
  ],
  "painted": [
    "meter 101",
    "history 15m at 101",
    "meter 102",
    "meter 107",
    "history 5m at 101",
    "history 5m at 107",
    "meter 114",
    "history all at 114"
  ],
  "window": [
    40,
    100
  ],
  "emptyBins": 12,
  "parts": {
    "responses": [
      {
        "model": "gemini-omitted",
        "amount": 1,
        "combined": true
      },
      {
        "model": "claude-test",
        "amount": 1,
        "combined": false
      },
      {
        "model": "gpt-test",
        "amount": 1,
        "combined": false
      }
    ],
    "input": [
      {
        "model": "gemini-omitted",
        "amount": 3,
        "combined": true
      },
      {
        "model": "gpt-test",
        "amount": 4,
        "combined": false
      }
    ],
    "output": [
      {
        "model": "gemini-omitted",
        "amount": 2,
        "combined": true
      },
      {
        "model": "claude-test",
        "amount": 6,
        "combined": false
      },
      {
        "model": "gpt-test",
        "amount": 3,
        "combined": false
      }
    ]
  }
}
? 0
```
