---
cwd: ../..
sandbox: false
---
# Golden test for the token speedometer

Pausing holds the observation time across history range changes.
A replaced or disposed request cannot paint.
The minute timeline shares the meter’s request, including when the selected range
returns to one minute.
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
    "30d"
  ],
  "requests": [
    {
      "folder": "both",
      "range": "live",
      "cancelled": false
    },
    {
      "folder": "both",
      "range": "15m",
      "now": 101,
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
      "range": "live",
      "cancelled": false
    },
    {
      "folder": "both",
      "range": "5m",
      "now": 107,
      "cancelled": false
    },
    {
      "folder": "both",
      "range": "30d",
      "now": 107,
      "cancelled": true
    }
  ],
  "painted": [
    "meter 101",
    "history 15m at 101",
    "history 5m at 101",
    "meter 107",
    "history 5m at 107",
    "history live at 107"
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
      1,
      1,
      1
    ],
    "input": [
      4,
      3
    ],
    "output": [
      3,
      6,
      2
    ]
  }
}
? 0
```
