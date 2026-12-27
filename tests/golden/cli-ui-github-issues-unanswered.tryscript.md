---
cwd: ../..
sandbox: false
---
# Golden Test: The Issues List When a Request Brings No Answer

What the `/issues` page and the Issues panel say when a request of their own is refused,
answered with an error, or never answered.
A route of a plugin that raised, or that refused with a 5xx, is answered with HTTP 200
and a `plugin_error` body, which is an error too.
Both run the production controller (`createIssuesController` in
`builtin_plugins/github/issues-panel.js`) against one recorded server on a recorded
clock, which is also the clock of each request’s deadline.
Each scene is what the server was asked since the scene before, at the second it was
asked or given up, and what the view then shows; what it does not show is left out.
`loading_rows` is whether the page draws loading rows in place of rows.

A list no answer has given is not an empty one.
A view with none shows no count and no “No open issues.”, says what failed, and offers
Retry. Retry reads the list again, and the answer asks GitHub for it as a first read
does.

```console
$ node tests/dom/github-issues-unanswered-session.js
{
  "the first read brings no answer": [
    {
      "view": "page",
      "fault": "refused",
      "opened": {
        "asked": [
          "  0 s GET issues open -> refused"
        ],
        "notice": "The server did not answer.",
        "retry": "ready"
      },
      "failed": {
        "asked": [
          "  3 s GET issues open -> refused",
          "  9 s GET issues open -> refused"
        ],
        "notice": "The server did not answer.",
        "retry": "ready"
      },
      "pressed": {
        "asked": [
          " 11 s GET issues open -> refused"
        ],
        "notice": "The server did not answer.",
        "retry": "ready"
      },
      "failed_again": {
        "asked": [],
        "notice": "The server did not answer.",
        "retry": "ready"
      },
      "answered": {
        "asked": [
          " 22 s GET issues open -> absent",
          " 22 s POST issues-refresh by itself -> started"
        ],
        "counts": "Refreshing…",
        "loading_rows": true
      },
      "at_last": {
        "asked": [
          "23.5 s GET issues open -> pending",
          " 25 s GET issues open -> current"
        ],
        "tabs": "Open 2 · Closed 1 · All 3",
        "rows": "#12 #11"
      }
    },
    {
      "view": "page",
      "fault": "answered 500",
      "opened": {
        "asked": [
          "  0 s GET issues open -> answered 500"
        ],
        "notice": "The list could not be loaded.",
        "retry": "ready"
      },
      "failed": {
        "asked": [
          "  3 s GET issues open -> answered 500",
          "  9 s GET issues open -> answered 500"
        ],
        "notice": "The list could not be loaded.",
        "retry": "ready"
      },
      "pressed": {
        "asked": [
          " 11 s GET issues open -> answered 500"
        ],
        "notice": "The list could not be loaded.",
        "retry": "ready"
      },
      "failed_again": {
        "asked": [],
        "notice": "The list could not be loaded.",
        "retry": "ready"
      },
      "answered": {
        "asked": [
          " 22 s GET issues open -> absent",
          " 22 s POST issues-refresh by itself -> started"
        ],
        "counts": "Refreshing…",
        "loading_rows": true
      },
      "at_last": {
        "asked": [
          "23.5 s GET issues open -> pending",
          " 25 s GET issues open -> current"
        ],
        "tabs": "Open 2 · Closed 1 · All 3",
        "rows": "#12 #11"
      }
    },
    {
      "view": "page",
      "fault": "answered plugin_error",
      "opened": {
        "asked": [
          "  0 s GET issues open -> answered plugin_error"
        ],
        "notice": "The list could not be loaded.",
        "retry": "ready"
      },
      "failed": {
        "asked": [
          "  3 s GET issues open -> answered plugin_error",
          "  9 s GET issues open -> answered plugin_error"
        ],
        "notice": "The list could not be loaded.",
        "retry": "ready"
      },
      "pressed": {
        "asked": [
          " 11 s GET issues open -> answered plugin_error"
        ],
        "notice": "The list could not be loaded.",
        "retry": "ready"
      },
      "failed_again": {
        "asked": [],
        "notice": "The list could not be loaded.",
        "retry": "ready"
      },
      "answered": {
        "asked": [
          " 22 s GET issues open -> absent",
          " 22 s POST issues-refresh by itself -> started"
        ],
        "counts": "Refreshing…",
        "loading_rows": true
      },
      "at_last": {
        "asked": [
          "23.5 s GET issues open -> pending",
          " 25 s GET issues open -> current"
        ],
        "tabs": "Open 2 · Closed 1 · All 3",
        "rows": "#12 #11"
      }
    },
    {
      "view": "page",
      "fault": "never answered",
      "opened": {
        "asked": [
          "  0 s GET issues open -> never answered"
        ],
        "loading_rows": true
      },
      "failed": {
        "asked": [
          " 10 s given up: GET issues open"
        ],
        "notice": "The server did not answer.",
        "retry": "ready"
      },
      "pressed": {
        "asked": [
          " 11 s GET issues open -> never answered"
        ],
        "counts": "Refreshing…",
        "notice": "The server did not answer.",
        "retry": "waiting",
        "loading_rows": true
      },
      "failed_again": {
        "asked": [
          " 21 s given up: GET issues open"
        ],
        "notice": "The server did not answer.",
        "retry": "ready"
      },
      "answered": {
        "asked": [
          " 22 s GET issues open -> absent",
          " 22 s POST issues-refresh by itself -> started"
        ],
        "counts": "Refreshing…",
        "loading_rows": true
      },
      "at_last": {
        "asked": [
          "23.5 s GET issues open -> pending",
          " 25 s GET issues open -> current"
        ],
        "tabs": "Open 2 · Closed 1 · All 3",
        "rows": "#12 #11"
      }
    },
    {
      "view": "panel",
      "fault": "refused",
      "opened": {
        "asked": [
          "  0 s GET issues open -> refused"
        ],
        "notice": "The server did not answer.",
        "retry": "ready"
      },
      "failed": {
        "asked": [
          "  3 s GET issues open -> refused",
          "  9 s GET issues open -> refused"
        ],
        "notice": "The server did not answer.",
        "retry": "ready"
      },
      "pressed": {
        "asked": [
          " 11 s GET issues open -> refused"
        ],
        "notice": "The server did not answer.",
        "retry": "ready"
      },
      "failed_again": {
        "asked": [],
        "notice": "The server did not answer.",
        "retry": "ready"
      },
      "answered": {
        "asked": [
          " 22 s GET issues open -> absent",
          " 22 s POST issues-refresh by itself -> started"
        ],
        "in_place_of_rows": "Fetching issues…"
      },
      "at_last": {
        "asked": [
          "23.5 s GET issues open -> pending",
          " 25 s GET issues open -> current"
        ],
        "counts": "3 issues · ,2 open",
        "rows": "#12 #11"
      }
    },
    {
      "view": "panel",
      "fault": "answered 500",
      "opened": {
        "asked": [
          "  0 s GET issues open -> answered 500"
        ],
        "notice": "The list could not be loaded.",
        "retry": "ready"
      },
      "failed": {
        "asked": [
          "  3 s GET issues open -> answered 500",
          "  9 s GET issues open -> answered 500"
        ],
        "notice": "The list could not be loaded.",
        "retry": "ready"
      },
      "pressed": {
        "asked": [
          " 11 s GET issues open -> answered 500"
        ],
        "notice": "The list could not be loaded.",
        "retry": "ready"
      },
      "failed_again": {
        "asked": [],
        "notice": "The list could not be loaded.",
        "retry": "ready"
      },
      "answered": {
        "asked": [
          " 22 s GET issues open -> absent",
          " 22 s POST issues-refresh by itself -> started"
        ],
        "in_place_of_rows": "Fetching issues…"
      },
      "at_last": {
        "asked": [
          "23.5 s GET issues open -> pending",
          " 25 s GET issues open -> current"
        ],
        "counts": "3 issues · ,2 open",
        "rows": "#12 #11"
      }
    },
    {
      "view": "panel",
      "fault": "answered plugin_error",
      "opened": {
        "asked": [
          "  0 s GET issues open -> answered plugin_error"
        ],
        "notice": "The list could not be loaded.",
        "retry": "ready"
      },
      "failed": {
        "asked": [
          "  3 s GET issues open -> answered plugin_error",
          "  9 s GET issues open -> answered plugin_error"
        ],
        "notice": "The list could not be loaded.",
        "retry": "ready"
      },
      "pressed": {
        "asked": [
          " 11 s GET issues open -> answered plugin_error"
        ],
        "notice": "The list could not be loaded.",
        "retry": "ready"
      },
      "failed_again": {
        "asked": [],
        "notice": "The list could not be loaded.",
        "retry": "ready"
      },
      "answered": {
        "asked": [
          " 22 s GET issues open -> absent",
          " 22 s POST issues-refresh by itself -> started"
        ],
        "in_place_of_rows": "Fetching issues…"
      },
      "at_last": {
        "asked": [
          "23.5 s GET issues open -> pending",
          " 25 s GET issues open -> current"
        ],
        "counts": "3 issues · ,2 open",
        "rows": "#12 #11"
      }
    },
    {
      "view": "panel",
      "fault": "never answered",
      "opened": {
        "asked": [
          "  0 s GET issues open -> never answered"
        ],
        "in_place_of_rows": "Fetching issues…"
      },
      "failed": {
        "asked": [
          " 10 s given up: GET issues open"
        ],
        "notice": "The server did not answer.",
        "retry": "ready"
      },
      "pressed": {
        "asked": [
          " 11 s GET issues open -> never answered"
        ],
        "notice": "The server did not answer.",
        "retry": "waiting"
      },
      "failed_again": {
        "asked": [
          " 21 s given up: GET issues open"
        ],
        "notice": "The server did not answer.",
        "retry": "ready"
      },
      "answered": {
        "asked": [
          " 22 s GET issues open -> absent",
          " 22 s POST issues-refresh by itself -> started"
        ],
        "in_place_of_rows": "Fetching issues…"
      },
      "at_last": {
        "asked": [
          "23.5 s GET issues open -> pending",
          " 25 s GET issues open -> current"
        ],
        "counts": "3 issues · ,2 open",
        "rows": "#12 #11"
      }
    }
  ]
}
? 0
```

