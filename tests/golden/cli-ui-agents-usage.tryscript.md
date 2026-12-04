---
cwd: ../..
sandbox: false
---
# Golden test for the token speedometer

Pausing holds the observation time across history range changes.
History indexing continues while the meter is paused, holds while the view is hidden,
and stops on completion, terminal failure or disposal.
A replaced or disposed request cannot paint.
The one-minute history requests its own range without the live interval parameter.
Changing live intervals while paused replaces the meter request at the held time and
leaves polling paused.
Resuming during that read cancels it, so its older reply cannot paint over the live
result. Pausing during an interval change completes the selection at the held time.
History progress names the chosen range.
Five-second bins preserve empty intervals and count the combined remainder when packet
detail is capped.

```console
$ node tests/dom/agents-usage-session.js
{
  "states": [
    "paused",
    "7d",
    "5m",
    "following",
    "live",
    "paused",
    "bar interval 30s",
    "bar interval 10s",
    "bar interval 1m",
    "following",
    "bar interval 30s",
    "paused",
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
      "cancelled": true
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
      "range": "live",
      "bucket": "5s",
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
      "now": 107,
      "cancelled": true
    },
    {
      "folder": "both",
      "range": "live",
      "bucket": "10s",
      "now": 107,
      "cancelled": false
    },
    {
      "folder": "both",
      "range": "live",
      "bucket": "1m",
      "now": 107,
      "cancelled": true
    },
    {
      "folder": "both",
      "range": "live",
      "bucket": "1m",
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
      "bucket": "30s",
      "now": 110,
      "cancelled": false
    },
    {
      "folder": "both",
      "range": "6h",
      "now": 110,
      "cancelled": false
    },
    {
      "folder": "both",
      "range": "6h",
      "now": 110,
      "cancelled": false
    },
    {
      "folder": "both",
      "range": "6h",
      "now": 110,
      "cancelled": false
    },
    {
      "folder": "both",
      "range": "24h",
      "now": 110,
      "cancelled": false
    },
    {
      "folder": "both",
      "range": "24h",
      "now": 110,
      "cancelled": true
    },
    {
      "folder": "both",
      "range": "15m",
      "now": 110,
      "cancelled": false
    },
    {
      "folder": "both",
      "range": "30d",
      "now": 110,
      "cancelled": false
    },
    {
      "folder": "both",
      "range": "30d",
      "now": 110,
      "cancelled": true
    }
  ],
  "painted": [
    "meter 101",
    "history 15m at 101",
    "history 5m at 101",
    "meter 107",
    "history 5m at 107",
    "history live at 107",
    "meter 107",
    "meter 110",
    "meter 110",
    "history 6h at 110",
    "history 6h at 110",
    "history 24h at 110",
    "history 15m at 110",
    "history 30d at 110"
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
