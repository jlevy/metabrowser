---
cwd: ../..
sandbox: false
env:
  TZ: "UTC"
---
# Golden Test: Live Pull-Request Changes

The production page classifies changed visible content after a refresh, using the full
record as its baseline.
Initial content, preview hydration, navigation remounts, identical refreshes, cache
revisions, and freshness ages stay quiet.
A changed title, description, discussion card, review comment, or check identifies its
own region. The shared SDK highlight restarts for another change and ends on its own
animation, explicit clearing, or disposal.
The Pulls viewport session separately covers retained row changes, offscreen arrivals,
focus, and reading position.

```console
$ node tests/dom/github-live-changes-session.js
{
  "steps": [
    {
      "name": "initial",
      "headers": [],
      "description": false,
      "events": [],
      "threads": [],
      "checks": []
    },
    {
      "name": "identical refresh",
      "headers": [],
      "description": false,
      "events": [],
      "threads": [],
      "checks": []
    },
    {
      "name": "cache metadata only",
      "headers": [],
      "description": false,
      "events": [],
      "threads": [],
      "checks": []
    },
    {
      "name": "visible edits and a new comment",
      "headers": [
        "title"
      ],
      "description": true,
      "events": [
        "review/3274109685",
        "review/999999"
      ],
      "threads": [
        "review_comment/2383608906"
      ],
      "checks": []
    },
    {
      "name": "same edit seen again",
      "headers": [],
      "description": false,
      "events": [],
      "threads": [],
      "checks": []
    },
    {
      "name": "first full record after preview",
      "headers": [],
      "description": false,
      "events": [],
      "threads": [],
      "checks": []
    },
    {
      "name": "navigation remount",
      "headers": [],
      "description": false,
      "events": [],
      "threads": [],
      "checks": []
    },
    {
      "name": "one check changed",
      "headers": [],
      "description": false,
      "events": [],
      "threads": [],
      "checks": [
        0
      ]
    },
    {
      "name": "identical checks with duplicate names",
      "headers": [],
      "description": false,
      "events": [],
      "threads": [],
      "checks": []
    },
    {
      "name": "second duplicate check changed",
      "headers": [],
      "description": false,
      "events": [],
      "threads": [],
      "checks": [
        1
      ]
    },
    {
      "name": "duplicate check moves from pending to passed",
      "headers": [],
      "description": false,
      "events": [],
      "threads": [],
      "checks": [
        1
      ]
    },
    {
      "name": "first checks listing",
      "headers": [],
      "description": false,
      "events": [],
      "threads": [],
      "checks": []
    }
  ],
  "lifecycle": "restart, own animation end, hidden consumption, clear and disposal passed"
}
? 0
```

<!-- This document follows common-doc-guidelines.md.
See github.com/jlevy/practical-prose and review guidelines before editing.
-->
