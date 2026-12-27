---
cwd: ../..
sandbox: false
---
# Golden Test: An Issue’s Page When a Refresh Fails

What an issue’s page asks for by itself once a refresh of the issue has failed, or an
ask of its own has brought no answer, how it reads when a read has not, and when it asks
again for the issue’s events when they did not come.
The production controller (`createIssueController` in
`builtin_plugins/github/issue-page.js`) sends its production requests (`issueRequest`)
to a recorded server on a recorded clock, which is also the clock of each request’s
deadline.
A scene gives each request since the scene before, at the second it was sent or
given up, or, for a long wait, how many reads there were and the second of each ask, and
then what the page’s model says.

An issue the page could not refresh is asked for again once a freshness window has
passed since its last ask and since the last attempt that failed (`nextAskAt` in
`builtin_plugins/github/automatic-asks.js`), on the first read answered after that.
A rate limit is waited out, a failure that asking again would not mend is asked about
once, and a server that answers no read is asked nothing.
An issue that is not saved keeps its Fetch once an attempt has failed, and is asked for
again only while no ask has led to one.

```console
$ node tests/dom/github-issue-unanswered-session.js
{
  "GitHub cannot be reached for five minutes": [
    {
      "the_issue": "was changed",
      "first": {
        "asked": [
          "  0 s read -> stale",
          "0.5 s ask by itself -> started",
          "1.5 s read -> stale"
        ],
        "state": "stale",
        "issue": "Issue, edition 1",
        "says": "Could not reach GitHub.",
        "can_refresh": true,
        "offers": "refresh"
      },
      "while_it_cannot": {
        "reads": 13,
        "asks_at_s": "62 123.5 185 246.5",
        "state": "stale",
        "issue": "Issue, edition 1",
        "says": "Could not reach GitHub.",
        "can_refresh": true,
        "offers": "refresh"
      },
      "at_last": {
        "reads": 4,
        "asks_at_s": "308 369.5",
        "state": "current",
        "issue": "Issue, edition 2",
        "can_refresh": true
      }
    },
    {
      "the_issue": "is old",
      "first": {
        "asked": [
          "  0 s read -> stale",
          "0.5 s ask by itself -> not due"
        ],
        "state": "stale",
        "issue": "Issue, edition 1",
        "can_refresh": true
      },
      "while_it_cannot": {
        "reads": 9,
        "asks_at_s": "61 121.5 182 242.5",
        "state": "stale",
        "issue": "Issue, edition 1",
        "can_refresh": true
      },
      "at_last": {
        "reads": 4,
        "asks_at_s": "303 393.5",
        "state": "current",
        "issue": "Issue, edition 1",
        "can_refresh": true
      }
    }
  ],
  "the ask brings no answer for five minutes": [
    {
      "fault": "refused",
      "first": {
        "asked": [
          "  0 s read -> stale",
          "0.5 s ask by itself -> refused"
        ],
        "state": "stale",
        "issue": "Issue, edition 1",
        "says": "Could not start issue refresh.",
        "can_refresh": true,
        "offers": "refresh"
      },
      "while_it_cannot": {
        "reads": 9,
        "asks_at_s": "61 121.5 182 242.5",
        "state": "stale",
        "issue": "Issue, edition 1",
        "can_refresh": true
      },
      "at_last": {
        "reads": 5,
        "asks_at_s": "303 364.5",
        "state": "current",
        "issue": "Issue, edition 2",
        "can_refresh": true
      }
    },
    {
      "fault": "answered 500",
      "first": {
        "asked": [
          "  0 s read -> stale",
          "0.5 s ask by itself -> answered 500"
        ],
        "state": "stale",
        "issue": "Issue, edition 1",
        "says": "The refresh could not be started.",
        "can_refresh": true,
        "offers": "refresh"
      },
      "while_it_cannot": {
        "reads": 9,
        "asks_at_s": "61 121.5 182 242.5",
        "state": "stale",
        "issue": "Issue, edition 1",
        "can_refresh": true
      },
      "at_last": {
        "reads": 5,
        "asks_at_s": "303 364.5",
        "state": "current",
        "issue": "Issue, edition 2",
        "can_refresh": true
      }
    },
    {
      "fault": "answered plugin_error",
      "first": {
        "asked": [
          "  0 s read -> stale",
          "0.5 s ask by itself -> answered plugin_error"
        ],
        "state": "stale",
        "issue": "Issue, edition 1",
        "says": "The refresh could not be started.",
        "can_refresh": true,
        "offers": "refresh"
      },
      "while_it_cannot": {
        "reads": 9,
        "asks_at_s": "61 121.5 182 242.5",
        "state": "stale",
        "issue": "Issue, edition 1",
        "can_refresh": true
      },
      "at_last": {
        "reads": 5,
        "asks_at_s": "303 364.5",
        "state": "current",
        "issue": "Issue, edition 2",
        "can_refresh": true
      }
    },
    {
      "fault": "never answered",
      "first": {
        "asked": [
          "  0 s read -> stale",
          "0.5 s ask by itself -> never answered",
          "30.5 s given up: ask by itself"
        ],
        "state": "stale",
        "issue": "Issue, edition 1",
        "says": "Could not start issue refresh.",
        "can_refresh": true,
        "offers": "refresh"
      },
      "while_it_cannot": {
        "reads": 4,
        "asks_at_s": "61 121.5 182 242.5",
        "state": "stale",
        "issue": "Issue, edition 1",
        "says": "Could not start issue refresh.",
        "can_refresh": true,
        "offers": "refresh"
      },
      "at_last": {
        "reads": 5,
        "asks_at_s": "303 364.5",
        "state": "current",
        "issue": "Issue, edition 2",
        "can_refresh": true
      }
    }
  ],
  "nothing is answered for five minutes": [
    {
      "fault": "refused",
      "while_it_cannot": {
        "reads": 10,
        "asks_at_s": "0.5",
        "state": "stale",
        "issue": "Issue, edition 1",
        "says": "Could not load this issue from the server.",
        "can_refresh": true,
        "offers": "read"
      },
      "at_last": {
        "reads": 5,
        "asks_at_s": "301 362.5",
        "state": "current",
        "issue": "Issue, edition 2",
        "can_refresh": true
      }
    },
    {
      "fault": "answered 500",
      "while_it_cannot": {
        "reads": 10,
        "asks_at_s": "0.5",
        "state": "stale",
        "issue": "Issue, edition 1",
        "says": "This issue could not be loaded.",
        "can_refresh": true,
        "offers": "read"
      },
      "at_last": {
        "reads": 5,
        "asks_at_s": "301 362.5",
        "state": "current",
        "issue": "Issue, edition 2",
        "can_refresh": true
      }
    },
    {
      "fault": "answered plugin_error",
      "while_it_cannot": {
        "reads": 10,
        "asks_at_s": "0.5",
        "state": "stale",
        "issue": "Issue, edition 1",
        "says": "This issue could not be loaded.",
        "can_refresh": true,
        "offers": "read"
      },
      "at_last": {
        "reads": 5,
        "asks_at_s": "301 362.5",
        "state": "current",
        "issue": "Issue, edition 2",
        "can_refresh": true
      }
    },
    {
      "fault": "never answered",
      "while_it_cannot": {
        "reads": 5,
        "asks_at_s": "0.5",
        "state": "stale",
        "issue": "Issue, edition 1",
        "says": "Could not load this issue from the server.",
        "can_refresh": true,
        "offers": "read"
      },
      "at_last": {
        "reads": 5,
        "asks_at_s": "301 362.5",
        "state": "current",
        "issue": "Issue, edition 2",
        "can_refresh": true
      }
    },
    {
      "fault": "never finished",
      "while_it_cannot": {
        "reads": 5,
        "asks_at_s": "0.5",
        "state": "stale",
        "issue": "Issue, edition 1",
        "says": "Could not load this issue from the server.",
        "can_refresh": true,
        "offers": "read"
      },
      "at_last": {
        "reads": 5,
        "asks_at_s": "301 362.5",
        "state": "current",
        "issue": "Issue, edition 2",
        "can_refresh": true
      }
    }
  ],
  "asking again would not mend what failed": [
    {
      "outcome": "gh_missing",
      "ten_minutes": {
        "reads": 21,
        "asks_at_s": "0.5",
        "state": "stale",
        "issue": "Issue, edition 1",
        "says": "GitHub CLI is not installed.",
        "can_refresh": true,
        "offers": "refresh"
      },
      "refreshed": {
        "reads": 1,
        "asks_at_s": "600",
        "state": "current",
        "issue": "Issue, edition 2",
        "can_refresh": true
      }
    },
    {
      "outcome": "gh_too_old",
      "ten_minutes": {
        "reads": 21,
        "asks_at_s": "0.5",
        "state": "stale",
        "issue": "Issue, edition 1",
        "says": "GitHub CLI needs an update.",
        "can_refresh": true,
        "offers": "refresh"
      },
      "refreshed": {
        "reads": 1,
        "asks_at_s": "600",
        "state": "current",
        "issue": "Issue, edition 2",
        "can_refresh": true
      }
    },
    {
      "outcome": "not_logged_in",
      "ten_minutes": {
        "reads": 21,
        "asks_at_s": "0.5",
        "state": "stale",
        "issue": "Issue, edition 1",
        "says": "Run gh auth login --hostname github.com to sign in to GitHub.",
        "can_refresh": true,
        "offers": "refresh"
      },
      "refreshed": {
        "reads": 1,
        "asks_at_s": "600",
        "state": "current",
        "issue": "Issue, edition 2",
        "can_refresh": true
      }
    },
    {
      "outcome": "not_found_or_private",
      "ten_minutes": {
        "reads": 21,
        "asks_at_s": "0.5",
        "state": "stale",
        "issue": "Issue, edition 1",
        "says": "GitHub could not find this issue, or this account cannot read it.",
        "can_refresh": true,
        "offers": "refresh"
      },
      "refreshed": {
        "reads": 1,
        "asks_at_s": "600",
        "state": "current",
        "issue": "Issue, edition 2",
        "can_refresh": true
      }
    },
    {
      "outcome": "cache_unwritable",
      "ten_minutes": {
        "reads": 21,
        "asks_at_s": "0.5",
        "state": "stale",
        "issue": "Issue, edition 1",
        "says": "Could not save the GitHub update.",
        "can_refresh": true,
        "offers": "refresh"
      },
      "refreshed": {
        "reads": 1,
        "asks_at_s": "600",
        "state": "current",
        "issue": "Issue, edition 2",
        "can_refresh": true
      }
    }
  ],
  "it opens after nobody was signed in": {
    "opened": {
      "asked": [
        "  0 s read -> stale",
        "0.5 s ask by itself -> started",
        "1.5 s read -> current"
      ],
      "state": "current",
      "issue": "Issue, edition 2",
      "can_refresh": true
    }
  },
  "GitHub limits the rate for ten minutes": {
    "until_it_lifts": {
      "reads": 21,
      "asks_at_s": "0.5",
      "state": "stale",
      "issue": "Issue, edition 1",
      "says": "GitHub rate limit reached.",
      "can_refresh": false
    },
    "at_last": {
      "reads": 5,
      "asks_at_s": "602 663.5",
      "state": "current",
      "issue": "Issue, edition 2",
      "can_refresh": true
    }
  },
  "the reader's own Refresh fails later than the page's ask": {
    "after_it": {
      "reads": 13,
      "asks_at_s": "50 111.5 173 234.5 296",
      "state": "stale",
      "issue": "Issue, edition 1",
      "says": "Could not reach GitHub.",
      "can_refresh": true,
      "offers": "refresh"
    }
  },
  "an issue that is not saved": [
    {
      "its_first_fetch": "fails",
      "while_it_cannot": {
        "reads": 11,
        "asks_at_s": "0",
        "state": "absent",
        "says": "Could not reach GitHub.",
        "can_refresh": true,
        "offers": "refresh"
      },
      "once_it_can": {
        "reads": 4,
        "asks_at_s": "",
        "state": "absent",
        "says": "Could not reach GitHub.",
        "can_refresh": true,
        "offers": "refresh"
      }
    },
    {
      "its_first_fetch": "is asked for, and the ask is refused",
      "while_it_cannot": {
        "reads": 11,
        "asks_at_s": "0 60 120 180 240 300",
        "state": "absent",
        "says": "Could not start issue refresh.",
        "can_refresh": true,
        "offers": "refresh"
      },
      "once_it_can": {
        "reads": 4,
        "asks_at_s": "360",
        "state": "current",
        "issue": "Issue, edition 2",
        "can_refresh": true
      }
    },
    {
      "its_first_fetch": "is asked for, and the ask is answered 500",
      "while_it_cannot": {
        "reads": 11,
        "asks_at_s": "0 60 120 180 240 300",
        "state": "absent",
        "says": "The refresh could not be started.",
        "can_refresh": true,
        "offers": "refresh"
      },
      "once_it_can": {
        "reads": 4,
        "asks_at_s": "360",
        "state": "current",
        "issue": "Issue, edition 2",
        "can_refresh": true
      }
    },
    {
      "its_first_fetch": "is asked for, and the ask is answered plugin_error",
      "while_it_cannot": {
        "reads": 11,
        "asks_at_s": "0 60 120 180 240 300",
        "state": "absent",
        "says": "The refresh could not be started.",
        "can_refresh": true,
        "offers": "refresh"
      },
      "once_it_can": {
        "reads": 4,
        "asks_at_s": "360",
        "state": "current",
        "issue": "Issue, edition 2",
        "can_refresh": true
      }
    },
    {
      "its_first_fetch": "is asked for, and the ask is never answered",
      "while_it_cannot": {
        "reads": 6,
        "asks_at_s": "0 60 120 180 240 300",
        "state": "absent",
        "refreshing": true,
        "can_refresh": false
      },
      "once_it_can": {
        "reads": 3,
        "asks_at_s": "360",
        "state": "current",
        "issue": "Issue, edition 2",
        "can_refresh": true
      }
    }
  ],
  "nothing is asked": [
    {
      "while": "the page is hidden",
      "ten_minutes": {
        "reads": 0,
        "asks_at_s": "",
        "state": "stale",
        "issue": "Issue, edition 1",
        "says": "Could not reach GitHub.",
        "can_refresh": true,
        "offers": "refresh"
      },
      "back": {
        "asked": [
          "605 s read -> 304",
          "605.5 s ask by itself -> started",
          "606.5 s read -> current"
        ],
        "state": "current",
        "issue": "Issue, edition 2",
        "can_refresh": true
      }
    },
    {
      "while": "the browser is offline",
      "ten_minutes": {
        "reads": 20,
        "asks_at_s": "",
        "state": "stale",
        "issue": "Issue, edition 1",
        "says": "Could not reach GitHub.",
        "can_refresh": false
      },
      "back": {
        "asked": [
          "605 s read -> 304",
          "605.5 s ask by itself -> started",
          "606.5 s read -> current"
        ],
        "state": "current",
        "issue": "Issue, edition 2",
        "can_refresh": true
      }
    }
  ],
  "it changes again soon after the page's ask": {
    "first": {
      "asked": [
        "  0 s read -> stale",
        "0.5 s ask by itself -> started",
        "1.5 s read -> current"
      ],
      "state": "current",
      "issue": "Issue, edition 2",
      "can_refresh": true
    },
    "again": {
      "asked": [
        "31.5 s read -> stale",
        " 32 s ask by itself -> started",
        " 33 s read -> current"
      ],
      "state": "current",
      "issue": "Issue, edition 3",
      "can_refresh": true
    }
  },
  "a read is on its way when the reader presses Refresh": {
    "pressed": {
      "asked": [
        " 31 s given up: read",
        " 31 s ask, as the reader -> started"
      ],
      "state": "stale",
      "issue": "Issue, edition 1",
      "refreshing": true,
      "can_refresh": false
    },
    "at_last": {
      "asked": [
        " 32 s read -> current"
      ],
      "state": "current",
      "issue": "Issue, edition 2",
      "can_refresh": true
    }
  },
  "a manual Refresh fails before any automatic ask": [
    {
      "outcome": "not_logged_in",
      "after_refresh": {
        "reads": 20,
        "asks_at_s": "0",
        "state": "stale",
        "issue": "Issue, edition 1",
        "says": "Run gh auth login --hostname github.com to sign in to GitHub.",
        "can_refresh": true,
        "offers": "refresh"
      }
    },
    {
      "outcome": "network_error",
      "after_refresh": {
        "reads": 1,
        "asks_at_s": "0",
        "state": "stale",
        "issue": "Issue, edition 1",
        "says": "Could not reach GitHub.",
        "can_refresh": true,
        "offers": "refresh"
      }
    }
  ],
  "connectivity recovers soon after network_error": [
    {
      "the_issue": "is stale",
      "failed": {
        "asked": [
          "  0 s read -> stale",
          "0.5 s ask by itself -> started",
          "1.5 s read -> stale"
        ],
        "state": "stale",
        "issue": "Issue, edition 1",
        "says": "Could not reach GitHub.",
        "can_refresh": true,
        "offers": "refresh"
      },
      "recovered": {
        "asked": [
          " 10 s read -> 304",
          "10.5 s ask by itself -> started",
          "11.5 s read -> current"
        ],
        "state": "current",
        "issue": "Issue, edition 2",
        "can_refresh": true
      }
    },
    {
      "the_issue": "is absent",
      "failed": {
        "asked": [
          "  0 s read -> absent",
          "  0 s ask, as the reader -> started",
          "  1 s read -> absent"
        ],
        "state": "absent",
        "says": "Could not reach GitHub.",
        "can_refresh": true,
        "offers": "refresh"
      },
      "recovered": {
        "asked": [
          " 10 s read -> 304",
          " 10 s ask, as the reader -> started",
          " 11 s read -> current"
        ],
        "state": "current",
        "issue": "Issue, edition 2",
        "can_refresh": true
      }
    }
  ],
  "ten minutes with nothing wrong": {
    "ten_minutes": {
      "reads": 20,
      "asks_at_s": "0.5 91 181.5 272 362.5 453 543.5",
      "state": "current",
      "issue": "Issue, edition 1",
      "can_refresh": true
    }
  }
}
? 0
```