## What Is Held When a Later Request Fails

A refresh that could not start leaves the rows and their counts, and says so.
So does Load more, and the window it asked for is read again, by Retry or by the list
itself.
The rows of one filter are not shown under another whose own read failed, and are
back as soon as their filter is.
A saved list that holds none of the closed issues GitHub counts says they are not saved
yet, and only a count of none is said as none.
Under a filter, the matches among closed issues not all saved are counted as a lower
bound, and none of them is said to match only once every one is saved.
A list that waits for its job waits no more once a read of it fails, and a view that is
closed ends the read it has on its way.
Clearing the saved data ends a read on its way, which is no failure, and a list cleared
while nobody looks starts again when it is next shown.

```console
$ node tests/dom/github-issues-unanswered-session.js held
{
  "the ask for a list that is not saved brings no answer": [
    {
      "view": "page",
      "fault": "refused",
      "opened": {
        "asked": [
          "  0 s GET issues open -> absent",
          "  0 s POST issues-refresh by itself -> refused"
        ],
        "notice": "The refresh request failed.",
        "retry": "ready"
      },
      "failed": {
        "asked": [],
        "notice": "The refresh request failed.",
        "retry": "ready"
      },
      "pressed": {
        "asked": [
          " 11 s POST issues-refresh by the reader -> started"
        ],
        "counts": "Refreshing…",
        "loading_rows": true
      }
    },
    {
      "view": "page",
      "fault": "answered 500",
      "opened": {
        "asked": [
          "  0 s GET issues open -> absent",
          "  0 s POST issues-refresh by itself -> answered 500"
        ],
        "notice": "The refresh could not be started.",
        "retry": "ready"
      },
      "failed": {
        "asked": [],
        "notice": "The refresh could not be started.",
        "retry": "ready"
      },
      "pressed": {
        "asked": [
          " 11 s POST issues-refresh by the reader -> started"
        ],
        "counts": "Refreshing…",
        "loading_rows": true
      }
    },
    {
      "view": "page",
      "fault": "answered plugin_error",
      "opened": {
        "asked": [
          "  0 s GET issues open -> absent",
          "  0 s POST issues-refresh by itself -> answered plugin_error"
        ],
        "notice": "The refresh could not be started.",
        "retry": "ready"
      },
      "failed": {
        "asked": [],
        "notice": "The refresh could not be started.",
        "retry": "ready"
      },
      "pressed": {
        "asked": [
          " 11 s POST issues-refresh by the reader -> started"
        ],
        "counts": "Refreshing…",
        "loading_rows": true
      }
    },
    {
      "view": "page",
      "fault": "never answered",
      "opened": {
        "asked": [
          "  0 s GET issues open -> absent",
          "  0 s POST issues-refresh by itself -> never answered"
        ],
        "counts": "Refreshing…",
        "loading_rows": true
      },
      "failed": {
        "asked": [
          " 10 s given up: POST issues-refresh by itself"
        ],
        "notice": "The refresh request failed.",
        "retry": "ready"
      },
      "pressed": {
        "asked": [
          " 11 s POST issues-refresh by the reader -> started"
        ],
        "counts": "Refreshing…",
        "loading_rows": true
      }
    },
    {
      "view": "panel",
      "fault": "refused",
      "opened": {
        "asked": [
          "  0 s GET issues open -> absent",
          "  0 s POST issues-refresh by itself -> refused"
        ],
        "notice": "The refresh request failed.",
        "retry": "ready"
      },
      "failed": {
        "asked": [],
        "notice": "The refresh request failed.",
        "retry": "ready"
      },
      "pressed": {
        "asked": [
          " 11 s POST issues-refresh by the reader -> started"
        ],
        "in_place_of_rows": "Fetching issues…"
      }
    },
    {
      "view": "panel",
      "fault": "answered 500",
      "opened": {
        "asked": [
          "  0 s GET issues open -> absent",
          "  0 s POST issues-refresh by itself -> answered 500"
        ],
        "notice": "The refresh could not be started.",
        "retry": "ready"
      },
      "failed": {
        "asked": [],
        "notice": "The refresh could not be started.",
        "retry": "ready"
      },
      "pressed": {
        "asked": [
          " 11 s POST issues-refresh by the reader -> started"
        ],
        "in_place_of_rows": "Fetching issues…"
      }
    },
    {
      "view": "panel",
      "fault": "answered plugin_error",
      "opened": {
        "asked": [
          "  0 s GET issues open -> absent",
          "  0 s POST issues-refresh by itself -> answered plugin_error"
        ],
        "notice": "The refresh could not be started.",
        "retry": "ready"
      },
      "failed": {
        "asked": [],
        "notice": "The refresh could not be started.",
        "retry": "ready"
      },
      "pressed": {
        "asked": [
          " 11 s POST issues-refresh by the reader -> started"
        ],
        "in_place_of_rows": "Fetching issues…"
      }
    },
    {
      "view": "panel",
      "fault": "never answered",
      "opened": {
        "asked": [
          "  0 s GET issues open -> absent",
          "  0 s POST issues-refresh by itself -> never answered"
        ],
        "in_place_of_rows": "Fetching issues…"
      },
      "failed": {
        "asked": [
          " 10 s given up: POST issues-refresh by itself"
        ],
        "notice": "The refresh request failed.",
        "retry": "ready"
      },
      "pressed": {
        "asked": [
          " 11 s POST issues-refresh by the reader -> started"
        ],
        "in_place_of_rows": "Fetching issues…"
      }
    }
  ],
  "the job for a list that is not saved cannot reach GitHub": [
    {
      "view": "page",
      "failed": {
        "asked": [
          "  0 s GET issues open -> absent",
          "  0 s POST issues-refresh by itself -> started",
          "1.5 s GET issues open -> pending",
          "  3 s GET issues open -> absent"
        ],
        "notice": "Could not reach GitHub.",
        "retry": "ready"
      },
      "pressed": {
        "asked": [
          "  5 s POST issues-refresh by the reader -> started"
        ],
        "counts": "Refreshing…",
        "notice": "Could not reach GitHub.",
        "retry": "waiting",
        "loading_rows": true
      }
    },
    {
      "view": "panel",
      "failed": {
        "asked": [
          "  0 s GET issues open -> absent",
          "  0 s POST issues-refresh by itself -> started",
          "1.5 s GET issues open -> pending",
          "  3 s GET issues open -> absent"
        ],
        "notice": "Could not reach GitHub.",
        "retry": "ready"
      },
      "pressed": {
        "asked": [
          "  5 s POST issues-refresh by the reader -> started"
        ],
        "notice": "Could not reach GitHub.",
        "retry": "waiting"
      }
    }
  ],
  "a reader's Refresh brings no answer": [
    {
      "view": "page",
      "fault": "refused",
      "opened": {
        "asked": [
          "  0 s GET issues open -> current"
        ],
        "tabs": "Open 2 · Closed 1 · All 3",
        "rows": "#12 #11"
      },
      "failed": {
        "asked": [
          "  0 s POST issues-refresh by the reader -> refused"
        ],
        "tabs": "Open 2 · Closed 1 · All 3",
        "notice": "The refresh request failed. Showing the issues last loaded.",
        "retry": "ready",
        "rows": "#12 #11"
      }
    },
    {
      "view": "page",
      "fault": "answered 500",
      "opened": {
        "asked": [
          "  0 s GET issues open -> current"
        ],
        "tabs": "Open 2 · Closed 1 · All 3",
        "rows": "#12 #11"
      },
      "failed": {
        "asked": [
          "  0 s POST issues-refresh by the reader -> answered 500"
        ],
        "tabs": "Open 2 · Closed 1 · All 3",
        "notice": "The refresh could not be started. Showing the issues last loaded.",
        "retry": "ready",
        "rows": "#12 #11"
      }
    },
    {
      "view": "page",
      "fault": "answered plugin_error",
      "opened": {
        "asked": [
          "  0 s GET issues open -> current"
        ],
        "tabs": "Open 2 · Closed 1 · All 3",
        "rows": "#12 #11"
      },
      "failed": {
        "asked": [
          "  0 s POST issues-refresh by the reader -> answered plugin_error"
        ],
        "tabs": "Open 2 · Closed 1 · All 3",
        "notice": "The refresh could not be started. Showing the issues last loaded.",
        "retry": "ready",
        "rows": "#12 #11"
      }
    },
    {
      "view": "page",
      "fault": "never answered",
      "opened": {
        "asked": [
          "  0 s GET issues open -> current"
        ],
        "tabs": "Open 2 · Closed 1 · All 3",
        "rows": "#12 #11"
      },
      "failed": {
        "asked": [
          "  0 s POST issues-refresh by the reader -> never answered",
          " 10 s given up: POST issues-refresh by the reader"
        ],
        "tabs": "Open 2 · Closed 1 · All 3",
        "notice": "The refresh request failed. Showing the issues last loaded.",
        "retry": "ready",
        "rows": "#12 #11"
      }
    },
    {
      "view": "panel",
      "fault": "refused",
      "opened": {
        "asked": [
          "  0 s GET issues open -> current"
        ],
        "counts": "3 issues · ,2 open",
        "rows": "#12 #11"
      },
      "failed": {
        "asked": [
          "  0 s POST issues-refresh by the reader -> refused"
        ],
        "counts": "3 issues · ,2 open",
        "notice": "The refresh request failed. Showing the issues last loaded.",
        "retry": "ready",
        "rows": "#12 #11"
      }
    },
    {
      "view": "panel",
      "fault": "answered 500",
      "opened": {
        "asked": [
          "  0 s GET issues open -> current"
        ],
        "counts": "3 issues · ,2 open",
        "rows": "#12 #11"
      },
      "failed": {
        "asked": [
          "  0 s POST issues-refresh by the reader -> answered 500"
        ],
        "counts": "3 issues · ,2 open",
        "notice": "The refresh could not be started. Showing the issues last loaded.",
        "retry": "ready",
        "rows": "#12 #11"
      }
    },
    {
      "view": "panel",
      "fault": "answered plugin_error",
      "opened": {
        "asked": [
          "  0 s GET issues open -> current"
        ],
        "counts": "3 issues · ,2 open",
        "rows": "#12 #11"
      },
      "failed": {
        "asked": [
          "  0 s POST issues-refresh by the reader -> answered plugin_error"
        ],
        "counts": "3 issues · ,2 open",
        "notice": "The refresh could not be started. Showing the issues last loaded.",
        "retry": "ready",
        "rows": "#12 #11"
      }
    },
    {
      "view": "panel",
      "fault": "never answered",
      "opened": {
        "asked": [
          "  0 s GET issues open -> current"
        ],
        "counts": "3 issues · ,2 open",
        "rows": "#12 #11"
      },
      "failed": {
        "asked": [
          "  0 s POST issues-refresh by the reader -> never answered",
          " 10 s given up: POST issues-refresh by the reader"
        ],
        "counts": "3 issues · ,2 open",
        "notice": "The refresh request failed. Showing the issues last loaded.",
        "retry": "ready",
        "rows": "#12 #11"
      }
    }
  ],
  "Load more brings no answer": [
    {
      "view": "page",
      "fault": "refused",
      "opened": {
        "asked": [
          "  0 s GET issues open -> current"
        ],
        "tabs": "Open 250 · Closed 1 · All 251",
        "rows": "18, #260 to #243"
      },
      "failed": {
        "asked": [
          "  0 s GET issues open after #161 -> refused"
        ],
        "tabs": "Open 250 · Closed 1 · All 251",
        "notice": "The server did not answer. Showing the issues last loaded.",
        "retry": "ready",
        "rows": "18, #260 to #243"
      },
      "pressed": {
        "asked": [
          "  0 s GET issues open after #161 -> current"
        ],
        "tabs": "Open 250 · Closed 1 · All 251",
        "rows": "18, #260 to #243"
      },
      "failed_again": {
        "asked": [
          "  0 s GET issues open after #61 -> refused"
        ],
        "tabs": "Open 250 · Closed 1 · All 251",
        "notice": "The server did not answer. Showing the issues last loaded.",
        "retry": "ready",
        "rows": "18, #260 to #243"
      },
      "at_last": {
        "asked": [
          "  3 s GET issues open after #61 -> current"
        ],
        "tabs": "Open 250 · Closed 1 · All 251",
        "rows": "18, #260 to #243"
      }
    },
    {
      "view": "page",
      "fault": "answered 500",
      "opened": {
        "asked": [
          "  0 s GET issues open -> current"
        ],
        "tabs": "Open 250 · Closed 1 · All 251",
        "rows": "18, #260 to #243"
      },
      "failed": {
        "asked": [
          "  0 s GET issues open after #161 -> answered 500"
        ],
        "tabs": "Open 250 · Closed 1 · All 251",
        "notice": "The list could not be loaded. Showing the issues last loaded.",
        "retry": "ready",
        "rows": "18, #260 to #243"
      },
      "pressed": {
        "asked": [
          "  0 s GET issues open after #161 -> current"
        ],
        "tabs": "Open 250 · Closed 1 · All 251",
        "rows": "18, #260 to #243"
      },
      "failed_again": {
        "asked": [
          "  0 s GET issues open after #61 -> answered 500"
        ],
        "tabs": "Open 250 · Closed 1 · All 251",
        "notice": "The list could not be loaded. Showing the issues last loaded.",
        "retry": "ready",
        "rows": "18, #260 to #243"
      },
      "at_last": {
        "asked": [
          "  3 s GET issues open after #61 -> current"
        ],
        "tabs": "Open 250 · Closed 1 · All 251",
        "rows": "18, #260 to #243"
      }
    },
    {
      "view": "page",
      "fault": "answered plugin_error",
      "opened": {
        "asked": [
          "  0 s GET issues open -> current"
        ],
        "tabs": "Open 250 · Closed 1 · All 251",
        "rows": "18, #260 to #243"
      },
      "failed": {
        "asked": [
          "  0 s GET issues open after #161 -> answered plugin_error"
        ],
        "tabs": "Open 250 · Closed 1 · All 251",
        "notice": "The list could not be loaded. Showing the issues last loaded.",
        "retry": "ready",
        "rows": "18, #260 to #243"
      },
      "pressed": {
        "asked": [
          "  0 s GET issues open after #161 -> current"
        ],
        "tabs": "Open 250 · Closed 1 · All 251",
        "rows": "18, #260 to #243"
      },
      "failed_again": {
        "asked": [
          "  0 s GET issues open after #61 -> answered plugin_error"
        ],
        "tabs": "Open 250 · Closed 1 · All 251",
        "notice": "The list could not be loaded. Showing the issues last loaded.",
        "retry": "ready",
        "rows": "18, #260 to #243"
      },
      "at_last": {
        "asked": [
          "  3 s GET issues open after #61 -> current"
        ],
        "tabs": "Open 250 · Closed 1 · All 251",
        "rows": "18, #260 to #243"
      }
    },
    {
      "view": "page",
      "fault": "never answered",
      "opened": {
        "asked": [
          "  0 s GET issues open -> current"
        ],
        "tabs": "Open 250 · Closed 1 · All 251",
        "rows": "18, #260 to #243"
      },
      "failed": {
        "asked": [
          "  0 s GET issues open after #161 -> never answered",
          " 10 s given up: GET issues open after #161"
        ],
        "tabs": "Open 250 · Closed 1 · All 251",
        "notice": "The server did not answer. Showing the issues last loaded.",
        "retry": "ready",
        "rows": "18, #260 to #243"
      },
      "pressed": {
        "asked": [
          " 11 s GET issues open after #161 -> current"
        ],
        "tabs": "Open 250 · Closed 1 · All 251",
        "rows": "18, #260 to #243"
      },
      "failed_again": {
        "asked": [
          " 11 s GET issues open after #61 -> never answered",
          " 21 s given up: GET issues open after #61"
        ],
        "tabs": "Open 250 · Closed 1 · All 251",
        "notice": "The server did not answer. Showing the issues last loaded.",
        "retry": "ready",
        "rows": "18, #260 to #243"
      },
      "at_last": {
        "asked": [
          " 24 s GET issues open after #61 -> current"
        ],
        "tabs": "Open 250 · Closed 1 · All 251",
        "rows": "18, #260 to #243"
      }
    },
    {
      "view": "panel",
      "fault": "refused",
      "opened": {
        "asked": [
          "  0 s GET issues open -> current"
        ],
        "counts": "251 issues · ,250 open",
        "rows": "100, #260 to #161"
      },
      "failed": {
        "asked": [
          "  0 s GET issues open after #161 -> refused"
        ],
        "counts": "251 issues · ,250 open",
        "notice": "The server did not answer. Showing the issues last loaded.",
        "retry": "ready",
        "rows": "100, #260 to #161"
      },
      "pressed": {
        "asked": [
          "  0 s GET issues open after #161 -> current"
        ],
        "counts": "251 issues · ,250 open",
        "rows": "200, #260 to #61"
      },
      "failed_again": {
        "asked": [
          "  0 s GET issues open after #61 -> refused"
        ],
        "counts": "251 issues · ,250 open",
        "notice": "The server did not answer. Showing the issues last loaded.",
        "retry": "ready",
        "rows": "200, #260 to #61"
      },
      "at_last": {
        "asked": [
          "  3 s GET issues open after #61 -> current"
        ],
        "counts": "251 issues · ,250 open",
        "rows": "250, #260 to #11"
      }
    },
    {
      "view": "panel",
      "fault": "answered 500",
      "opened": {
        "asked": [
          "  0 s GET issues open -> current"
        ],
        "counts": "251 issues · ,250 open",
        "rows": "100, #260 to #161"
      },
      "failed": {
        "asked": [
          "  0 s GET issues open after #161 -> answered 500"
        ],
        "counts": "251 issues · ,250 open",
        "notice": "The list could not be loaded. Showing the issues last loaded.",
        "retry": "ready",
        "rows": "100, #260 to #161"
      },
      "pressed": {
        "asked": [
          "  0 s GET issues open after #161 -> current"
        ],
        "counts": "251 issues · ,250 open",
        "rows": "200, #260 to #61"
      },
      "failed_again": {
        "asked": [
          "  0 s GET issues open after #61 -> answered 500"
        ],
        "counts": "251 issues · ,250 open",
        "notice": "The list could not be loaded. Showing the issues last loaded.",
        "retry": "ready",
        "rows": "200, #260 to #61"
      },
      "at_last": {
        "asked": [
          "  3 s GET issues open after #61 -> current"
        ],
        "counts": "251 issues · ,250 open",
        "rows": "250, #260 to #11"
      }
    },
    {
      "view": "panel",
      "fault": "answered plugin_error",
      "opened": {
        "asked": [
          "  0 s GET issues open -> current"
        ],
        "counts": "251 issues · ,250 open",
        "rows": "100, #260 to #161"
      },
      "failed": {
        "asked": [
          "  0 s GET issues open after #161 -> answered plugin_error"
        ],
        "counts": "251 issues · ,250 open",
        "notice": "The list could not be loaded. Showing the issues last loaded.",
        "retry": "ready",
        "rows": "100, #260 to #161"
      },
      "pressed": {
        "asked": [
          "  0 s GET issues open after #161 -> current"
        ],
        "counts": "251 issues · ,250 open",
        "rows": "200, #260 to #61"
      },
      "failed_again": {
        "asked": [
          "  0 s GET issues open after #61 -> answered plugin_error"
        ],
        "counts": "251 issues · ,250 open",
        "notice": "The list could not be loaded. Showing the issues last loaded.",
        "retry": "ready",
        "rows": "200, #260 to #61"
      },
      "at_last": {
        "asked": [
          "  3 s GET issues open after #61 -> current"
        ],
        "counts": "251 issues · ,250 open",
        "rows": "250, #260 to #11"
      }
    },
    {
      "view": "panel",
      "fault": "never answered",
      "opened": {
        "asked": [
          "  0 s GET issues open -> current"
        ],
        "counts": "251 issues · ,250 open",
        "rows": "100, #260 to #161"
      },
      "failed": {
        "asked": [
          "  0 s GET issues open after #161 -> never answered",
          " 10 s given up: GET issues open after #161"
        ],
        "counts": "251 issues · ,250 open",
        "notice": "The server did not answer. Showing the issues last loaded.",
        "retry": "ready",
        "rows": "100, #260 to #161"
      },
      "pressed": {
        "asked": [
          " 11 s GET issues open after #161 -> current"
        ],
        "counts": "251 issues · ,250 open",
        "rows": "200, #260 to #61"
      },
      "failed_again": {
        "asked": [
          " 11 s GET issues open after #61 -> never answered",
          " 21 s given up: GET issues open after #61"
        ],
        "counts": "251 issues · ,250 open",
        "notice": "The server did not answer. Showing the issues last loaded.",
        "retry": "ready",
        "rows": "200, #260 to #61"
      },
      "at_last": {
        "asked": [
          " 24 s GET issues open after #61 -> current"
        ],
        "counts": "251 issues · ,250 open",
        "rows": "250, #260 to #11"
      }
    }
  ],
  "a filter's read brings no answer": [
    {
      "view": "page",
      "fault": "refused",
      "closed": {
        "asked": [
          "  0 s GET issues closed -> refused",
          "  3 s GET issues closed -> refused",
          "  9 s GET issues closed -> refused"
        ],
        "tabs": "Open 2 · Closed 1 · All 3",
        "notice": "The server did not answer.",
        "retry": "ready"
      },
      "open_again": {
        "asked": [
          " 11 s GET issues open -> current"
        ],
        "tabs": "Open 2 · Closed 1 · All 3",
        "rows": "#12 #11"
      }
    },
    {
      "view": "page",
      "fault": "answered 500",
      "closed": {
        "asked": [
          "  0 s GET issues closed -> answered 500",
          "  3 s GET issues closed -> answered 500",
          "  9 s GET issues closed -> answered 500"
        ],
        "tabs": "Open 2 · Closed 1 · All 3",
        "notice": "The list could not be loaded.",
        "retry": "ready"
      },
      "open_again": {
        "asked": [
          " 11 s GET issues open -> current"
        ],
        "tabs": "Open 2 · Closed 1 · All 3",
        "rows": "#12 #11"
      }
    },
    {
      "view": "page",
      "fault": "answered plugin_error",
      "closed": {
        "asked": [
          "  0 s GET issues closed -> answered plugin_error",
          "  3 s GET issues closed -> answered plugin_error",
          "  9 s GET issues closed -> answered plugin_error"
        ],
        "tabs": "Open 2 · Closed 1 · All 3",
        "notice": "The list could not be loaded.",
        "retry": "ready"
      },
      "open_again": {
        "asked": [
          " 11 s GET issues open -> current"
        ],
        "tabs": "Open 2 · Closed 1 · All 3",
        "rows": "#12 #11"
      }
    },
    {
      "view": "page",
      "fault": "never answered",
      "closed": {
        "asked": [
          "  0 s GET issues closed -> never answered",
          " 10 s given up: GET issues closed"
        ],
        "tabs": "Open 2 · Closed 1 · All 3",
        "notice": "The server did not answer.",
        "retry": "ready"
      },
      "open_again": {
        "asked": [
          " 11 s GET issues open -> current"
        ],
        "tabs": "Open 2 · Closed 1 · All 3",
        "rows": "#12 #11"
      }
    },
    {
      "view": "panel",
      "fault": "refused",
      "closed": {
        "asked": [
          "  0 s GET issues closed -> refused",
          "  3 s GET issues closed -> refused",
          "  9 s GET issues closed -> refused"
        ],
        "counts": "3 issues · ,1 closed",
        "notice": "The server did not answer.",
        "retry": "ready"
      },
      "open_again": {
        "asked": [
          " 11 s GET issues open -> current"
        ],
        "counts": "3 issues · ,2 open",
        "rows": "#12 #11"
      }
    },
    {
      "view": "panel",
      "fault": "answered 500",
      "closed": {
        "asked": [
          "  0 s GET issues closed -> answered 500",
          "  3 s GET issues closed -> answered 500",
          "  9 s GET issues closed -> answered 500"
        ],
        "counts": "3 issues · ,1 closed",
        "notice": "The list could not be loaded.",
        "retry": "ready"
      },
      "open_again": {
        "asked": [
          " 11 s GET issues open -> current"
        ],
        "counts": "3 issues · ,2 open",
        "rows": "#12 #11"
      }
    },
    {
      "view": "panel",
      "fault": "answered plugin_error",
      "closed": {
        "asked": [
          "  0 s GET issues closed -> answered plugin_error",
          "  3 s GET issues closed -> answered plugin_error",
          "  9 s GET issues closed -> answered plugin_error"
        ],
        "counts": "3 issues · ,1 closed",
        "notice": "The list could not be loaded.",
        "retry": "ready"
      },
      "open_again": {
        "asked": [
          " 11 s GET issues open -> current"
        ],
        "counts": "3 issues · ,2 open",
        "rows": "#12 #11"
      }
    },
    {
      "view": "panel",
      "fault": "never answered",
      "closed": {
        "asked": [
          "  0 s GET issues closed -> never answered",
          " 10 s given up: GET issues closed"
        ],
        "counts": "3 issues · ,1 closed",
        "notice": "The server did not answer.",
        "retry": "ready"
      },
      "open_again": {
        "asked": [
          " 11 s GET issues open -> current"
        ],
        "counts": "3 issues · ,2 open",
        "rows": "#12 #11"
      }
    }
  ],
  "another filter is chosen while Load more is on its way": [
    {
      "view": "page",
      "chosen": {
        "asked": [
          "  0 s GET issues open after #61 -> never answered",
          "  0 s given up: GET issues open after #61",
          "  0 s GET issues closed -> never answered"
        ],
        "tabs": "Open 150 · Closed 1 · All 151",
        "rows": "18, #160 to #143"
      }
    },
    {
      "view": "panel",
      "chosen": {
        "asked": [
          "  0 s GET issues open after #61 -> never answered",
          "  0 s given up: GET issues open after #61",
          "  0 s GET issues closed -> never answered"
        ],
        "counts": "151 issues · ,150 open",
        "rows": "100, #160 to #61"
      }
    }
  ],
  "a saved list holds no closed issues": [
    {
      "view": "page",
      "github_counts": 1,
      "closed": {
        "asked": [
          "  0 s GET issues closed -> current"
        ],
        "tabs": "Open 2 · Closed 1 · All 3",
        "in_place_of_rows": "No issues saved yet. Refresh to fetch from GitHub."
      }
    },
    {
      "view": "page",
      "github_counts": 0,
      "closed": {
        "asked": [
          "  0 s GET issues closed -> current"
        ],
        "tabs": "Open 2 · Closed 0 · All 2",
        "in_place_of_rows": "No closed issues."
      }
    },
    {
      "view": "panel",
      "github_counts": 1,
      "closed": {
        "asked": [
          "  0 s GET issues closed -> current"
        ],
        "counts": "3 issues · ,1 closed",
        "in_place_of_rows": "No issues saved yet. Refresh to fetch from GitHub."
      }
    },
    {
      "view": "panel",
      "github_counts": 0,
      "closed": {
        "asked": [
          "  0 s GET issues closed -> current"
        ],
        "counts": "2 issues · ,0 closed",
        "in_place_of_rows": "No closed issues."
      }
    }
  ],
  "a filter over closed issues not all saved": [
    {
      "github_counts": 3,
      "saved": 0,
      "label": "docs",
      "chosen": {
        "asked": [
          "  0 s GET issues closed labelled docs -> current"
        ],
        "tabs": "Open 2 · Closed 3 · All 5",
        "in_place_of_rows": "No issues saved yet. Refresh to fetch from GitHub."
      }
    },
    {
      "github_counts": 3,
      "saved": 1,
      "label": "docs",
      "chosen": {
        "asked": [
          "  0 s GET issues closed labelled docs -> current"
        ],
        "tabs": "Open 2 · Closed 3 · All 5",
        "in_place_of_rows": "No issues fetched so far match the current filters.Clear filters"
      }
    },
    {
      "github_counts": 3,
      "saved": 1,
      "label": "bug",
      "chosen": {
        "asked": [
          "  0 s GET issues closed labelled bug -> current"
        ],
        "counts": "1+ matching issues",
        "tabs": "Open 2 · Closed 3 · All 5",
        "rows": "#9"
      }
    },
    {
      "github_counts": 3,
      "saved": 3,
      "label": "docs",
      "chosen": {
        "asked": [
          "  0 s GET issues closed labelled docs -> current"
        ],
        "counts": "0 matching issues",
        "tabs": "Open 2 · Closed 3 · All 5",
        "in_place_of_rows": "No issues match the current filters.Clear filters"
      }
    }
  ],
  "a poll brings no answer while the list waits for its job": {
    "waiting": {
      "asked": [
        "  0 s GET issues open -> absent",
        "  0 s POST issues-refresh by itself -> started",
        "1.5 s GET issues open -> pending"
      ],
      "counts": "Refreshing…",
      "loading_rows": true
    },
    "failed": {
      "asked": [
        "  3 s GET issues open -> refused"
      ],
      "notice": "The server did not answer.",
      "retry": "ready"
    }
  },
  "the view is closed while a read is on its way": [
    {
      "view": "page",
      "closed": {
        "asked": [
          "  0 s given up: GET issues open"
        ]
      }
    },
    {
      "view": "panel",
      "closed": {
        "asked": [
          "  0 s given up: GET issues open"
        ]
      }
    }
  ],
  "the saved data is reset while a read is on its way": [
    {
      "view": "page",
      "reset": {
        "asked": [
          "  0 s the saved data is cleared",
          "  0 s given up: GET issues open",
          "  0 s POST issues-refresh by the reader -> started"
        ],
        "counts": "Refreshing…",
        "loading_rows": true
      },
      "at_last": {
        "asked": [
          "1.5 s GET issues open -> pending",
          "  3 s GET issues open -> current"
        ],
        "tabs": "Open 2 · Closed 1 · All 3",
        "rows": "#12 #11"
      }
    },
    {
      "view": "panel",
      "reset": {
        "asked": [
          "  0 s the saved data is cleared",
          "  0 s given up: GET issues open",
          "  0 s POST issues-refresh by the reader -> started"
        ],
        "in_place_of_rows": "Fetching issues…"
      },
      "at_last": {
        "asked": [
          "1.5 s GET issues open -> pending",
          "  3 s GET issues open -> current"
        ],
        "counts": "3 issues · ,2 open",
        "rows": "#12 #11"
      }
    }
  ],
  "the saved data is reset while the panel is not shown": {
    "reset": {
      "asked": [
        "  0 s the saved data is cleared"
      ],
      "in_place_of_rows": "Fetching issues…"
    },
    "shown": {
      "asked": [
        "  0 s GET issues open -> absent",
        "  0 s POST issues-refresh by itself -> started"
      ],
      "in_place_of_rows": "Fetching issues…"
    },
    "at_last": {
      "asked": [
        "1.5 s GET issues open -> pending",
        "  3 s GET issues open -> current"
      ],
      "counts": "3 issues · ,2 open",
      "rows": "#12 #11"
    }
  }
}
? 0
```

