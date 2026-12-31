---
sandbox: false
cwd: ../..
---
# Golden test: PR Commits tab and single-commit view

Exercises the production `builtin_plugins/github/pull-commits-view.js` module directly
in Node: day-grouped commit rows, inline body and trailer disclosure, head check status
pill, prefix commit hash resolution, single-commit `Prev`/`Next` navigation, diff plugin
mount against `GET /api/plugin/github/pull-commit-comparison`, clean diff disposal on
navigation, and automatic `POST /api/plugin/github/pull-commits-refresh` on absent
state.

The second part tells what the view does when a request of its own is refused, answered
with an error, never answered, or answered with a body that never ends, against a
recorded server on a recorded clock.

## Test: Browser UI: PR Commits Tab and Single-Commit View

```console
$ node tests/dom/github-pull-commits-session.js
{
  "dayHeadings": [
    "Commits · 1d ago · Dec 23, 2026",
    "Commits · 1d ago · Dec 24, 2026"
  ],
  "rowCount": 3,
  "checksPills": [
    "9/10"
  ],
  "requests": [
    "GET /api/plugin/github/pull-commits?number=7"
  ],
  "routeNav": [
    "commit:3333333",
    "list"
  ],
  "diffEvents": [
    "assets:diff",
    "mount:/api/plugin/github/pull-commit-comparison?number=7&revision=2222222333333344444445555555666666677777",
    "dispose:2222222",
    "assets:diff",
    "mount:/api/plugin/github/pull-commit-comparison?number=7&revision=3333333444444455555556666666777777788888",
    "dispose:3333333"
  ],
  "detail2": {
    "index": 1,
    "prev": "1111111",
    "next": "3333333"
  },
  "detail3": {
    "index": 2,
    "prev": "2222222",
    "next": null
  },
  "absentRequests": [
    "GET /api/plugin/github/pull-commits?number=99",
    "POST /api/plugin/github/pull-commits-refresh"
  ]
}
? 0
```

## Test: Browser UI: A Request That Brings No Answer

Each scene is what the server was asked since the scene before, at the second it was
asked or given up, or, for a long wait, when each read and each ask was sent; then what
the view shows, leaving out what it does not.

A read with no answer is said, with Retry, and made again ever less often until one is
answered. GitHub is asked for the list only once a read has said it is not saved, and an
ask that failed is made again only by the reader.
A job is read until it ends, however long it runs, while somebody looks at the page.

