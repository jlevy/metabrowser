---
cwd: ../..
sandbox: false
---
# Golden Test: An Issue’s Page When a Refresh Fails

What an issue’s page asks for by itself once a refresh of the issue has failed, or an
ask of its own has brought no answer.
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
        "can_refresh": true
      },
      "while_it_cannot": {
        "reads": 13,
        "asks_at_s": "62 123.5 185 246.5",
        "state": "stale",
        "issue": "Issue, edition 1",
        "says": "Could not reach GitHub.",
        "can_refresh": true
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
          " 30 s read -> 304",
          "30.5 s given up: ask by itself"
        ],
        "state": "stale",
        "issue": "Issue, edition 1",
        "says": "Could not start issue refresh.",
        "can_refresh": true
      },
      "while_it_cannot": {
        "reads": 8,
        "asks_at_s": "61 121.5 182 242.5",
        "state": "stale",
        "issue": "Issue, edition 1",
        "says": "Could not start issue refresh.",
        "can_refresh": true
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
        "can_refresh": true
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
        "can_refresh": true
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
        "can_refresh": true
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
        "reads": 6,
        "asks_at_s": "0.5",
        "state": "stale",
        "issue": "Issue, edition 1",
        "says": "Could not load this issue from the server.",
        "can_refresh": true
      },
      "at_last": {
        "reads": 4,
        "asks_at_s": "330.5 392",
        "state": "current",
        "issue": "Issue, edition 2",
        "can_refresh": true
      }
    },
    {
      "fault": "never finished",
      "while_it_cannot": {
        "reads": 6,
        "asks_at_s": "0.5",
        "state": "stale",
        "issue": "Issue, edition 1",
        "says": "Could not load this issue from the server.",
        "can_refresh": true
      },
      "at_last": {
        "reads": 4,
        "asks_at_s": "330.5 392",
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
        "can_refresh": true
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
        "can_refresh": true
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
        "can_refresh": true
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
        "can_refresh": true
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
        "can_refresh": true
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
      "can_refresh": true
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
        "can_refresh": true
      },
      "once_it_can": {
        "reads": 4,
        "asks_at_s": "",
        "state": "absent",
        "says": "Could not reach GitHub.",
        "can_refresh": true
      }
    },
    {
      "its_first_fetch": "is asked for, and the ask is refused",
      "while_it_cannot": {
        "reads": 11,
        "asks_at_s": "0 60 120 180 240 300",
        "state": "absent",
        "says": "Could not start issue refresh.",
        "can_refresh": true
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
        "can_refresh": true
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
        "can_refresh": true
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
        "can_refresh": true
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
        " 31 s ask, as the reader -> started",
        " 31 s given up: read"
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