## What a Failed Read Leaves Once an Ask Ends

An ask that is answered, or that fails, says nothing of what a read could not read.
The rows of the filter before stay off the page under one whose own read failed until
that read is answered, and its count with them, as when the list’s own ask arrives after
its reader picked a label.
Load more that brought no answer is made again after an answered ask.
Once a read has failed, a job the answer before it named is not taken to run, so a
Refresh that fails after it leaves its Retry ready.

```console
$ node tests/dom/github-issues-unanswered-session.js meanwhile
{
  "Load more brings no answer, and then an ask is answered": [
    {
      "view": "page",
      "failed": {
        "asked": [
          "  0 s GET issues open after #161 -> answered 500"
        ],
        "tabs": "Open 250 · Closed 1 · All 251",
        "notice": "The list could not be loaded. Showing the issues last loaded.",
        "retry": "ready",
        "rows": "18, #260 to #243"
      },
      "at_last": {
        "asked": [
          "  0 s POST issues-refresh by the reader -> started",
          "1.5 s GET issues open after #161 -> current"
        ],
        "counts": "Refreshing…",
        "tabs": "Open 250 · Closed 1 · All 251",
        "rows": "18, #260 to #243"
      }
    },
    {
      "view": "panel",
      "failed": {
        "asked": [
          "  0 s GET issues open after #161 -> answered 500"
        ],
        "counts": "251 issues · ,250 open",
        "notice": "The list could not be loaded. Showing the issues last loaded.",
        "retry": "ready",
        "rows": "100, #260 to #161"
      },
      "at_last": {
        "asked": [
          "  0 s POST issues-refresh by the reader -> started",
          "1.5 s GET issues open after #161 -> current"
        ],
        "counts": "251 issues · ,250 open",
        "rows": "200, #260 to #61"
      }
    }
  ],
  "an ask ends after a filter's read brought no answer": [
    {
      "view": "page",
      "ask": "answered",
      "closed": {
        "asked": [
          "  0 s GET issues closed -> answered 500"
        ],
        "tabs": "Open 2 · Closed 1 · All 3",
        "notice": "The list could not be loaded.",
        "retry": "ready"
      },
      "asked": {
        "asked": [
          "  0 s POST issues-refresh by the reader -> started"
        ],
        "counts": "Refreshing…",
        "tabs": "Open 2 · Closed 1 · All 3",
        "loading_rows": true
      },
      "read": {
        "asked": [
          "1.5 s GET issues closed -> current",
          "  3 s GET issues closed -> current"
        ],
        "tabs": "Open 2 · Closed 1 · All 3",
        "rows": "#9"
      }
    },
    {
      "view": "page",
      "ask": "fails",
      "closed": {
        "asked": [
          "  0 s GET issues closed -> answered 500"
        ],
        "tabs": "Open 2 · Closed 1 · All 3",
        "notice": "The list could not be loaded.",
        "retry": "ready"
      },
      "asked": {
        "asked": [
          "  0 s POST issues-refresh by the reader -> answered 500"
        ],
        "tabs": "Open 2 · Closed 1 · All 3",
        "notice": "The refresh could not be started.",
        "retry": "ready"
      },
      "read": {
        "asked": [
          "  3 s GET issues closed -> current"
        ],
        "tabs": "Open 2 · Closed 1 · All 3",
        "rows": "#9"
      }
    },
    {
      "view": "panel",
      "ask": "answered",
      "closed": {
        "asked": [
          "  0 s GET issues closed -> answered 500"
        ],
        "counts": "3 issues · ,1 closed",
        "notice": "The list could not be loaded.",
        "retry": "ready"
      },
      "asked": {
        "asked": [
          "  0 s POST issues-refresh by the reader -> started"
        ],
        "counts": "3 issues · ,1 closed",
        "in_place_of_rows": "Fetching issues…"
      },
      "read": {
        "asked": [
          "1.5 s GET issues closed -> current",
          "  3 s GET issues closed -> current"
        ],
        "counts": "3 issues · ,1 closed",
        "rows": "#9"
      }
    },
    {
      "view": "panel",
      "ask": "fails",
      "closed": {
        "asked": [
          "  0 s GET issues closed -> answered 500"
        ],
        "counts": "3 issues · ,1 closed",
        "notice": "The list could not be loaded.",
        "retry": "ready"
      },
      "asked": {
        "asked": [
          "  0 s POST issues-refresh by the reader -> answered 500"
        ],
        "counts": "3 issues · ,1 closed",
        "notice": "The refresh could not be started.",
        "retry": "ready"
      },
      "read": {
        "asked": [
          "  3 s GET issues closed -> current"
        ],
        "counts": "3 issues · ,1 closed",
        "rows": "#9"
      }
    }
  ],
  "a third filter is chosen after another filter's read brought no answer": {
    "stories": [
      {
        "view": "page",
        "closed": {
          "asked": [
            "  0 s GET issues closed -> answered 500"
          ],
          "tabs": "Open 2 · Closed 1 · All 3",
          "notice": "The list could not be loaded.",
          "retry": "ready"
        },
        "while_loading_all": {
          "asked": [
            "  0 s GET issues all -> current"
          ],
          "tabs": "Open 2 · Closed 1 · All 3",
          "notice": "The list could not be loaded.",
          "retry": "ready"
        },
        "all_loaded": {
          "asked": [
            "  2 s the answer arrives: GET issues all"
          ],
          "tabs": "Open 2 · Closed 1 · All 3",
          "rows": "#12 #11 #9"
        }
      },
      {
        "view": "panel",
        "closed": {
          "asked": [
            "  0 s GET issues closed -> answered 500"
          ],
          "counts": "3 issues · ,1 closed",
          "notice": "The list could not be loaded.",
          "retry": "ready"
        },
        "while_loading_all": {
          "asked": [
            "  0 s GET issues all -> current"
          ],
          "counts": "3 issues · ,1 closed",
          "notice": "The list could not be loaded.",
          "retry": "ready"
        },
        "all_loaded": {
          "asked": [
            "  2 s the answer arrives: GET issues all"
          ],
          "counts": "3 issues · ,2 open",
          "rows": "#12 #11 #9"
        }
      }
    ],
    "labelled": {
      "closed_before_label": {
        "asked": [
          "  0 s GET issues closed -> answered 500"
        ],
        "tabs": "Open 2 · Closed 1 · All 3",
        "notice": "The list could not be loaded.",
        "retry": "ready"
      },
      "while_loading_label": {
        "asked": [
          "  0 s GET issues closed labelled bug -> current"
        ],
        "tabs": "Open 2 · Closed 1 · All 3",
        "notice": "The list could not be loaded.",
        "retry": "ready"
      },
      "label_loaded": {
        "asked": [
          "  2 s the answer arrives: GET issues closed labelled bug"
        ],
        "counts": "1 matching issue",
        "tabs": "Open 2 · Closed 1 · All 3",
        "rows": "#9"
      }
    }
  },
  "a label's read brings no answer while the list's own ask is on its way": {
    "opened": {
      "asked": [
        "  0 s GET issues open -> stale",
        "  0 s POST issues-refresh by itself -> started"
      ],
      "counts": "Refreshing…",
      "tabs": "Open 2 · Closed 1 · All 3",
      "rows": "#12 #11"
    },
    "labelled": {
      "asked": [
        "  0 s GET issues open labelled bug -> answered 500"
      ],
      "counts": "Refreshing…",
      "tabs": "Open 2 · Closed 1 · All 3",
      "notice": "The list could not be loaded.",
      "retry": "waiting",
      "loading_rows": true
    },
    "answered": {
      "asked": [
        "  1 s the answer arrives: POST issues-refresh by itself"
      ],
      "counts": "Refreshing…",
      "tabs": "Open 2 · Closed 1 · All 3",
      "loading_rows": true
    },
    "read": {
      "asked": [
        "2.5 s GET issues open labelled bug -> stale"
      ],
      "counts": "2 matching issues·Refreshing…",
      "tabs": "Open 2 · Closed 1 · All 3",
      "rows": "#12 #11"
    }
  },
  "a poll and then the reader's Refresh bring no answer while a job runs": [
    {
      "view": "page",
      "polled": {
        "asked": [
          "1.5 s GET issues open -> answered 500"
        ],
        "tabs": "Open 2 · Closed 1 · All 3",
        "notice": "The list could not be loaded. Showing the issues last loaded.",
        "retry": "ready",
        "rows": "#12 #11"
      },
      "failed": {
        "asked": [
          "  2 s POST issues-refresh by the reader -> answered 500"
        ],
        "tabs": "Open 2 · Closed 1 · All 3",
        "notice": "The refresh could not be started. Showing the issues last loaded.",
        "retry": "ready",
        "rows": "#12 #11"
      }
    },
    {
      "view": "panel",
      "polled": {
        "asked": [
          "1.5 s GET issues open -> answered 500"
        ],
        "counts": "3 issues · ,2 open",
        "notice": "The list could not be loaded. Showing the issues last loaded.",
        "retry": "ready",
        "rows": "#12 #11"
      },
      "failed": {
        "asked": [
          "  2 s POST issues-refresh by the reader -> answered 500"
        ],
        "counts": "3 issues · ,2 open",
        "notice": "The refresh could not be started. Showing the issues last loaded.",
        "retry": "ready",
        "rows": "#12 #11"
      }
    }
  ]
}
? 0
```