## How Often It Reads Again

A read that brings no answer is followed by another, each wait twice the one before, up
to `UNANSWERED_READ_MAX_MS` (`builtin_plugins/github/operational-requests.js`), whether
the page has an issue to show or not, and GitHub is asked nothing meanwhile.
The page says what failed and offers Retry, which reads again at once (`read`), where
the button of a refresh that failed asks GitHub (`refresh`). A server that takes longer
to answer than the page’s fast poll waits is not cut off.
The reader’s ask is answered with the issue as a read is: no read is sent while it is on
its way, and a read sent before it that fails meanwhile leaves no failure beside the
issue it brings.

```console
$ node tests/dom/github-issue-unanswered-session.js reads
{
  "the first read brings no answer": [
    {
      "fault": "refused",
      "while_it_cannot": {
        "reads": 14,
        "asks_at_s": "",
        "state": "unavailable",
        "says": "Could not load this issue from the server.",
        "can_refresh": false,
        "offers": "read"
      },
      "pressed": {
        "asked": [
          "300 s read -> refused"
        ],
        "state": "unavailable",
        "says": "Could not load this issue from the server.",
        "can_refresh": false,
        "offers": "read"
      },
      "by_itself": {
        "asked": [
          "330 s read -> stale"
        ],
        "state": "stale",
        "issue": "Issue, edition 1",
        "can_refresh": true
      }
    },
    {
      "fault": "answered 500",
      "while_it_cannot": {
        "reads": 14,
        "asks_at_s": "",
        "state": "unavailable",
        "says": "This issue could not be loaded.",
        "can_refresh": false,
        "offers": "read"
      },
      "pressed": {
        "asked": [
          "300 s read -> answered 500"
        ],
        "state": "unavailable",
        "says": "This issue could not be loaded.",
        "can_refresh": false,
        "offers": "read"
      },
      "by_itself": {
        "asked": [
          "330 s read -> stale"
        ],
        "state": "stale",
        "issue": "Issue, edition 1",
        "can_refresh": true
      }
    },
    {
      "fault": "answered plugin_error",
      "while_it_cannot": {
        "reads": 14,
        "asks_at_s": "",
        "state": "unavailable",
        "says": "This issue could not be loaded.",
        "can_refresh": false,
        "offers": "read"
      },
      "pressed": {
        "asked": [
          "300 s read -> answered plugin_error"
        ],
        "state": "unavailable",
        "says": "This issue could not be loaded.",
        "can_refresh": false,
        "offers": "read"
      },
      "by_itself": {
        "asked": [
          "330 s read -> stale"
        ],
        "state": "stale",
        "issue": "Issue, edition 1",
        "can_refresh": true
      }
    },
    {
      "fault": "never answered",
      "while_it_cannot": {
        "reads": 7,
        "asks_at_s": "",
        "state": "unavailable",
        "says": "Could not load this issue from the server.",
        "can_refresh": false,
        "offers": "read"
      },
      "pressed": {
        "asked": [
          "300 s read -> never answered"
        ],
        "state": "loading",
        "can_refresh": false
      },
      "by_itself": {
        "asked": [
          "330 s given up: read",
          "360 s read -> stale",
          "360.5 s ask by itself -> not due"
        ],
        "state": "current",
        "issue": "Issue, edition 1",
        "can_refresh": true
      }
    },
    {
      "fault": "never finished",
      "while_it_cannot": {
        "reads": 7,
        "asks_at_s": "",
        "state": "unavailable",
        "says": "Could not load this issue from the server.",
        "can_refresh": false,
        "offers": "read"
      },
      "pressed": {
        "asked": [
          "300 s read -> never finished"
        ],
        "state": "loading",
        "can_refresh": false
      },
      "by_itself": {
        "asked": [
          "330 s given up: read",
          "360 s read -> stale",
          "360.5 s ask by itself -> not due"
        ],
        "state": "current",
        "issue": "Issue, edition 1",
        "can_refresh": true
      }
    }
  ],
  "Retry is pressed once the server answers": {
    "pressed": {
      "asked": [
        " 60 s read -> stale"
      ],
      "state": "stale",
      "issue": "Issue, edition 1",
      "can_refresh": true
    }
  },
  "the server stops while a refresh runs": [
    {
      "fault": "refused",
      "while_it_cannot": {
        "reads": 13,
        "asks_at_s": "",
        "state": "stale",
        "issue": "Issue, edition 1",
        "says": "Could not load this issue from the server.",
        "refreshing": true,
        "can_refresh": false,
        "offers": "read"
      },
      "at_last": {
        "asked": [
          "301.5 s read -> stale",
          "302 s ask by itself -> not due"
        ],
        "state": "current",
        "issue": "Issue, edition 2",
        "can_refresh": true
      },
      "changed_again": {
        "asked": [
          "330 s ask, as the reader -> started",
          "331 s read -> current"
        ],
        "state": "current",
        "issue": "Issue, edition 3",
        "can_refresh": true
      }
    },
    {
      "fault": "answered 500",
      "while_it_cannot": {
        "reads": 13,
        "asks_at_s": "",
        "state": "stale",
        "issue": "Issue, edition 1",
        "says": "This issue could not be loaded.",
        "refreshing": true,
        "can_refresh": false,
        "offers": "read"
      },
      "at_last": {
        "asked": [
          "301.5 s read -> stale",
          "302 s ask by itself -> not due"
        ],
        "state": "current",
        "issue": "Issue, edition 2",
        "can_refresh": true
      },
      "changed_again": {
        "asked": [
          "330 s ask, as the reader -> started",
          "331 s read -> current"
        ],
        "state": "current",
        "issue": "Issue, edition 3",
        "can_refresh": true
      }
    },
    {
      "fault": "answered plugin_error",
      "while_it_cannot": {
        "reads": 13,
        "asks_at_s": "",
        "state": "stale",
        "issue": "Issue, edition 1",
        "says": "This issue could not be loaded.",
        "refreshing": true,
        "can_refresh": false,
        "offers": "read"
      },
      "at_last": {
        "asked": [
          "301.5 s read -> stale",
          "302 s ask by itself -> not due"
        ],
        "state": "current",
        "issue": "Issue, edition 2",
        "can_refresh": true
      },
      "changed_again": {
        "asked": [
          "330 s ask, as the reader -> started",
          "331 s read -> current"
        ],
        "state": "current",
        "issue": "Issue, edition 3",
        "can_refresh": true
      }
    },
    {
      "fault": "never answered",
      "while_it_cannot": {
        "reads": 7,
        "asks_at_s": "",
        "state": "stale",
        "issue": "Issue, edition 1",
        "says": "Could not load this issue from the server.",
        "refreshing": true,
        "can_refresh": false,
        "offers": "read"
      },
      "at_last": {
        "asked": [
          "301.5 s given up: read",
          "331.5 s read -> stale",
          "332 s ask by itself -> not due"
        ],
        "state": "current",
        "issue": "Issue, edition 2",
        "can_refresh": true
      },
      "changed_again": {
        "asked": [
          "361 s ask, as the reader -> started",
          "362 s read -> current"
        ],
        "state": "current",
        "issue": "Issue, edition 3",
        "can_refresh": true
      }
    }
  ],
  "a refresh runs on after the server was away": {
    "before": {
      "asked": [
        "  0 s read -> stale",
        "0.5 s ask by itself -> started",
        "1.5 s read -> stale"
      ],
      "state": "stale",
      "issue": "Issue, edition 1",
      "refreshing": true,
      "can_refresh": false
    },
    "while_it_runs": {
      "reads": 22,
      "asks_at_s": "",
      "state": "stale",
      "issue": "Issue, edition 1",
      "refreshing": true,
      "can_refresh": false
    },
    "at_last": {
      "asked": [
        "50.5 s read -> current"
      ],
      "state": "current",
      "issue": "Issue, edition 2",
      "can_refresh": true
    }
  },
  "a read would fail while the reader's Refresh is on its way": [
    {
      "the_read": "comes due during the ask",
      "answered": {
        "asked": [
          " 29 s ask, as the reader -> started",
          " 54 s the answer arrives: ask, as the reader"
        ],
        "state": "current",
        "issue": "Issue, edition 1",
        "refreshing": true,
        "can_refresh": false
      }
    },
    {
      "the_read": "is on its way as the reader presses Refresh",
      "answered": {
        "asked": [
          " 30 s read -> never answered",
          " 40 s given up: read",
          " 40 s ask, as the reader -> started",
          " 65 s the answer arrives: ask, as the reader"
        ],
        "state": "current",
        "issue": "Issue, edition 1",
        "refreshing": true,
        "can_refresh": false
      }
    }
  ],
  "a server is slow to answer": [
    {
      "and": "another tab is looked at meanwhile",
      "ten_seconds": {
        "asked": [
          "  0 s read -> stale",
          "  1 s given up: read",
          "  1 s read -> stale",
          "  3 s the answer arrives: read",
          "3.5 s ask by itself -> not due"
        ],
        "state": "current",
        "issue": "Issue, edition 1",
        "can_refresh": true
      }
    },
    {
      "and": "the reader's Refresh is refused meanwhile",
      "ten_seconds": {
        "asked": [
          "  0 s read -> stale",
          "0.5 s given up: read",
          "0.5 s ask, as the reader -> refused",
          "1.5 s read -> stale",
          "3.5 s the answer arrives: read",
          "  4 s ask by itself -> not due"
        ],
        "state": "current",
        "issue": "Issue, edition 1",
        "can_refresh": true
      }
    },
    {
      "and": "the reader presses Retry, for it had refused the first read",
      "ten_seconds": {
        "asked": [
          "  0 s read -> refused",
          "0.5 s read -> stale",
          "2.5 s the answer arrives: read",
          "  3 s ask by itself -> not due"
        ],
        "state": "current",
        "issue": "Issue, edition 1",
        "can_refresh": true
      }
    }
  ],
  "a read or refused Refresh fails over an absent issue or prior refresh failure": [
    {
      "case": "absent issue, read fails",
      "failed": {
        "asked": [
          "  0 s read -> refused"
        ],
        "state": "absent",
        "says": "Could not load this issue from the server.",
        "can_refresh": true,
        "offers": "read"
      }
    },
    {
      "case": "saved issue with prior refresh failure, read fails",
      "failed": {
        "asked": [
          "31.5 s read -> refused"
        ],
        "state": "stale",
        "issue": "Issue, edition 1",
        "says": "Could not load this issue from the server.",
        "can_refresh": true,
        "offers": "read"
      }
    },
    {
      "case": "saved issue with prior refresh failure, Refresh returns 429",
      "failed": {
        "asked": [
          "  5 s ask, as the reader -> refused 429"
        ],
        "state": "stale",
        "issue": "Issue, edition 1",
        "says": "The refresh could not start while other pull requests are being fetched.",
        "can_refresh": true,
        "offers": "refresh"
      }
    }
  ],
  "an ask replaces an in-flight read and keeps its refusal": {
    "no_overlap": {
      "asked": [
        "0.5 s given up: read",
        "0.5 s ask, as the reader -> started",
        "5.5 s the answer arrives: ask, as the reader",
        "6.5 s read -> current"
      ],
      "state": "pending",
      "refreshing": true,
      "can_refresh": false
    },
    "kept_refusal": {
      "asked": [
        " 30 s read -> 304",
        "30.5 s given up: read",
        "30.5 s ask, as the reader -> refused 429"
      ],
      "state": "current",
      "issue": "Issue, edition 1",
      "says": "The refresh could not start while other pull requests are being fetched.",
      "can_refresh": true,
      "offers": "refresh"
    }
  }
}
? 0
```

