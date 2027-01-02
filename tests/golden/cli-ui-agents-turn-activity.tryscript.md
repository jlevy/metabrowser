---
cwd: ../..
sandbox: false
env:
  TZ: "UTC"
---
# Golden test: Codex turn-activity panel state machine

Pins the production browser module (`turn-activity.js#mountTurnActivity`) without a
browser: shape-only loading progress, indexing poll, aborting stale requests on range
switch, peak/mean bar rendering, unavailable fallback, and disposal.

```console
$ node tests/dom/agents-turn-activity-session.js
{
  "drawn": "Peak 5 · Recorded turns in flight",
  "labels": [
    "Jan 1 12:00 AM – Jan 1 12:05 AM, Peak 5, Mean 4.0"
  ],
  "requests": [
    {
      "folder": "both",
      "range": "15m",
      "cancelled": false
    },
    {
      "folder": "both",
      "range": "15m",
      "cancelled": true
    },
    {
      "folder": "both",
      "range": "6h",
      "now": 107,
      "cancelled": false
    },
    {
      "folder": "both",
      "range": "7d",
      "now": 111,
      "cancelled": true
    }
  ]
}
? 0
```