```console
$ node tests/dom/github-pull-commits-session.js unanswered
{
  "the first read brings no answer": [
    {
      "fault": "refused",
      "opened": {
        "asked": [
          "  0 s read -> refused",
          "0.7 s read -> refused"
        ],
        "says": "Could not load pull request commits.",
        "button": "Retry"
      },
      "while_it_cannot": {
        "reads_at_s": "3.5 14.7 44.7 74.7 104.7 134.7 164.7 194.7 224.7 254.7 284.7",
        "asks_at_s": "",
        "says": "Could not load pull request commits.",
        "button": "Retry"
      },
      "at_last": {
        "reads_at_s": "314.7",
        "asks_at_s": "",
        "rows": 3
      }
    },
    {
      "fault": "answered 500",
      "opened": {
        "asked": [
          "  0 s read -> answered 500",
          "0.7 s read -> answered 500"
        ],
        "says": "Could not load pull request commits.",
        "button": "Retry"
      },
      "while_it_cannot": {
        "reads_at_s": "3.5 14.7 44.7 74.7 104.7 134.7 164.7 194.7 224.7 254.7 284.7",
        "asks_at_s": "",
        "says": "Could not load pull request commits.",
        "button": "Retry"
      },
      "at_last": {
        "reads_at_s": "314.7",
        "asks_at_s": "",
        "rows": 3
      }
    },
    {
      "fault": "answered plugin_error",
      "opened": {
        "asked": [
          "  0 s read -> answered plugin_error",
          "0.7 s read -> answered plugin_error"
        ],
        "says": "Could not load pull request commits.",
        "button": "Retry"
      },
      "while_it_cannot": {
        "reads_at_s": "3.5 14.7 44.7 74.7 104.7 134.7 164.7 194.7 224.7 254.7 284.7",
        "asks_at_s": "",
        "says": "Could not load pull request commits.",
        "button": "Retry"
      },
      "at_last": {
        "reads_at_s": "314.7",
        "asks_at_s": "",
        "rows": 3
      }
    },
    {
      "fault": "never answered",
      "opened": {
        "asked": [
          "  0 s read -> never answered",
          " 60 s given up: read",
          "60.7 s read -> never answered"
        ],
        "says": "Could not load pull request commits.",
        "button": "Retry"
      },
      "while_it_cannot": {
        "reads_at_s": "123.5 194.7 284.7",
        "asks_at_s": "",
        "says": "Could not load pull request commits.",
        "button": "Retry"
      },
      "at_last": {
        "reads_at_s": "374.7",
        "asks_at_s": "",
        "rows": 3
      }
    },
    {
      "fault": "never finished",
      "opened": {
        "asked": [
          "  0 s read -> never finished",
          " 60 s given up: read",
          "60.7 s read -> never finished"
        ],
        "says": "Could not load pull request commits.",
        "button": "Retry"
      },
      "while_it_cannot": {
        "reads_at_s": "123.5 194.7 284.7",
        "asks_at_s": "",
        "says": "Could not load pull request commits.",
        "button": "Retry"
      },
      "at_last": {
        "reads_at_s": "374.7",
        "asks_at_s": "",
        "rows": 3
      }
    }
  ],
  "Retry is pressed after a read": {
    "failed": {
      "asked": [
        "  0 s read -> never answered",
        " 60 s given up: read"
      ],
      "says": "Could not load pull request commits.",
      "button": "Retry"
    },
    "pressed": {
      "asked": [
        " 60 s read -> never answered"
      ],
      "progress": "Reading commits"
    },
    "waited_for": {
      "asked": [
        "120 s given up: read"
      ],
      "says": "Could not load pull request commits.",
      "button": "Retry"
    },
    "answered": {
      "asked": [
        "120 s read -> current"
      ],
      "rows": 3
    }
  },
  "a commit's page is opened": {
    "opened": {
      "asked": [
        "  0 s read -> refused"
      ],
      "says": "Could not load pull request commits.",
      "button": "Retry"
    },
    "pressed": {
      "asked": [
        "  0 s read -> current"
      ],
      "commit": "fix: tighten commit range admission"
    }
  },
  "the ask brings no answer": [
    {
      "fault": "refused",
      "asking": {
        "asked": [
          "  0 s read -> absent",
          "  0 s ask by itself -> refused"
        ],
        "says": "Could not start refreshing commits; try again.",
        "button": "Retry"
      },
      "failed": {
        "asked": [],
        "says": "Could not start refreshing commits; try again.",
        "button": "Retry"
      },
      "five_minutes": {
        "reads_at_s": "",
        "asks_at_s": "",
        "says": "Could not start refreshing commits; try again.",
        "button": "Retry"
      },
      "pressed": {
        "asked": [
          "301 s ask, as the reader -> started",
          "301.35 s read -> pending",
          "302.05 s read -> 304",
          "303.45 s read -> current"
        ],
        "rows": 3
      }
    },
    {
      "fault": "answered 500",
      "asking": {
        "asked": [
          "  0 s read -> absent",
          "  0 s ask by itself -> answered 500"
        ],
        "says": "Could not start refreshing commits; try again.",
        "button": "Retry"
      },
      "failed": {
        "asked": [],
        "says": "Could not start refreshing commits; try again.",
        "button": "Retry"
      },
      "five_minutes": {
        "reads_at_s": "",
        "asks_at_s": "",
        "says": "Could not start refreshing commits; try again.",
        "button": "Retry"
      },
      "pressed": {
        "asked": [
          "301 s ask, as the reader -> started",
          "301.35 s read -> pending",
          "302.05 s read -> 304",
          "303.45 s read -> current"
        ],
        "rows": 3
      }
    },
    {
      "fault": "answered plugin_error",
      "asking": {
        "asked": [
          "  0 s read -> absent",
          "  0 s ask by itself -> answered plugin_error"
        ],
        "says": "Could not start refreshing commits; try again.",
        "button": "Retry"
      },
      "failed": {
        "asked": [],
        "says": "Could not start refreshing commits; try again.",
        "button": "Retry"
      },
      "five_minutes": {
        "reads_at_s": "",
        "asks_at_s": "",
        "says": "Could not start refreshing commits; try again.",
        "button": "Retry"
      },
      "pressed": {
        "asked": [
          "301 s ask, as the reader -> started",
          "301.35 s read -> pending",
          "302.05 s read -> 304",
          "303.45 s read -> current"
        ],
        "rows": 3
      }
    },
    {
      "fault": "never answered",
      "asking": {
        "asked": [
          "  0 s read -> absent",
          "  0 s ask by itself -> never answered"
        ],
        "progress": "Reading commits"
      },
      "failed": {
        "asked": [
          " 60 s given up: ask by itself"
        ],
        "says": "Could not start refreshing commits; try again.",
        "button": "Retry"
      },
      "five_minutes": {
        "reads_at_s": "",
        "asks_at_s": "",
        "says": "Could not start refreshing commits; try again.",
        "button": "Retry"
      },
      "pressed": {
        "asked": [
          "361 s ask, as the reader -> started",
          "361.35 s read -> pending",
          "362.05 s read -> 304",
          "363.45 s read -> current"
        ],
        "rows": 3
      }
    },
    {
      "fault": "never finished",
      "asking": {
        "asked": [
          "  0 s read -> absent",
          "  0 s ask by itself -> never finished"
        ],
        "progress": "Reading commits"
      },
      "failed": {
        "asked": [
          " 60 s given up: ask by itself"
        ],
        "says": "Could not start refreshing commits; try again.",
        "button": "Retry"
      },
      "five_minutes": {
        "reads_at_s": "",
        "asks_at_s": "",
        "says": "Could not start refreshing commits; try again.",
        "button": "Retry"
      },
      "pressed": {
        "asked": [
          "361 s ask, as the reader -> started",
          "361.35 s read -> pending",
          "362.05 s read -> 304",
          "363.45 s read -> current"
        ],
        "rows": 3
      }
    }
  ],
  "the ask for a newer list is refused": {
    "failed": {
      "asked": [
        "  0 s read -> stale",
        "  0 s ask by itself -> refused"
      ],
      "says": "Could not start refreshing commits; try again.",
      "button": "Retry",
      "rows": 3
    }
  },
  "the job's reads bring no answer": [
    {
      "fault": "refused",
      "while_it_cannot": {
        "reads_at_s": "0 0.35 1.75 7.35 23.35 53.35 83.35 113.35 143.35 173.35 203.35 233.35 263.35 293.35",
        "asks_at_s": "0",
        "says": "Could not load pull request commits.",
        "button": "Retry"
      },
      "at_last": {
        "reads_at_s": "323.35",
        "asks_at_s": "",
        "rows": 3
      }
    },
    {
      "fault": "answered 500",
      "while_it_cannot": {
        "reads_at_s": "0 0.35 1.75 7.35 23.35 53.35 83.35 113.35 143.35 173.35 203.35 233.35 263.35 293.35",
        "asks_at_s": "0",
        "says": "Could not load pull request commits.",
        "button": "Retry"
      },
      "at_last": {
        "reads_at_s": "323.35",
        "asks_at_s": "",
        "rows": 3
      }
    },
    {
      "fault": "answered plugin_error",
      "while_it_cannot": {
        "reads_at_s": "0 0.35 1.75 7.35 23.35 53.35 83.35 113.35 143.35 173.35 203.35 233.35 263.35 293.35",
        "asks_at_s": "0",
        "says": "Could not load pull request commits.",
        "button": "Retry"
      },
      "at_last": {
        "reads_at_s": "323.35",
        "asks_at_s": "",
        "rows": 3
      }
    },
    {
      "fault": "never answered",
      "while_it_cannot": {
        "reads_at_s": "0 0.35 61.75 127.35 203.35 293.35",
        "asks_at_s": "0",
        "says": "Could not load pull request commits.",
        "button": "Retry"
      },
      "at_last": {
        "reads_at_s": "383.35",
        "asks_at_s": "",
        "rows": 3
      }
    },
    {
      "fault": "never finished",
      "while_it_cannot": {
        "reads_at_s": "0 0.35 61.75 127.35 203.35 293.35",
        "asks_at_s": "0",
        "says": "Could not load pull request commits.",
        "button": "Retry"
      },
      "at_last": {
        "reads_at_s": "383.35",
        "asks_at_s": "",
        "rows": 3
      }
    }
  ],
  "a job runs for five minutes": {
    "while_it_runs": {
      "reads_at_s": "0 0.35 1.05 2.45 4.45 6.45 8.45 10.45 12.45 14.45 16.45 18.45 20.45 22.45 24.45 26.45 28.45 30.45 32.45 34.45 36.45 38.45 40.45 42.45 44.45 46.45 48.45 50.45 52.45 54.45 56.45 58.45 60.45 62.45 64.45 66.45 68.45 70.45 72.45 74.45 76.45 106.45 136.45 166.45 196.45 226.45 256.45 286.45",
      "asks_at_s": "0",
      "progress": "Reading commits"
    },
    "at_last": {
      "reads_at_s": "316.45",
      "asks_at_s": "",
      "rows": 3
    }
  },
  "the page is hidden while a job runs": [
    {
      "its_read": "waits for its time",
      "shown_at_once": {
        "asked": [
          "  0 s read -> pending"
        ],
        "progress": "Reading commits"
      },
      "hidden": {
        "asked": [],
        "progress": "Reading commits"
      },
      "shown": {
        "asked": [
          "600 s read -> current"
        ],
        "rows": 3
      }
    },
    {
      "its_read": "is on its way",
      "shown_at_once": {
        "asked": [],
        "progress": "Reading commits"
      },
      "hidden": {
        "asked": [
          "60.35 s given up: read"
        ],
        "says": "Could not load pull request commits.",
        "button": "Retry"
      },
      "shown": {
        "asked": [
          "601 s read -> current"
        ],
        "rows": 3
      }
    }
  ],
  "nothing is awaited": {
    "opened": {
      "asked": [
        "  0 s read -> current"
      ],
      "rows": 3
    },
    "ten_minutes": {
      "asked": [],
      "rows": 3
    }
  }
}
? 0
```

<!-- This document follows common-doc-guidelines.md.
See github.com/jlevy/practical-prose and review guidelines before editing.
-->