## When It Asks for the Events Again

The issue’s events come from a request of their own once the issue is read.
Those that did not come, or came in part, are asked for again on a read answered after
the wait the answer names, or after a freshness window when it names none
(`loadTimeline` in `builtin_plugins/github/issue-page.js`). Those the server says asking
again would not bring are not, and offline the page asks only for saved ones, once.
Each scene gives the second of each ask since the scene before, and how many events the
page shows, which never falls.

```console
$ node tests/dom/github-issue-unanswered-session.js events
{
  "they come in full only after five minutes": [
    {
      "until_then_they": "cannot be read now",
      "until_then": {
        "asked_at_s": "0 60.5 121 181 241.5",
        "on_show": 0
      },
      "at_last": {
        "asked_at_s": "302",
        "on_show": 2
      }
    },
    {
      "until_then_they": "come in part",
      "until_then": {
        "asked_at_s": "0 60.5 121 181 241.5",
        "on_show": 1
      },
      "at_last": {
        "asked_at_s": "302",
        "on_show": 2
      }
    }
  ],
  "the ask for them brings no answer for five minutes": [
    {
      "fault": "refused",
      "until_then": {
        "asked_at_s": "0 60.5 121 181 241.5",
        "on_show": 0
      },
      "at_last": {
        "asked_at_s": "302",
        "on_show": 2
      }
    },
    {
      "fault": "answered 500",
      "until_then": {
        "asked_at_s": "0 60.5 121 181 241.5",
        "on_show": 0
      },
      "at_last": {
        "asked_at_s": "302",
        "on_show": 2
      }
    },
    {
      "fault": "answered plugin_error",
      "until_then": {
        "asked_at_s": "0 60.5 121 181 241.5",
        "on_show": 0
      },
      "at_last": {
        "asked_at_s": "302",
        "on_show": 2
      }
    },
    {
      "fault": "never answered",
      "until_then": {
        "asked_at_s": "0 90.5 181 271.5",
        "on_show": 0
      },
      "at_last": {
        "asked_at_s": "362",
        "on_show": 2
      }
    }
  ],
  "the budget holds them for ten minutes": {
    "wait_named_s": 150,
    "until_then": {
      "asked_at_s": "0 151 302 452.5",
      "on_show": 0
    },
    "at_last": {
      "asked_at_s": "603.5",
      "on_show": 2
    }
  },
  "asking again would not bring them": {
    "ten_minutes": {
      "asked_at_s": "0",
      "on_show": 0
    }
  },
  "the issue changes, and its new events cannot be read at first": {
    "before": {
      "asked_at_s": "0",
      "on_show": 2
    },
    "at_first": {
      "asked_at_s": "6",
      "on_show": 2
    },
    "at_last": {
      "asked_at_s": "66",
      "on_show": 3
    }
  },
  "they are due while the server answers no read": {
    "before": {
      "asked_at_s": "0",
      "on_show": 0
    },
    "while_it_cannot": {
      "asked_at_s": "",
      "on_show": 0
    },
    "at_last": {
      "asked_at_s": "330.5",
      "on_show": 2
    }
  },
  "the browser is offline when the page opens": {
    "offline": {
      "asked_at_s": "0",
      "on_show": 0
    },
    "online_again": {
      "asked_at_s": "300",
      "on_show": 2
    }
  },
  "ten minutes with nothing wrong": {
    "ten_minutes": {
      "asked_at_s": "0",
      "on_show": 2
    }
  }
}
? 0
```
