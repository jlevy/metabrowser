---
sandbox: true
env:
  TZ: "UTC"
  LANG: "en_US.UTF-8"
---
# Golden Test for Active Codex Sessions

The real panel polls pending history, discards a superseded result, and freezes the
reference time when live updates are off.

```console
$ node "$TRYSCRIPT_TEST_DIR/../dom/agents-turn-activity-session.js"
{
  "firstStatus": "Reading recorded turn activity…",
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
