---
cwd: ../..
sandbox: false
---
# Golden Test: When the Issues List Reads and Asks Again

What the `/issues` page and the Issues panel send after a request of their own brought
no answer, or GitHub none, and when.
`cli-ui-github-issues-unanswered.tryscript.md` shows what the two then say, in the same
session.
Each scene is what the server was asked since the scene before, at the second it
was asked or given up, and what the view then shows.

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
        "tabs": "Open 2 · Closed 1 · All 3",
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
        "tabs": "Open 2 · Closed 1 · All 3",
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
        "tabs": "Open 2 · Closed 1 · All 3",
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
        "tabs": "Open 2 · Closed 1 · All 3",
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
        "tabs": "Open 2 · Closed 1 · All 3",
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
        "tabs": "Open 2 · Closed 1 · All 3",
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
        "tabs": "Open 2 · Closed 1 · All 3",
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
        "tabs": "Open 2 · Closed 1 · All 3",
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
        "tabs": "Open 2 · Closed 1 · All 3",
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
        "tabs": "Open 2 · Closed 1 · All 3",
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
        "tabs": "Open 2 · Closed 1 · All 3",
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
        "tabs": "Open 2 · Closed 1 · All 3",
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
        "counts": "Refreshing…",
        "tabs": "Open 150 · Closed 1 · All 151",
        "rows": "18, #160 to #143"
      },
      "failed": {
        "asked": [
          "1.5 s GET issues open, the first 150 -> refused"
        ],
        "tabs": "Open 150 · Closed 1 · All 151",
        "notice": "The server did not answer. Showing the issues last loaded.",
        "retry": "ready",
        "rows": "18, #160 to #143"
      },
      "pressed": {
        "asked": [
          "  2 s GET issues open, the first 150 -> current"
        ],
        "counts": "Refreshing…",
        "tabs": "Open 150 · Closed 1 · All 151",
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
        "counts": "Refreshing…",
        "tabs": "Open 150 · Closed 1 · All 151",
        "rows": "18, #160 to #143"
      },
      "failed": {
        "asked": [
          "1.5 s GET issues open, the first 150 -> answered 500"
        ],
        "tabs": "Open 150 · Closed 1 · All 151",
        "notice": "The list could not be loaded. Showing the issues last loaded.",
        "retry": "ready",
        "rows": "18, #160 to #143"
      },
      "pressed": {
        "asked": [
          "  2 s GET issues open, the first 150 -> current"
        ],
        "counts": "Refreshing…",
        "tabs": "Open 150 · Closed 1 · All 151",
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
        "counts": "Refreshing…",
        "tabs": "Open 150 · Closed 1 · All 151",
        "rows": "18, #160 to #143"
      },
      "failed": {
        "asked": [
          "1.5 s GET issues open, the first 150 -> answered plugin_error"
        ],
        "tabs": "Open 150 · Closed 1 · All 151",
        "notice": "The list could not be loaded. Showing the issues last loaded.",
        "retry": "ready",
        "rows": "18, #160 to #143"
      },
      "pressed": {
        "asked": [
          "  2 s GET issues open, the first 150 -> current"
        ],
        "counts": "Refreshing…",
        "tabs": "Open 150 · Closed 1 · All 151",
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
        "counts": "Refreshing…",
        "tabs": "Open 150 · Closed 1 · All 151",
        "rows": "18, #160 to #143"
      },
      "failed": {
        "asked": [
          "1.5 s GET issues open, the first 150 -> never answered",
          "11.5 s given up: GET issues open, the first 150"
        ],
        "tabs": "Open 150 · Closed 1 · All 151",
        "notice": "The server did not answer. Showing the issues last loaded.",
        "retry": "ready",
        "rows": "18, #160 to #143"
      },
      "pressed": {
        "asked": [
          " 13 s GET issues open, the first 150 -> current"
        ],
        "counts": "Refreshing…",
        "tabs": "Open 150 · Closed 1 · All 151",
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
        "counts": "Refreshing…",
        "tabs": "Open 150 · Closed 1 · All 151",
        "rows": "18, #160 to #143"
      },
      "failed": {
        "asked": [
          " 10 s given up: GET issues open after #61"
        ],
        "tabs": "Open 150 · Closed 1 · All 151",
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
        "tabs": "Open 150 · Closed 1 · All 151",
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
        "counts": "Refreshing…",
        "tabs": "Open 150 · Closed 1 · All 151",
        "rows": "18, #160 to #143"
      },
      "failed": {
        "asked": [
          " 10 s given up: GET issues open after #61"
        ],
        "tabs": "Open 150 · Closed 1 · All 151",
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
        "tabs": "Open 150 · Closed 1 · All 151",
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
        "tabs": "Open 150 · Closed 1 · All 151",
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
        "tabs": "Open 150 · Closed 1 · All 151",
        "notice": "The server did not answer. Showing the issues last loaded.",
        "retry": "ready",
        "rows": "18, #160 to #143"
      },
      "pressed": {
        "asked": [
          " 14 s given up: GET issues open after #61",
          " 14 s GET issues open after #61 -> current"
        ],
        "tabs": "Open 150 · Closed 1 · All 151",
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
  "a read is on its way when Refresh starts a job": [
    {
      "view": "page",
      "pressed": {
        "asked": [
          "  0 s GET issues closed -> current",
          "  0 s POST issues-refresh by the reader -> started"
        ],
        "counts": "Refreshing…",
        "tabs": "Open 2 · Closed 1 · All 3",
        "rows": "#12 #11"
      },
      "at_last": {
        "asked": [
          "  1 s the answer arrives: GET issues closed",
          "2.5 s GET issues closed -> current",
          "  4 s GET issues closed -> current"
        ],
        "tabs": "Open 2 · Closed 1 · All 3",
        "rows": "#9"
      }
    },
    {
      "view": "panel",
      "pressed": {
        "asked": [
          "  0 s GET issues closed -> current",
          "  0 s POST issues-refresh by the reader -> started"
        ],
        "counts": "3 issues · ,1 closed",
        "rows": "#12 #11"
      },
      "at_last": {
        "asked": [
          "  1 s the answer arrives: GET issues closed",
          "2.5 s GET issues closed -> current",
          "  4 s GET issues closed -> current"
        ],
        "counts": "3 issues · ,1 closed",
        "rows": "#9"
      }
    }
  ],
  "a poll is on its way when Load more is pressed": [
    {
      "view": "page",
      "polled": {
        "asked": [
          "1.5 s GET issues open -> current"
        ],
        "counts": "Refreshing…",
        "tabs": "Open 150 · Closed 1 · All 151",
        "rows": "18, #160 to #143"
      },
      "pressed": {
        "asked": [
          "  2 s given up: GET issues open",
          "  2 s GET issues open after #61 -> current"
        ],
        "counts": "Refreshing…",
        "tabs": "Open 150 · Closed 1 · All 151",
        "rows": "18, #160 to #143"
      },
      "at_last": {
        "asked": [
          "3.5 s GET issues open, the first 150 -> current"
        ],
        "tabs": "Open 150 · Closed 1 · All 151",
        "rows": "18, #160 to #143"
      }
    },
    {
      "view": "panel",
      "polled": {
        "asked": [
          "1.5 s GET issues open -> current"
        ],
        "counts": "151 issues · ,150 open",
        "rows": "100, #160 to #61"
      },
      "pressed": {
        "asked": [
          "  2 s given up: GET issues open",
          "  2 s GET issues open after #61 -> current"
        ],
        "counts": "151 issues · ,150 open",
        "rows": "150, #160 to #11"
      },
      "at_last": {
        "asked": [
          "3.5 s GET issues open, the first 150 -> current"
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
      "fault": "refused",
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
      "view": "page",
      "out_of_sight": "the page is hidden",
      "fault": "never answered",
      "unseen": {
        "asked": [
          " 10 s given up: GET issues open"
        ],
        "notice": "The server did not answer.",
        "retry": "ready"
      },
      "seen": {
        "asked": [
          "3600 s GET issues open -> never answered"
        ],
        "notice": "The server did not answer.",
        "retry": "ready"
      }
    },
    {
      "view": "panel",
      "out_of_sight": "the page is hidden",
      "fault": "refused",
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
      "fault": "never answered",
      "unseen": {
        "asked": [
          " 10 s given up: GET issues open"
        ],
        "notice": "The server did not answer.",
        "retry": "ready"
      },
      "seen": {
        "asked": [
          "3600 s GET issues open -> never answered"
        ],
        "notice": "The server did not answer.",
        "retry": "ready"
      }
    },
    {
      "view": "panel",
      "out_of_sight": "another tab is shown",
      "fault": "refused",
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
    },
    {
      "view": "panel",
      "out_of_sight": "another tab is shown",
      "fault": "never answered",
      "unseen": {
        "asked": [
          " 10 s given up: GET issues open"
        ]
      },
      "seen": {
        "asked": [
          "3600 s GET issues open -> never answered"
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
        "tabs": "Open 2 · Closed 1 · All 3",
        "rows": "#12 #11"
      },
      "an_hour_later": {
        "asked": [],
        "tabs": "Open 2 · Closed 1 · All 3",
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

## When It Asks GitHub Again

A list is owed a refresh from its opening, and from its reader’s Refresh, until an
answer calls it current and names no failure.
A refresh that failed, or could not be asked for, is asked for again a window later, by
the read made then once that is answered.
A rate limit is waited out, and a failure that asking again would not mend waits for the
reader’s own Refresh.
Nothing is asked while nobody looks, or for another filter chosen, and an ask that
starts nothing leaves the rows Load more has brought.

```console
$ node tests/dom/github-issues-unanswered-session.js asks
{
  "GitHub cannot be reached for five minutes": [
    {
      "view": "page",
      "the_list": "is not saved",
      "while_it_cannot": {
        "reads": 15,
        "asks_at_s": "0 61.5 123 184.5 246",
        "notice": "Could not reach GitHub.",
        "retry": "ready"
      },
      "at_last": {
        "reads": 3,
        "asks_at_s": "307.5",
        "tabs": "Open 2 · Closed 1 · All 3",
        "rows": "#12 #11"
      }
    },
    {
      "view": "page",
      "the_list": "is old",
      "while_it_cannot": {
        "reads": 15,
        "asks_at_s": "0 61.5 123 184.5 246",
        "tabs": "Open 2 · Closed 1 · All 3",
        "notice": "Could not reach GitHub.",
        "retry": "ready",
        "rows": "#12 #11"
      },
      "at_last": {
        "reads": 3,
        "asks_at_s": "307.5",
        "tabs": "Open 2 · Closed 1 · All 3",
        "rows": "#12 #11"
      }
    },
    {
      "view": "panel",
      "the_list": "is not saved",
      "while_it_cannot": {
        "reads": 15,
        "asks_at_s": "0 61.5 123 184.5 246",
        "notice": "Could not reach GitHub.",
        "retry": "ready"
      },
      "at_last": {
        "reads": 3,
        "asks_at_s": "307.5",
        "counts": "3 issues · ,2 open",
        "rows": "#12 #11"
      }
    },
    {
      "view": "panel",
      "the_list": "is old",
      "while_it_cannot": {
        "reads": 15,
        "asks_at_s": "0 61.5 123 184.5 246",
        "counts": "3 issues · ,2 open",
        "notice": "Could not reach GitHub.",
        "retry": "ready",
        "rows": "#12 #11"
      },
      "at_last": {
        "reads": 3,
        "asks_at_s": "307.5",
        "counts": "3 issues · ,2 open",
        "rows": "#12 #11"
      }
    }
  ],
  "the ask brings no answer for five minutes": [
    {
      "fault": "refused",
      "while_it_cannot": {
        "reads": 5,
        "asks_at_s": "0 60 120 180 240",
        "notice": "The refresh request failed.",
        "retry": "ready"
      },
      "at_last": {
        "reads": 3,
        "asks_at_s": "300",
        "tabs": "Open 2 · Closed 1 · All 3",
        "rows": "#12 #11"
      }
    },
    {
      "fault": "answered 500",
      "while_it_cannot": {
        "reads": 5,
        "asks_at_s": "0 60 120 180 240",
        "notice": "The refresh could not be started.",
        "retry": "ready"
      },
      "at_last": {
        "reads": 3,
        "asks_at_s": "300",
        "tabs": "Open 2 · Closed 1 · All 3",
        "rows": "#12 #11"
      }
    },
    {
      "fault": "answered plugin_error",
      "while_it_cannot": {
        "reads": 5,
        "asks_at_s": "0 60 120 180 240",
        "notice": "The refresh could not be started.",
        "retry": "ready"
      },
      "at_last": {
        "reads": 3,
        "asks_at_s": "300",
        "tabs": "Open 2 · Closed 1 · All 3",
        "rows": "#12 #11"
      }
    },
    {
      "fault": "never answered",
      "while_it_cannot": {
        "reads": 5,
        "asks_at_s": "0 60 120 180 240",
        "notice": "The refresh request failed.",
        "retry": "ready"
      },
      "at_last": {
        "reads": 3,
        "asks_at_s": "300",
        "tabs": "Open 2 · Closed 1 · All 3",
        "rows": "#12 #11"
      }
    }
  ],
  "the reader refreshes a current list": [
    {
      "but": "GitHub cannot be reached",
      "while_it_cannot": {
        "reads": 15,
        "asks_at_s": "10 71.5 133 194.5 256",
        "tabs": "Open 2 · Closed 1 · All 3",
        "notice": "Could not reach GitHub.",
        "retry": "ready",
        "rows": "#12 #11"
      },
      "at_last": {
        "reads": 3,
        "asks_at_s": "317.5",
        "tabs": "Open 2 · Closed 1 · All 3",
        "rows": "#12 #11"
      }
    },
    {
      "but": "the ask is refused",
      "while_it_cannot": {
        "reads": 5,
        "asks_at_s": "10 70 130 190 250",
        "tabs": "Open 2 · Closed 1 · All 3",
        "notice": "The refresh request failed. Showing the issues last loaded.",
        "retry": "ready",
        "rows": "#12 #11"
      },
      "at_last": {
        "reads": 3,
        "asks_at_s": "310",
        "tabs": "Open 2 · Closed 1 · All 3",
        "rows": "#12 #11"
      }
    }
  ],
  "a list opens after a refresh that failed": [
    {
      "the_list": "is current",
      "opened": {
        "asked": [
          "  0 s GET issues open -> current"
        ],
        "tabs": "Open 2 · Closed 1 · All 3",
        "notice": "Could not reach GitHub.",
        "retry": "ready",
        "rows": "#12 #11"
      },
      "at_last": {
        "reads": 3,
        "asks_at_s": "60",
        "tabs": "Open 2 · Closed 1 · All 3",
        "rows": "#12 #11"
      }
    },
    {
      "the_list": "is not saved",
      "opened": {
        "asked": [
          "  0 s GET issues open -> absent",
          "  0 s POST issues-refresh by itself -> not due",
          "  0 s GET issues open -> 304"
        ],
        "notice": "Could not reach GitHub.",
        "retry": "ready"
      },
      "at_last": {
        "reads": 3,
        "asks_at_s": "60",
        "tabs": "Open 2 · Closed 1 · All 3",
        "rows": "#12 #11"
      }
    },
    {
      "the_list": "is old, and nobody was signed in",
      "opened": {
        "asked": [
          "  0 s GET issues open -> stale",
          "  0 s POST issues-refresh by itself -> started"
        ],
        "counts": "Refreshing…",
        "tabs": "Open 2 · Closed 1 · All 3",
        "notice": "Run gh auth login --hostname github.com to sign in to GitHub.",
        "retry": "waiting",
        "rows": "#12 #11"
      },
      "at_last": {
        "reads": 2,
        "asks_at_s": "",
        "tabs": "Open 2 · Closed 1 · All 3",
        "rows": "#12 #11"
      }
    }
  ],
  "asking again would not mend what failed": [
    {
      "outcome": "gh_missing",
      "ten_minutes": {
        "reads": 3,
        "asks_at_s": "0",
        "notice": "GitHub CLI is not installed."
      },
      "refreshed": {
        "reads": 2,
        "asks_at_s": "600",
        "tabs": "Open 2 · Closed 1 · All 3",
        "rows": "#12 #11"
      }
    },
    {
      "outcome": "not_logged_in",
      "ten_minutes": {
        "reads": 3,
        "asks_at_s": "0",
        "notice": "Run gh auth login --hostname github.com to sign in to GitHub."
      },
      "refreshed": {
        "reads": 2,
        "asks_at_s": "600",
        "tabs": "Open 2 · Closed 1 · All 3",
        "rows": "#12 #11"
      }
    },
    {
      "outcome": "not_found_or_private",
      "ten_minutes": {
        "reads": 3,
        "asks_at_s": "0",
        "notice": "GitHub could not find this repository or grant access to it."
      },
      "refreshed": {
        "reads": 2,
        "asks_at_s": "600",
        "tabs": "Open 2 · Closed 1 · All 3",
        "rows": "#12 #11"
      }
    },
    {
      "outcome": "newer_cache",
      "ten_minutes": {
        "reads": 3,
        "asks_at_s": "0",
        "notice": "Saved GitHub data was written by a newer version of Metabrowser."
      },
      "refreshed": {
        "reads": 2,
        "asks_at_s": "600",
        "tabs": "Open 2 · Closed 1 · All 3",
        "rows": "#12 #11"
      }
    },
    {
      "outcome": "cache_unwritable",
      "ten_minutes": {
        "reads": 3,
        "asks_at_s": "0",
        "notice": "Could not save the GitHub update.",
        "retry": "ready"
      },
      "refreshed": {
        "reads": 2,
        "asks_at_s": "600",
        "tabs": "Open 2 · Closed 1 · All 3",
        "rows": "#12 #11"
      }
    }
  ],
  "GitHub limits the rate": [
    {
      "for_s": 600,
      "until_then": {
        "reads": 3,
        "asks_at_s": "0",
        "tabs": "Open 2 · Closed 1 · All 3",
        "notice": "GitHub rate limit reached. Next attempt after 5:03 PM.",
        "retry": "ready",
        "rows": "#12 #11"
      },
      "once_it_lifts": {
        "reads": 3,
        "asks_at_s": "600",
        "tabs": "Open 2 · Closed 1 · All 3",
        "rows": "#12 #11"
      }
    },
    {
      "for_s": 3456000,
      "until_then": {
        "reads": 3,
        "asks_at_s": "0",
        "tabs": "Open 2 · Closed 1 · All 3",
        "notice": "GitHub rate limit reached. Next attempt after 1/29/27, 5:03 PM.",
        "retry": "ready",
        "rows": "#12 #11"
      },
      "once_it_lifts": {
        "reads": 4,
        "asks_at_s": "3456000",
        "tabs": "Open 2 · Closed 1 · All 3",
        "rows": "#12 #11"
      }
    }
  ],
  "Refresh starts nothing": [
    {
      "meanwhile": "more rows were loaded",
      "pressed": {
        "asked": [
          "  5 s GET issues open after #61 -> current",
          "  5 s POST issues-refresh by the reader -> not due",
          "  5 s GET issues open, the first 150 -> current"
        ],
        "counts": "151 issues · ,150 open",
        "notice": "GitHub rate limit reached. Next attempt after 5:13 PM.",
        "retry": "ready",
        "rows": "150, #160 to #11"
      },
      "at_last": {
        "asked": [],
        "counts": "151 issues · ,150 open",
        "notice": "GitHub rate limit reached. Next attempt after 5:13 PM.",
        "retry": "ready",
        "rows": "150, #160 to #11"
      }
    },
    {
      "meanwhile": "Load more is on its way",
      "pressed": {
        "asked": [
          "  5 s GET issues open after #61 -> current",
          "  5 s POST issues-refresh by the reader -> not due"
        ],
        "counts": "151 issues · ,150 open",
        "notice": "GitHub rate limit reached. Next attempt after 5:13 PM.",
        "retry": "ready",
        "rows": "100, #160 to #61"
      },
      "at_last": {
        "asked": [
          "  6 s the answer arrives: GET issues open after #61",
          "7.5 s GET issues open, the first 150 -> current"
        ],
        "counts": "151 issues · ,150 open",
        "notice": "GitHub rate limit reached. Next attempt after 5:13 PM.",
        "retry": "ready",
        "rows": "150, #160 to #11"
      }
    }
  ],
  "nobody looks once a refresh has failed": [
    {
      "out_of_sight": "the page is hidden",
      "a_window_later": {
        "reads": 3,
        "asks_at_s": "61.5",
        "notice": "Could not reach GitHub.",
        "retry": "ready"
      },
      "unseen": {
        "asked": [],
        "notice": "Could not reach GitHub.",
        "retry": "ready"
      },
      "seen": {
        "asked": [
          "3675 s GET issues open -> 304",
          "3675 s POST issues-refresh by itself -> started",
          "3676.5 s GET issues open -> pending",
          "3678 s GET issues open -> current"
        ],
        "counts": "3 issues · ,2 open",
        "rows": "#12 #11"
      }
    },
    {
      "out_of_sight": "another tab is shown",
      "a_window_later": {
        "reads": 3,
        "asks_at_s": "61.5",
        "notice": "Could not reach GitHub.",
        "retry": "ready"
      },
      "unseen": {
        "asked": []
      },
      "seen": {
        "asked": [
          "3675 s GET issues open -> 304",
          "3675 s POST issues-refresh by itself -> started",
          "3676.5 s GET issues open -> pending",
          "3678 s GET issues open -> current"
        ],
        "counts": "3 issues · ,2 open",
        "rows": "#12 #11"
      }
    }
  ],
  "another filter is chosen": [
    {
      "once": "a refresh has failed",
      "chosen": {
        "asked": [
          " 30 s GET issues closed -> current"
        ],
        "tabs": "Open 2 · Closed 1 · All 3",
        "notice": "Could not reach GitHub.",
        "retry": "ready",
        "rows": "#9"
      }
    },
    {
      "once": "the list has gone stale",
      "chosen": {
        "asked": [
          "600 s GET issues closed -> stale"
        ],
        "tabs": "Open 2 · Closed 1 · All 3",
        "rows": "#9"
      }
    }
  ],
  "nothing is asked while offline, and reconnect recovers at once": {
    "stories": [
      {
        "view": "page",
        "mode": "Work offline",
        "while_offline": {
          "reads": 0,
          "asks_at_s": "",
          "notice": "Could not reach GitHub."
        },
        "reconnected": {
          "asked": [
            "305 s GET issues open -> 304",
            "305 s POST issues-refresh on reconnect -> started",
            "306.5 s GET issues open -> pending",
            "308 s GET issues open -> current"
          ],
          "tabs": "Open 2 · Closed 1 · All 3",
          "rows": "#12 #11"
        }
      },
      {
        "view": "page",
        "mode": "browser offline",
        "while_offline": {
          "reads": 0,
          "asks_at_s": "",
          "notice": "Could not reach GitHub."
        },
        "reconnected": {
          "asked": [
            "305 s GET issues open -> 304",
            "305 s POST issues-refresh on reconnect -> started",
            "306.5 s GET issues open -> pending",
            "308 s GET issues open -> current"
          ],
          "tabs": "Open 2 · Closed 1 · All 3",
          "rows": "#12 #11"
        }
      },
      {
        "view": "panel",
        "mode": "Work offline",
        "while_offline": {
          "reads": 0,
          "asks_at_s": "",
          "notice": "Could not reach GitHub."
        },
        "reconnected": {
          "asked": [
            "305 s GET issues open -> 304",
            "305 s POST issues-refresh on reconnect -> started",
            "306.5 s GET issues open -> pending",
            "308 s GET issues open -> current"
          ],
          "counts": "3 issues · ,2 open",
          "rows": "#12 #11"
        }
      },
      {
        "view": "panel",
        "mode": "browser offline",
        "while_offline": {
          "reads": 0,
          "asks_at_s": "",
          "notice": "Could not reach GitHub."
        },
        "reconnected": {
          "asked": [
            "305 s GET issues open -> 304",
            "305 s POST issues-refresh on reconnect -> started",
            "306.5 s GET issues open -> pending",
            "308 s GET issues open -> current"
          ],
          "counts": "3 issues · ,2 open",
          "rows": "#12 #11"
        }
      }
    ],
    "quick_reconnected": {
      "asked": [
        " 10 s GET issues open -> 304",
        " 10 s POST issues-refresh on reconnect -> started",
        "11.5 s GET issues open -> pending",
        " 13 s GET issues open -> current"
      ],
      "tabs": "Open 2 · Closed 1 · All 3",
      "rows": "#12 #11"
    }
  }
}
? 0
```
