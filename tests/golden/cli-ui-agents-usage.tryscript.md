---
cwd: ../..
sandbox: false
---
# Golden test for the token speedometer

The visible speedometer keeps polling on its own live clock.
Pausing Model history holds the last observed history time across range changes without
stopping or replacing a meter read.
The one-minute history requests its own range without the live interval parameter.
Replacing a live interval cancels the previous read and keeps polling.
History indexing can finish while held.
Both requests pause polling while hidden and ignore replies after disposal.
Five-second bins preserve empty intervals and count the combined remainder when packet
detail is capped.

```console
$ node tests/dom/agents-usage-session.js
{
  "states": [
    "history paused",
    "7d",
    "5m",
    "history following",
    "live",
    "bar interval 30s",
    "bar interval 10s",
    "history paused",
    "6h",
    "24h",
    "15m",
    "30d"
  ],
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
      "range": "7d",
      "now": 101,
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
      "range": "live",
      "bucket": "10s",
      "cancelled": false
    },
    {
      "folder": "both",
      "range": "6h",
      "now": 109,
      "cancelled": false
    },
    {
      "folder": "both",
      "range": "live",
      "bucket": "10s",
      "cancelled": false
    },
    {
      "folder": "both",
      "range": "6h",
      "now": 109,
      "cancelled": false
    },
    {
      "folder": "both",
      "range": "6h",
      "now": 109,
      "cancelled": false
    },
    {
      "folder": "both",
      "range": "24h",
      "now": 109,
      "cancelled": false
    },
    {
      "folder": "both",
      "range": "24h",
      "now": 109,
      "cancelled": true
    },
    {
      "folder": "both",
      "range": "15m",
      "now": 109,
      "cancelled": false
    },
    {
      "folder": "both",
      "range": "30d",
      "now": 109,
      "cancelled": false
    },
    {
      "folder": "both",
      "range": "30d",
      "now": 109,
      "cancelled": true
    },
    {
      "folder": "both",
      "range": "live",
      "bucket": "10s",
      "cancelled": true
    }
  ],
  "painted": [
    "meter 101",
    "history 15m at 101",
    "meter 107",
    "history 5m at 101",
    "history 5m at 107",
    "history live at 109",
    "meter 114",
    "meter 118",
    "history 6h at 109",
    "meter 119",
    "history 6h at 109",
    "history 24h at 109",
    "history 15m at 109",
    "history 30d at 109"
  ],
  "historyFailures": [
    {
      "message": "The agents data could not be read.",
      "preserveCharts": true
    }
  ],
  "historyLoading": [
    "Reading 7d history…",
    "Reading 5m history…",
    "Reading 1m history…",
    "Reading 6h history…",
    "Reading 24h history…",
    "Reading 15m history…",
    "Reading 30d history…"
  ],
  "window": [
    40,
    100
  ],
  "emptyBins": 12,
  "ceilings": [
    10,
    10,
    40,
    40,
    160,
    160
  ],
  "parts": {
    "responses": [
      {
        "model": "claude-test",
        "amount": 1,
        "combined": false
      },
      {
        "model": "gpt-omitted",
        "amount": 1,
        "combined": true
      },
      {
        "model": "gpt-test",
        "amount": 1,
        "combined": false
      }
    ],
    "input": [
      {
        "model": "gpt-omitted",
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
        "model": "claude-test",
        "amount": 6,
        "combined": false
      },
      {
        "model": "gpt-omitted",
        "amount": 2,
        "combined": true
      },
      {
        "model": "gpt-test",
        "amount": 3,
        "combined": false
      }
    ]
  }
}
```
