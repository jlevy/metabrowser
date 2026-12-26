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
        "counts": "Refreshing…"
      },
      "at_last": {
        "asked": [
          "23.5 s GET issues open -> pending",
          " 25 s GET issues open -> current"
        ],
        "counts": "2 issues",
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
        "counts": "Refreshing…"
      },
      "at_last": {
        "asked": [
          "23.5 s GET issues open -> pending",
          " 25 s GET issues open -> current"
        ],
        "counts": "2 issues",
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
        "counts": "Refreshing…"
      },
      "at_last": {
        "asked": [
          "23.5 s GET issues open -> pending",
          " 25 s GET issues open -> current"
        ],
        "counts": "2 issues",
        "rows": "#12 #11"
      }
    },
    {
      "view": "page",
      "fault": "never answered",
      "opened": {
        "asked": [
          "  0 s GET issues open -> never answered"
        ]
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
        "counts": "Refreshing…"
      },
      "at_last": {
        "asked": [
          "23.5 s GET issues open -> pending",
          " 25 s GET issues open -> current"
        ],
        "counts": "2 issues",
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
        "counts": "Refreshing…"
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
        "counts": "Refreshing…"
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
        "counts": "Refreshing…"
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
        "counts": "Refreshing…"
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
        "counts": "Refreshing…"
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
        "retry": "waiting"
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
        "counts": "2 issues",
        "rows": "#12 #11"
      },
      "failed": {
        "asked": [
          "  0 s POST issues-refresh by the reader -> refused"
        ],
        "counts": "2 issues",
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
        "counts": "2 issues",
        "rows": "#12 #11"
      },
      "failed": {
        "asked": [
          "  0 s POST issues-refresh by the reader -> answered 500"
        ],
        "counts": "2 issues",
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
        "counts": "2 issues",
        "rows": "#12 #11"
      },
      "failed": {
        "asked": [
          "  0 s POST issues-refresh by the reader -> answered plugin_error"
        ],
        "counts": "2 issues",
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
        "counts": "2 issues",
        "rows": "#12 #11"
      },
      "failed": {
        "asked": [
          "  0 s POST issues-refresh by the reader -> never answered",
          " 10 s given up: POST issues-refresh by the reader"
        ],
        "counts": "2 issues",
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
        "counts": "250 issues",
        "rows": "18, #260 to #243"
      },
      "failed": {
        "asked": [
          "  0 s GET issues open after #161 -> refused"
        ],
        "counts": "250 issues",
        "notice": "The server did not answer. Showing the issues last loaded.",
        "retry": "ready",
        "rows": "18, #260 to #243"
      },
      "pressed": {
        "asked": [
          "  0 s GET issues open after #161 -> current"
        ],
        "counts": "250 issues",
        "rows": "18, #260 to #243"
      },
      "failed_again": {
        "asked": [
          "  0 s GET issues open after #61 -> refused"
        ],
        "counts": "250 issues",
        "notice": "The server did not answer. Showing the issues last loaded.",
        "retry": "ready",
        "rows": "18, #260 to #243"
      },
      "at_last": {
        "asked": [
          "  3 s GET issues open after #61 -> current"
        ],
        "counts": "250 issues",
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
        "counts": "250 issues",
        "rows": "18, #260 to #243"
      },
      "failed": {
        "asked": [
          "  0 s GET issues open after #161 -> answered 500"
        ],
        "counts": "250 issues",
        "notice": "The list could not be loaded. Showing the issues last loaded.",
        "retry": "ready",
        "rows": "18, #260 to #243"
      },
      "pressed": {
        "asked": [
          "  0 s GET issues open after #161 -> current"
        ],
        "counts": "250 issues",
        "rows": "18, #260 to #243"
      },
      "failed_again": {
        "asked": [
          "  0 s GET issues open after #61 -> answered 500"
        ],
        "counts": "250 issues",
        "notice": "The list could not be loaded. Showing the issues last loaded.",
        "retry": "ready",
        "rows": "18, #260 to #243"
      },
      "at_last": {
        "asked": [
          "  3 s GET issues open after #61 -> current"
        ],
        "counts": "250 issues",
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
        "counts": "250 issues",
        "rows": "18, #260 to #243"
      },
      "failed": {
        "asked": [
          "  0 s GET issues open after #161 -> answered plugin_error"
        ],
        "counts": "250 issues",
        "notice": "The list could not be loaded. Showing the issues last loaded.",
        "retry": "ready",
        "rows": "18, #260 to #243"
      },
      "pressed": {
        "asked": [
          "  0 s GET issues open after #161 -> current"
        ],
        "counts": "250 issues",
        "rows": "18, #260 to #243"
      },
      "failed_again": {
        "asked": [
          "  0 s GET issues open after #61 -> answered plugin_error"
        ],
        "counts": "250 issues",
        "notice": "The list could not be loaded. Showing the issues last loaded.",
        "retry": "ready",
        "rows": "18, #260 to #243"
      },
      "at_last": {
        "asked": [
          "  3 s GET issues open after #61 -> current"
        ],
        "counts": "250 issues",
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
        "counts": "250 issues",
        "rows": "18, #260 to #243"
      },
      "failed": {
        "asked": [
          "  0 s GET issues open after #161 -> never answered",
          " 10 s given up: GET issues open after #161"
        ],
        "counts": "250 issues",
        "notice": "The server did not answer. Showing the issues last loaded.",
        "retry": "ready",
        "rows": "18, #260 to #243"
      },
      "pressed": {
        "asked": [
          " 11 s GET issues open after #161 -> current"
        ],
        "counts": "250 issues",
        "rows": "18, #260 to #243"
      },
      "failed_again": {
        "asked": [
          " 11 s GET issues open after #61 -> never answered",
          " 21 s given up: GET issues open after #61"
        ],
        "counts": "250 issues",
        "notice": "The server did not answer. Showing the issues last loaded.",
        "retry": "ready",
        "rows": "18, #260 to #243"
      },
      "at_last": {
        "asked": [
          " 24 s GET issues open after #61 -> current"
        ],
        "counts": "250 issues",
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
        "notice": "The server did not answer.",
        "retry": "ready"
      },
      "open_again": {
        "asked": [
          " 11 s GET issues open -> current"
        ],
        "counts": "2 issues",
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
        "notice": "The list could not be loaded.",
        "retry": "ready"
      },
      "open_again": {
        "asked": [
          " 11 s GET issues open -> current"
        ],
        "counts": "2 issues",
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
        "notice": "The list could not be loaded.",
        "retry": "ready"
      },
      "open_again": {
        "asked": [
          " 11 s GET issues open -> current"
        ],
        "counts": "2 issues",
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
        "notice": "The server did not answer.",
        "retry": "ready"
      },
      "open_again": {
        "asked": [
          " 11 s GET issues open -> current"
        ],
        "counts": "2 issues",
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
        "counts": "150 issues",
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
        "counts": "1 issue",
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
        "counts": "0 issues",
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
  "the saved data is reset while a read is on its way": [
    {
      "view": "page",
      "reset": {
        "asked": [
          "  0 s the saved data is cleared",
          "  0 s given up: GET issues open",
          "  0 s POST issues-refresh by the reader -> started"
        ],
        "counts": "Refreshing…"
      },
      "at_last": {
        "asked": [
          "1.5 s GET issues open -> pending",
          "  3 s GET issues open -> current"
        ],
        "counts": "2 issues",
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

## How Often It Reads Again

A read that brings no answer is followed by another, so one failed poll does not end the
polling and the list is current soon after the server can say so.
Each wait is twice the one before, up to `UNANSWERED_READ_MAX_MS`
(`builtin_plugins/github/operational-requests.js`), and GitHub is asked nothing
meanwhile. A poll waits for Load more to end rather than cut it off.
A hidden page and a panel behind another tab read nothing, and read at once when they
are looked at again; a list with nothing to wait for is not read at all.

```console
$ node tests/dom/github-issues-unanswered-session.js polls
{
  "one poll brings no answer while a job runs": [
    {
      "view": "page",
      "fault": "refused",
      "failed": {
        "asked": [
          "1.5 s GET issues open -> refused"
        ],
        "notice": "The server did not answer.",
        "retry": "ready"
      },
      "at_last": {
        "asked": [
          "4.5 s GET issues open -> pending",
          "  6 s GET issues open -> current"
        ],
        "counts": "2 issues",
        "rows": "#12 #11"
      }
    },
    {
      "view": "page",
      "fault": "answered 500",
      "failed": {
        "asked": [
          "1.5 s GET issues open -> answered 500"
        ],
        "notice": "The list could not be loaded.",
        "retry": "ready"
      },
      "at_last": {
        "asked": [
          "4.5 s GET issues open -> pending",
          "  6 s GET issues open -> current"
        ],
        "counts": "2 issues",
        "rows": "#12 #11"
      }
    },
    {
      "view": "page",
      "fault": "answered plugin_error",
      "failed": {
        "asked": [
          "1.5 s GET issues open -> answered plugin_error"
        ],
        "notice": "The list could not be loaded.",
        "retry": "ready"
      },
      "at_last": {
        "asked": [
          "4.5 s GET issues open -> pending",
          "  6 s GET issues open -> current"
        ],
        "counts": "2 issues",
        "rows": "#12 #11"
      }
    },
    {
      "view": "page",
      "fault": "never answered",
      "failed": {
        "asked": [
          "1.5 s GET issues open -> never answered",
          "11.5 s given up: GET issues open"
        ],
        "notice": "The server did not answer.",
        "retry": "ready"
      },
      "at_last": {
        "asked": [
          "14.5 s GET issues open -> pending",
          " 16 s GET issues open -> current"
        ],
        "counts": "2 issues",
        "rows": "#12 #11"
      }
    },
    {
      "view": "panel",
      "fault": "refused",
      "failed": {
        "asked": [
          "1.5 s GET issues open -> refused"
        ],
        "notice": "The server did not answer.",
        "retry": "ready"
      },
      "at_last": {
        "asked": [
          "4.5 s GET issues open -> pending",
          "  6 s GET issues open -> current"
        ],
        "counts": "3 issues · ,2 open",
        "rows": "#12 #11"
      }
    },
    {
      "view": "panel",
      "fault": "answered 500",
      "failed": {
        "asked": [
          "1.5 s GET issues open -> answered 500"
        ],
        "notice": "The list could not be loaded.",
        "retry": "ready"
      },
      "at_last": {
        "asked": [
          "4.5 s GET issues open -> pending",
          "  6 s GET issues open -> current"
        ],
        "counts": "3 issues · ,2 open",
        "rows": "#12 #11"
      }
    },
    {
      "view": "panel",
      "fault": "answered plugin_error",
      "failed": {
        "asked": [
          "1.5 s GET issues open -> answered plugin_error"
        ],
        "notice": "The list could not be loaded.",
        "retry": "ready"
      },
      "at_last": {
        "asked": [
          "4.5 s GET issues open -> pending",
          "  6 s GET issues open -> current"
        ],
        "counts": "3 issues · ,2 open",
        "rows": "#12 #11"
      }
    },
    {
      "view": "panel",
      "fault": "never answered",
      "failed": {
        "asked": [
          "1.5 s GET issues open -> never answered",
          "11.5 s given up: GET issues open"
        ],
        "notice": "The server did not answer.",
        "retry": "ready"
      },
      "at_last": {
        "asked": [
          "14.5 s GET issues open -> pending",
          " 16 s GET issues open -> current"
        ],
        "counts": "3 issues · ,2 open",
        "rows": "#12 #11"
      }
    }
  ],
  "nothing is answered for five minutes": [
    {
      "view": "page",
      "fault": "refused",
      "while_it_cannot": {
        "reads": 13,
        "asks": 0,
        "seconds_between_them": "3 6 12 24 30 30 30 30 30 30 30 30",
        "notice": "The server did not answer.",
        "retry": "ready"
      },
      "at_last": {
        "asked": [
          "316.5 s GET issues open -> pending",
          "318 s GET issues open -> current"
        ],
        "counts": "2 issues",
        "rows": "#12 #11"
      }
    },
    {
      "view": "page",
      "fault": "answered 500",
      "while_it_cannot": {
        "reads": 13,
        "asks": 0,
        "seconds_between_them": "3 6 12 24 30 30 30 30 30 30 30 30",
        "notice": "The list could not be loaded.",
        "retry": "ready"
      },
      "at_last": {
        "asked": [
          "316.5 s GET issues open -> pending",
          "318 s GET issues open -> current"
        ],
        "counts": "2 issues",
        "rows": "#12 #11"
      }
    },
    {
      "view": "page",
      "fault": "answered plugin_error",
      "while_it_cannot": {
        "reads": 13,
        "asks": 0,
        "seconds_between_them": "3 6 12 24 30 30 30 30 30 30 30 30",
        "notice": "The list could not be loaded.",
        "retry": "ready"
      },
      "at_last": {
        "asked": [
          "316.5 s GET issues open -> pending",
          "318 s GET issues open -> current"
        ],
        "counts": "2 issues",
        "rows": "#12 #11"
      }
    },
    {
      "view": "page",
      "fault": "never answered",
      "while_it_cannot": {
        "reads": 10,
        "asks": 0,
        "seconds_between_them": "3 6 12 24 30 30 30 30 30",
        "notice": "The server did not answer.",
        "retry": "ready"
      },
      "at_last": {
        "asked": [
          "326.5 s GET issues open -> pending",
          "328 s GET issues open -> current"
        ],
        "counts": "2 issues",
        "rows": "#12 #11"
      }
    },
    {
      "view": "panel",
      "fault": "refused",
      "while_it_cannot": {
        "reads": 13,
        "asks": 0,
        "seconds_between_them": "3 6 12 24 30 30 30 30 30 30 30 30",
        "notice": "The server did not answer.",
        "retry": "ready"
      },
      "at_last": {
        "asked": [
          "316.5 s GET issues open -> pending",
          "318 s GET issues open -> current"
        ],
        "counts": "3 issues · ,2 open",
        "rows": "#12 #11"
      }
    },
    {
      "view": "panel",
      "fault": "answered 500",
      "while_it_cannot": {
        "reads": 13,
        "asks": 0,
        "seconds_between_them": "3 6 12 24 30 30 30 30 30 30 30 30",
        "notice": "The list could not be loaded.",
        "retry": "ready"
      },
      "at_last": {
        "asked": [
          "316.5 s GET issues open -> pending",
          "318 s GET issues open -> current"
        ],
        "counts": "3 issues · ,2 open",
        "rows": "#12 #11"
      }
    },
    {
      "view": "panel",
      "fault": "answered plugin_error",
      "while_it_cannot": {
        "reads": 13,
        "asks": 0,
        "seconds_between_them": "3 6 12 24 30 30 30 30 30 30 30 30",
        "notice": "The list could not be loaded.",
        "retry": "ready"
      },
      "at_last": {
        "asked": [
          "316.5 s GET issues open -> pending",
          "318 s GET issues open -> current"
        ],
        "counts": "3 issues · ,2 open",
        "rows": "#12 #11"
      }
    },
    {
      "view": "panel",
      "fault": "never answered",
      "while_it_cannot": {
        "reads": 10,
        "asks": 0,
        "seconds_between_them": "3 6 12 24 30 30 30 30 30",
        "notice": "The server did not answer.",
        "retry": "ready"
      },
      "at_last": {
        "asked": [
          "326.5 s GET issues open -> pending",
          "328 s GET issues open -> current"
        ],
        "counts": "3 issues · ,2 open",
        "rows": "#12 #11"
      }
    }
  ],
  "Refresh is pressed once the server can answer again": [
    {
      "view": "page",
      "fault": "refused",
      "at_last": {
        "asked": [
          "300 s POST issues-refresh by the reader -> joined",
          "301.5 s GET issues open -> pending",
          "303 s GET issues open -> current"
        ],
        "counts": "2 issues",
        "rows": "#12 #11"
      }
    },
    {
      "view": "page",
      "fault": "answered 500",
      "at_last": {
        "asked": [
          "300 s POST issues-refresh by the reader -> joined",
          "301.5 s GET issues open -> pending",
          "303 s GET issues open -> current"
        ],
        "counts": "2 issues",
        "rows": "#12 #11"
      }
    },
    {
      "view": "page",
      "fault": "answered plugin_error",
      "at_last": {
        "asked": [
          "300 s POST issues-refresh by the reader -> joined",
          "301.5 s GET issues open -> pending",
          "303 s GET issues open -> current"
        ],
        "counts": "2 issues",
        "rows": "#12 #11"
      }
    },
    {
      "view": "page",
      "fault": "never answered",
      "at_last": {
        "asked": [
          "300 s POST issues-refresh by the reader -> joined",
          "301.5 s GET issues open -> pending",
          "303 s GET issues open -> current"
        ],
        "counts": "2 issues",
        "rows": "#12 #11"
      }
    },
    {
      "view": "panel",
      "fault": "refused",
      "at_last": {
        "asked": [
          "300 s POST issues-refresh by the reader -> joined",
          "301.5 s GET issues open -> pending",
          "303 s GET issues open -> current"
        ],
        "counts": "3 issues · ,2 open",
        "rows": "#12 #11"
      }
    },
    {
      "view": "panel",
      "fault": "answered 500",
      "at_last": {
        "asked": [
          "300 s POST issues-refresh by the reader -> joined",
          "301.5 s GET issues open -> pending",
          "303 s GET issues open -> current"
        ],
        "counts": "3 issues · ,2 open",
        "rows": "#12 #11"
      }
    },
    {
      "view": "panel",
      "fault": "answered plugin_error",
      "at_last": {
        "asked": [
          "300 s POST issues-refresh by the reader -> joined",
          "301.5 s GET issues open -> pending",
          "303 s GET issues open -> current"
        ],
        "counts": "3 issues · ,2 open",
        "rows": "#12 #11"
      }
    },
    {
      "view": "panel",
      "fault": "never answered",
      "at_last": {
        "asked": [
          "300 s POST issues-refresh by the reader -> joined",
          "301.5 s GET issues open -> pending",
          "303 s GET issues open -> current"
        ],
        "counts": "3 issues · ,2 open",
        "rows": "#12 #11"
      }
    }
  ],
  "a poll brings no answer once more rows were loaded": [
    {
      "view": "page",
      "fault": "refused",
      "grown": {
        "asked": [
          "  0 s GET issues open -> current",
          "  0 s GET issues open after #61 -> current",
          "  0 s POST issues-refresh by the reader -> started"
        ],
        "counts": "150 issues·Refreshing…",
        "rows": "18, #160 to #143"
      },
      "failed": {
        "asked": [
          "1.5 s GET issues open, the first 150 -> refused"
        ],
        "counts": "150 issues",
        "notice": "The server did not answer. Showing the issues last loaded.",
        "retry": "ready",
        "rows": "18, #160 to #143"
      },
      "pressed": {
        "asked": [
          "  2 s GET issues open, the first 150 -> current"
        ],
        "counts": "150 issues·Refreshing…",
        "rows": "18, #160 to #143"
      }
    },
    {
      "view": "page",
      "fault": "answered 500",
      "grown": {
        "asked": [
          "  0 s GET issues open -> current",
          "  0 s GET issues open after #61 -> current",
          "  0 s POST issues-refresh by the reader -> started"
        ],
        "counts": "150 issues·Refreshing…",
        "rows": "18, #160 to #143"
      },
      "failed": {
        "asked": [
          "1.5 s GET issues open, the first 150 -> answered 500"
        ],
        "counts": "150 issues",
        "notice": "The list could not be loaded. Showing the issues last loaded.",
        "retry": "ready",
        "rows": "18, #160 to #143"
      },
      "pressed": {
        "asked": [
          "  2 s GET issues open, the first 150 -> current"
        ],
        "counts": "150 issues·Refreshing…",
        "rows": "18, #160 to #143"
      }
    },
    {
      "view": "page",
      "fault": "answered plugin_error",
      "grown": {
        "asked": [
          "  0 s GET issues open -> current",
          "  0 s GET issues open after #61 -> current",
          "  0 s POST issues-refresh by the reader -> started"
        ],
        "counts": "150 issues·Refreshing…",
        "rows": "18, #160 to #143"
      },
      "failed": {
        "asked": [
          "1.5 s GET issues open, the first 150 -> answered plugin_error"
        ],
        "counts": "150 issues",
        "notice": "The list could not be loaded. Showing the issues last loaded.",
        "retry": "ready",
        "rows": "18, #160 to #143"
      },
      "pressed": {
        "asked": [
          "  2 s GET issues open, the first 150 -> current"
        ],
        "counts": "150 issues·Refreshing…",
        "rows": "18, #160 to #143"
      }
    },
    {
      "view": "page",
      "fault": "never answered",
      "grown": {
        "asked": [
          "  0 s GET issues open -> current",
          "  0 s GET issues open after #61 -> current",
          "  0 s POST issues-refresh by the reader -> started"
        ],
        "counts": "150 issues·Refreshing…",
        "rows": "18, #160 to #143"
      },
      "failed": {
        "asked": [
          "1.5 s GET issues open, the first 150 -> never answered",
          "11.5 s given up: GET issues open, the first 150"
        ],
        "counts": "150 issues",
        "notice": "The server did not answer. Showing the issues last loaded.",
        "retry": "ready",
        "rows": "18, #160 to #143"
      },
      "pressed": {
        "asked": [
          " 13 s GET issues open, the first 150 -> current"
        ],
        "counts": "150 issues·Refreshing…",
        "rows": "18, #160 to #143"
      }
    },
    {
      "view": "panel",
      "fault": "refused",
      "grown": {
        "asked": [
          "  0 s GET issues open -> current",
          "  0 s GET issues open after #61 -> current",
          "  0 s POST issues-refresh by the reader -> started"
        ],
        "counts": "151 issues · ,150 open",
        "rows": "150, #160 to #11"
      },
      "failed": {
        "asked": [
          "1.5 s GET issues open, the first 150 -> refused"
        ],
        "counts": "151 issues · ,150 open",
        "notice": "The server did not answer. Showing the issues last loaded.",
        "retry": "ready",
        "rows": "150, #160 to #11"
      },
      "pressed": {
        "asked": [
          "  2 s GET issues open, the first 150 -> current"
        ],
        "counts": "151 issues · ,150 open",
        "rows": "150, #160 to #11"
      }
    },
    {
      "view": "panel",
      "fault": "answered 500",
      "grown": {
        "asked": [
          "  0 s GET issues open -> current",
          "  0 s GET issues open after #61 -> current",
          "  0 s POST issues-refresh by the reader -> started"
        ],
        "counts": "151 issues · ,150 open",
        "rows": "150, #160 to #11"
      },
      "failed": {
        "asked": [
          "1.5 s GET issues open, the first 150 -> answered 500"
        ],
        "counts": "151 issues · ,150 open",
        "notice": "The list could not be loaded. Showing the issues last loaded.",
        "retry": "ready",
        "rows": "150, #160 to #11"
      },
      "pressed": {
        "asked": [
          "  2 s GET issues open, the first 150 -> current"
        ],
        "counts": "151 issues · ,150 open",
        "rows": "150, #160 to #11"
      }
    },
    {
      "view": "panel",
      "fault": "answered plugin_error",
      "grown": {
        "asked": [
          "  0 s GET issues open -> current",
          "  0 s GET issues open after #61 -> current",
          "  0 s POST issues-refresh by the reader -> started"
        ],
        "counts": "151 issues · ,150 open",
        "rows": "150, #160 to #11"
      },
      "failed": {
        "asked": [
          "1.5 s GET issues open, the first 150 -> answered plugin_error"
        ],
        "counts": "151 issues · ,150 open",
        "notice": "The list could not be loaded. Showing the issues last loaded.",
        "retry": "ready",
        "rows": "150, #160 to #11"
      },
      "pressed": {
        "asked": [
          "  2 s GET issues open, the first 150 -> current"
        ],
        "counts": "151 issues · ,150 open",
        "rows": "150, #160 to #11"
      }
    },
    {
      "view": "panel",
      "fault": "never answered",
      "grown": {
        "asked": [
          "  0 s GET issues open -> current",
          "  0 s GET issues open after #61 -> current",
          "  0 s POST issues-refresh by the reader -> started"
        ],
        "counts": "151 issues · ,150 open",
        "rows": "150, #160 to #11"
      },
      "failed": {
        "asked": [
          "1.5 s GET issues open, the first 150 -> never answered",
          "11.5 s given up: GET issues open, the first 150"
        ],
        "counts": "151 issues · ,150 open",
        "notice": "The server did not answer. Showing the issues last loaded.",
        "retry": "ready",
        "rows": "150, #160 to #11"
      },
      "pressed": {
        "asked": [
          " 13 s GET issues open, the first 150 -> current"
        ],
        "counts": "151 issues · ,150 open",
        "rows": "150, #160 to #11"
      }
    }
  ],
  "Load more is not answered while a job runs": [
    {
      "view": "page",
      "meanwhile": "the next poll comes due",
      "waited_for": {
        "asked": [
          "  0 s GET issues open after #61 -> never answered"
        ],
        "counts": "150 issues·Refreshing…",
        "rows": "18, #160 to #143"
      },
      "failed": {
        "asked": [
          " 10 s given up: GET issues open after #61"
        ],
        "counts": "150 issues",
        "notice": "The server did not answer. Showing the issues last loaded.",
        "retry": "ready",
        "rows": "18, #160 to #143"
      },
      "at_last": {
        "asked": [
          " 13 s GET issues open after #61 -> current",
          "14.5 s GET issues open, the first 150 -> current",
          " 16 s GET issues open, the first 150 -> 304",
          "17.5 s GET issues open, the first 150 -> current"
        ],
        "counts": "150 issues",
        "rows": "18, #160 to #143"
      }
    },
    {
      "view": "panel",
      "meanwhile": "the next poll comes due",
      "waited_for": {
        "asked": [
          "  0 s GET issues open after #61 -> never answered"
        ],
        "counts": "151 issues · ,150 open",
        "rows": "100, #160 to #61"
      },
      "failed": {
        "asked": [
          " 10 s given up: GET issues open after #61"
        ],
        "counts": "151 issues · ,150 open",
        "notice": "The server did not answer. Showing the issues last loaded.",
        "retry": "ready",
        "rows": "100, #160 to #61"
      },
      "at_last": {
        "asked": [
          " 13 s GET issues open after #61 -> current",
          "14.5 s GET issues open, the first 150 -> current",
          " 16 s GET issues open, the first 150 -> 304",
          "17.5 s GET issues open, the first 150 -> current"
        ],
        "counts": "151 issues · ,150 open",
        "rows": "150, #160 to #11"
      }
    },
    {
      "view": "page",
      "meanwhile": "Refresh is pressed",
      "waited_for": {
        "asked": [
          "  0 s GET issues open after #61 -> never answered",
          "  0 s POST issues-refresh by the reader -> joined"
        ],
        "counts": "150 issues·Refreshing…",
        "rows": "18, #160 to #143"
      },
      "failed": {
        "asked": [
          " 10 s given up: GET issues open after #61"
        ],
        "counts": "150 issues",
        "notice": "The server did not answer. Showing the issues last loaded.",
        "retry": "ready",
        "rows": "18, #160 to #143"
      },
      "at_last": {
        "asked": [
          " 13 s GET issues open after #61 -> current",
          "14.5 s GET issues open, the first 150 -> current",
          " 16 s GET issues open, the first 150 -> 304",
          "17.5 s GET issues open, the first 150 -> current"
        ],
        "counts": "150 issues",
        "rows": "18, #160 to #143"
      }
    },
    {
      "view": "panel",
      "meanwhile": "the page is hidden, and shown again",
      "waited_for": {
        "asked": [
          "  0 s GET issues open after #61 -> never answered"
        ],
        "counts": "151 issues · ,150 open",
        "rows": "100, #160 to #61"
      },
      "failed": {
        "asked": [
          " 10 s given up: GET issues open after #61"
        ],
        "counts": "151 issues · ,150 open",
        "notice": "The server did not answer. Showing the issues last loaded.",
        "retry": "ready",
        "rows": "100, #160 to #61"
      },
      "at_last": {
        "asked": [
          " 13 s GET issues open after #61 -> current",
          "14.5 s GET issues open, the first 150 -> current",
          " 16 s GET issues open, the first 150 -> 304",
          "17.5 s GET issues open, the first 150 -> current"
        ],
        "counts": "151 issues · ,150 open",
        "rows": "150, #160 to #11"
      }
    }
  ],
  "Retry is pressed while the list reads again by itself": [
    {
      "view": "page",
      "failed": "the first read",
      "reading": {
        "asked": [
          "  0 s GET issues open -> never answered",
          " 10 s given up: GET issues open",
          " 13 s GET issues open -> never answered"
        ],
        "notice": "The server did not answer.",
        "retry": "ready"
      },
      "pressed": {
        "asked": [
          " 14 s given up: GET issues open",
          " 14 s GET issues open -> current"
        ],
        "counts": "150 issues",
        "rows": "18, #160 to #143"
      }
    },
    {
      "view": "page",
      "failed": "Load more",
      "reading": {
        "asked": [
          "  0 s GET issues open -> current",
          "  0 s GET issues open after #61 -> never answered",
          " 10 s given up: GET issues open after #61",
          " 13 s GET issues open after #61 -> never answered"
        ],
        "counts": "150 issues",
        "notice": "The server did not answer. Showing the issues last loaded.",
        "retry": "ready",
        "rows": "18, #160 to #143"
      },
      "pressed": {
        "asked": [
          " 14 s given up: GET issues open after #61",
          " 14 s GET issues open after #61 -> current"
        ],
        "counts": "150 issues",
        "rows": "18, #160 to #143"
      }
    },
    {
      "view": "panel",
      "failed": "the first read",
      "reading": {
        "asked": [
          "  0 s GET issues open -> never answered",
          " 10 s given up: GET issues open",
          " 13 s GET issues open -> never answered"
        ],
        "notice": "The server did not answer.",
        "retry": "ready"
      },
      "pressed": {
        "asked": [
          " 14 s given up: GET issues open",
          " 14 s GET issues open -> current"
        ],
        "counts": "151 issues · ,150 open",
        "rows": "100, #160 to #61"
      }
    },
    {
      "view": "panel",
      "failed": "Load more",
      "reading": {
        "asked": [
          "  0 s GET issues open -> current",
          "  0 s GET issues open after #61 -> never answered",
          " 10 s given up: GET issues open after #61",
          " 13 s GET issues open after #61 -> never answered"
        ],
        "counts": "151 issues · ,150 open",
        "notice": "The server did not answer. Showing the issues last loaded.",
        "retry": "ready",
        "rows": "100, #160 to #61"
      },
      "pressed": {
        "asked": [
          " 14 s given up: GET issues open after #61",
          " 14 s GET issues open after #61 -> current"
        ],
        "counts": "151 issues · ,150 open",
        "rows": "150, #160 to #11"
      }
    }
  ],
  "nothing is answered while nobody looks": [
    {
      "view": "page",
      "out_of_sight": "the page is hidden",
      "unseen": {
        "asked": [],
        "notice": "The server did not answer.",
        "retry": "ready"
      },
      "seen": {
        "asked": [
          "3600 s GET issues open -> refused"
        ],
        "notice": "The server did not answer.",
        "retry": "ready"
      }
    },
    {
      "view": "panel",
      "out_of_sight": "the page is hidden",
      "unseen": {
        "asked": [],
        "notice": "The server did not answer.",
        "retry": "ready"
      },
      "seen": {
        "asked": [
          "3600 s GET issues open -> refused"
        ],
        "notice": "The server did not answer.",
        "retry": "ready"
      }
    },
    {
      "view": "panel",
      "out_of_sight": "another tab is shown",
      "unseen": {
        "asked": []
      },
      "seen": {
        "asked": [
          "3600 s GET issues open -> refused"
        ],
        "notice": "The server did not answer.",
        "retry": "ready"
      }
    }
  ],
  "a list with nothing to wait for": [
    {
      "view": "page",
      "opened": {
        "asked": [
          "  0 s GET issues open -> current"
        ],
        "counts": "2 issues",
        "rows": "#12 #11"
      },
      "an_hour_later": {
        "asked": [],
        "counts": "2 issues",
        "rows": "#12 #11"
      }
    },
    {
      "view": "panel",
      "opened": {
        "asked": [
          "  0 s GET issues open -> current"
        ],
        "counts": "3 issues · ,2 open",
        "rows": "#12 #11"
      },
      "an_hour_later": {
        "asked": [],
        "counts": "3 issues · ,2 open",
        "rows": "#12 #11"
      }
    }
  ]
}
? 0
```
