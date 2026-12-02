---
cwd: ../..
sandbox: false
env:
  TZ: "UTC"
---
# Golden Test: GitHub Metadata Request Ownership

The production PR Files, stack page, row-readiness, and catalog controllers run over
stalled transports. Expiring a metadata request releases its wait and queue; Retry
repeats the failed operation while previously drawn files remain visible.
Closing a view cancels its reads but leaves sent admissions to their acknowledgement
deadline. A readiness lane waiting behind a real comparison owns no row claims and
rechecks demand before reading.
The comparison itself keeps its original owner and may take longer than metadata.
The catalogs retain their rows and membership while a lost acknowledgement releases
Refresh or resumes polling.
A stalled stacks read-ahead releases a waiting visible reader.

The allowance is `VISIBLE_METADATA_TIMEOUT_MS` in
`builtin_plugins/github/operational-requests.js`. This session expires its signal
directly, so it asserts ownership and settlement without depending on wall-clock
scheduling.

```console
$ node tests/dom/github-operational-requests-session.js
[
  {
    "story": "bounded wait settles uncooperative transport",
    "owner": "alive",
    "lateReply": "ignored",
    "cancelledAsk": "not sent"
  },
  {
    "story": "PR Files read times out, Retry reads immediately",
    "loading": false,
    "methods": [
      "GET",
      "GET"
    ],
    "rows": 4
  },
  {
    "story": "failed refresh read retains the drawn files",
    "rows": 4,
    "action": "retry"
  },
  {
    "story": "PR Files acknowledgement settles and Retry sends the failed operation",
    "methods": [
      "GET",
      "POST",
      "POST"
    ],
    "expired": true
  },
  {
    "story": "disposed readiness waiter releases ownership without cancelling comparison",
    "comparison": "completed",
    "reads": [
      [
        8
      ]
    ],
    "claimed": false
  },
  {
    "story": "readiness timeout releases the serial lane",
    "reads": [
      [
        10
      ],
      [
        11
      ]
    ],
    "running": null
  },
  {
    "story": "stack page read expires and queued intent runs",
    "first": "read failed",
    "next": "current"
  },
  {
    "story": "disposing stack page releases its metadata read",
    "timers": 0,
    "read": "cancelled"
  },
  {
    "story": "stack page acknowledgement expires independently of page disposal",
    "attempts": 4,
    "next": "existing admission backoff",
    "sentWork": "not cancelled by page"
  },
  {
    "story": "Pulls catalog recovers its read and Refresh owners",
    "methods": [
      "GET",
      "GET",
      "GET",
      "POST",
      "POST"
    ],
    "rowsKept": true
  },
  {
    "story": "stacks catalog releases ahead-read and acknowledgement latches",
    "methods": [
      "GET",
      "GET",
      "GET",
      "POST",
      "GET"
    ],
    "membershipKept": true,
    "expired": true
  }
]
? 0
```

<!-- This document follows common-doc-guidelines.md.
See github.com/jlevy/practical-prose and review guidelines before editing.
-->
