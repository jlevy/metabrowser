---
cwd: ../..
sandbox: false
env:
  TZ: "UTC"
---
# Golden Test: A Pull Request’s Changed Files as a Tree

Expanding a row of the Pulls tab shows the pull request’s changed files as a tree, built
from the list `GET /api/plugin/github/pull-files` answers and never from hydrated diff
documents. This browserless session loads the production
`builtin_plugins/github/pull-files-tree.js` over the shell’s changed-files tree
(`static/changed-files-tree.js`), which a diff’s Diff summary draws too, with
`pulls-panel.js` for the words a failed refresh is given, and plays answers the route
gave while a fake `gh` replayed full-size pages, recorded in
`tests/fixtures/github-pull-files-responses.json`. A folder row ends with the line
counts of every file under it, rolled up, whether it is open or closed.
Each row’s counts are written as the row writes them (`changeStats`), a total of zero
left out and a row of no lines “0 lines” (mb-ox6a).

`a list fills page by page` is pull request 106’s first list, read between its pages:
each step says the window the tree asked for, which is past the rows it holds while the
same list fills, the honest count, with the pages GitHub’s `Link` header counted, and
the rows. A folder whose only child is a folder is one row, `src/app/plugins/github`,
until the third page brings `src/app/views` and the chain splits.
How folders start is decided by the list’s size, the pages GitHub counted included: open
under the threshold, and only the top level over it.
A reader’s toggle of a chain row opens or closes every folder in it, and the file a page
shows is revealed and marked current.
A path is the identity, with its characters intact, and the name is the server’s
display, with control and invisible characters shown as U+FFFD. The other stories are
each kind of list and each way a refresh can end, and `invariants` are the relations
`tests/test_github_pull_files_tree_session.py` holds.
`a stale list's rows are never covered by progress` is what the tree says while a stale
list it shows refreshes: no line about being stale, `refreshing`, which the paint shows
by breathing the names, and the spinner’s `loading` only for a list with no rows yet.

```console
$ node tests/dom/github-pull-files-tree-session.js
{
  "stories": {
    "a list fills page by page": [
      {
        "answer": "absent",
        "asked": "number=106&offset=0",
        "window": "offset 0, 0 rows",
        "changed": false,
        "status": "absent",
        "reason": "not_cached",
        "count": null,
        "capped": false,
        "truncated": false,
        "failure": null,
        "says": null,
        "rows": []
      },
      {
        "answer": "filling 0",
        "asked": "number=106&offset=0",
        "window": "offset 0, 0 rows",
        "changed": false,
        "status": "pending",
        "reason": null,
        "count": null,
        "capped": false,
        "truncated": false,
        "failure": null,
        "says": null,
        "rows": []
      },
      {
        "answer": "filling 1",
        "asked": "number=106&offset=0",
        "window": "offset 0, 100 rows",
        "changed": true,
        "status": "filling",
        "reason": null,
        "count": "100 files so far, 1 of 3 pages",
        "capped": false,
        "truncated": false,
        "failure": null,
        "says": null,
        "rows": [
          "v assets/ (1) 0 lines",
          "  M logo.png 0 lines",
          "v docs/ (2) +3 −12",
          "  R guide.md (from docs/old-guide.md) +3",
          "  D removed.md −12",
          "v src/app/plugins/github/ (96) +384 −192",
          "  M mod_000.py +4 −2",
          "  M mod_001.py +4 −2",
          "  M mod_002.py +4 −2",
          "  … 91 more",
          "  M mod_094.py +4 −2",
          "  M mod_095.py +4 −2",
          "M README.md +2 −1"
        ]
      },
      {
        "answer": "filling 2",
        "asked": "number=106&offset=100",
        "window": "offset 100, 100 rows",
        "changed": true,
        "status": "filling",
        "reason": null,
        "count": "200 files so far, 2 of 3 pages",
        "capped": false,
        "truncated": false,
        "failure": null,
        "says": null,
        "rows": [
          "v assets/ (1) 0 lines",
          "  M logo.png 0 lines",
          "v docs/ (2) +3 −12",
          "  R guide.md (from docs/old-guide.md) +3",
          "  D removed.md −12",
          "v src/app/plugins/github/ (196) +784 −392",
          "  M mod_000.py +4 −2",
          "  M mod_001.py +4 −2",
          "  M mod_002.py +4 −2",
          "  … 191 more",
          "  M mod_194.py +4 −2",
          "  M mod_195.py +4 −2",
          "M README.md +2 −1"
        ]
      },
      {
        "answer": "filled",
        "asked": "number=106&offset=200",
        "window": "offset 200, 49 rows",
        "changed": true,
        "status": "current",
        "reason": null,
        "count": "249 files",
        "capped": false,
        "truncated": false,
        "failure": null,
        "says": null,
        "rows": [
          "v assets/ (1) 0 lines",
          "  M logo.png 0 lines",
          "v docs/ (2) +3 −12",
          "  R guide.md (from docs/old-guide.md) +3",
          "  D removed.md −12",
          "v src/app/ (242) +1086 −479",
          "  v plugins/github/ (240) +1076 −478",
          "    M mod_000.py +4 −2",
          "    M mod_001.py +4 −2",
          "    M mod_002.py +4 −2",
          "    … 235 more",
          "    M mod_238.py +4 −2",
          "    A pull_files.py +120",
          "  v views/ (2) +10 −1",
          "    M one.py +1 −1",
          "    A two.py +9",
          "v tools/new/ (1) 0 lines",
          "  R script.sh (from scripts/script.sh) 0 lines",
          "v weird/ (2) +2 −1",
          "  A bell�name.txt +1",
          "  M zero�width.md +1 −1",
          "M README.md +2 −1"
        ]
      }
    ],
    "same-second equally sized refreshes replace the held list": {
      "atOldEnd": "number=106&offset=1",
      "restart": "number=106&offset=0",
      "rows": [
        "after.js"
      ]
    },
    "only file-address expansions close when the page moves": [
      {
        "expand": [
          7
        ],
        "collapse": []
      },
      {
        "expand": [
          8
        ],
        "collapse": [
          7
        ]
      },
      {
        "expand": [
          9
        ],
        "collapse": []
      }
    ],
    "a long tree draws only its viewport and overscan": [
      {
        "start": 0,
        "end": 70
      },
      {
        "start": 460,
        "end": 570
      },
      {
        "start": 4539,
        "end": 4539
      }
    ],
    "a chain row toggles as one": {
      "closed": [
        "v assets/ (1) 0 lines",
        "  M logo.png 0 lines",
        "v docs/ (2) +3 −12",
        "  R guide.md (from docs/old-guide.md) +3",
        "  D removed.md −12",
        "> src/app/ (242) +1086 −479",
        "v tools/new/ (1) 0 lines",
        "  R script.sh (from scripts/script.sh) 0 lines",
        "v weird/ (2) +2 −1",
        "  A bell�name.txt +1",
        "  M zero�width.md +1 −1",
        "M README.md +2 −1"
      ],
      "reopened": [
        "v assets/ (1) 0 lines",
        "  M logo.png 0 lines",
        "v docs/ (2) +3 −12",
        "  R guide.md (from docs/old-guide.md) +3",
        "  D removed.md −12",
        "v src/app/ (242) +1086 −479",
        "  v plugins/github/ (240) +1076 −478",
        "    M mod_000.py +4 −2"
      ]
    },
    "past the threshold only the top level shows": [
      "> assets/ (1) 0 lines",
      "> docs/ (2) +3 −12",
      "> src/app/ (242) +1086 −479",
      "> tools/new/ (1) 0 lines",
      "> weird/ (2) +2 −1",
      "M README.md +2 −1"
    ],
    "the file a page shows is revealed and current": [
      "> assets/ (1) 0 lines",
      "> docs/ (2) +3 −12",
      "> src/app/ (242) +1086 −479",
      "> tools/new/ (1) 0 lines",
      "v weird/ (2) +2 −1",
      "  A bell�name.txt +1  <- current",
      "  M zero�width.md +1 −1",
      "M README.md +2 −1"
    ],
    "a name is the server's display, and its path the identity": [
      {
        "path": "weird/bell<U+0007>name.txt",
        "name": "bell�name.txt",
        "badge": "A",
        "label": "Added"
      },
      {
        "path": "weird/zero<U+200B>width.md",
        "name": "zero�width.md",
        "badge": "M",
        "label": "Modified"
      }
    ],
    "an unchanged head with a different local base starts again at zero": "number=7&offset=0",
    "a list from the local comparison": {
      "status": "current",
      "reason": null,
      "count": "2 files",
      "capped": false,
      "truncated": false,
      "failure": null,
      "says": null,
      "rows": [
        "v docs/ (1) +1",
        "  A new.md +1",
        "v src/ (1) +1",
        "  M app.txt +1"
      ]
    },
    "GitHub stops at 3,000 files": {
      "status": "current",
      "reason": null,
      "count": "3,000 files, the most GitHub lists",
      "capped": true,
      "truncated": false,
      "failure": null,
      "says": null
    },
    "a list asked for and not yet arrived": {
      "status": "pending",
      "reason": null,
      "count": null,
      "capped": false,
      "truncated": false,
      "failure": null,
      "says": null
    },
    "a list that stopped part-way": {
      "status": "stopped",
      "reason": null,
      "count": "200 files so far, 2 of 3 pages",
      "capped": false,
      "truncated": false,
      "failure": "rate_limited",
      "says": "GitHub rate limit reached. Next attempt after 2026-09-23T16:46:00Z."
    },
    "a list the pull request has changed since": {
      "status": "stale",
      "reason": null,
      "count": "249 files",
      "capped": false,
      "truncated": false,
      "failure": "cache_unwritable",
      "says": "Could not save the GitHub update."
    },
    "a stale list's rows are never covered by progress": {
      "its refresh about to be asked for": {
        "line": null,
        "loading": false,
        "refreshing": false,
        "notice": null
      },
      "its refresh asked for": {
        "line": null,
        "loading": false,
        "refreshing": true,
        "notice": null
      },
      "its refresh running": {
        "line": null,
        "loading": false,
        "refreshing": true,
        "notice": null
      },
      "no rows yet, while listing": {
        "line": null,
        "loading": true,
        "refreshing": false,
        "notice": null
      }
    },
    "a server with no GitHub repository": {
      "status": "absent",
      "reason": "not_github",
      "count": null,
      "capped": false,
      "truncated": false,
      "failure": null,
      "says": null
    },
    "each way a refresh can fail": {
      "not_logged_in": {
        "status": "current",
        "reason": null,
        "count": "249 files",
        "capped": false,
        "truncated": false,
        "failure": "not_logged_in",
        "says": "Run gh auth login --hostname github.com to sign in to GitHub."
      },
      "gh_too_old": {
        "status": "stale",
        "reason": null,
        "count": "249 files",
        "capped": false,
        "truncated": false,
        "failure": "gh_too_old",
        "says": "GitHub CLI needs an update."
      },
      "not_found_or_private": {
        "status": "stale",
        "reason": null,
        "count": "249 files",
        "capped": false,
        "truncated": false,
        "failure": "not_found_or_private",
        "says": "The pull request was not found, or the signed-in account cannot read its files."
      },
      "network_error": {
        "status": "stale",
        "reason": null,
        "count": "249 files",
        "capped": false,
        "truncated": false,
        "failure": "network_error",
        "says": "Could not reach GitHub."
      },
      "gh_failed": {
        "status": "stale",
        "reason": null,
        "count": "249 files",
        "capped": false,
        "truncated": false,
        "failure": "gh_failed",
        "says": "GitHub CLI could not complete the request."
      },
      "account_changed": {
        "status": "stale",
        "reason": null,
        "count": "249 files",
        "capped": false,
        "truncated": false,
        "failure": "account_changed",
        "says": "Your GitHub CLI account changed. Retry to load with the signed-in account."
      },
      "rate_limited": {
        "status": "stale",
        "reason": null,
        "count": "249 files",
        "capped": false,
        "truncated": false,
        "failure": "rate_limited",
        "says": "GitHub rate limit reached. Next attempt after 2026-09-17T12:14:06Z."
      },
      "gh_missing": {
        "status": "stale",
        "reason": null,
        "count": "249 files",
        "capped": false,
        "truncated": false,
        "failure": "gh_missing",
        "says": "GitHub CLI is not installed."
      },
      "cache_unwritable": {
        "status": "stale",
        "reason": null,
        "count": "249 files",
        "capped": false,
        "truncated": false,
        "failure": "cache_unwritable",
        "says": "Could not save the GitHub update."
      }
    },
    "an answer for another read starts again at 0": {
      "joined": false,
      "asked": "number=106&offset=0",
      "held": 100
    }
  },
  "controller": [
    {
      "step": "a failed first read offers Retry and keeps reading",
      "requests": [
        "GET /api/plugin/github/pull-files?number=106&offset=0"
      ],
      "held": 0,
      "current": null,
      "notice": "The server did not answer.",
      "timers": [
        1000
      ]
    },
    {
      "step": "Retry reads the cache and automatically lists missing files",
      "requests": [
        "GET /api/plugin/github/pull-files?number=106&offset=0",
        "POST /api/plugin/github/pull-files-refresh {\"number\":106,\"retry\":false}"
      ],
      "held": 0,
      "current": null,
      "notice": null,
      "timers": [
        1000
      ]
    },
    {
      "step": "filling 1",
      "requests": [
        "GET /api/plugin/github/pull-files?number=106&offset=0"
      ],
      "held": 100,
      "current": null,
      "notice": null,
      "timers": [
        1000
      ]
    },
    {
      "step": "filling 2",
      "requests": [
        "GET /api/plugin/github/pull-files?number=106&offset=100"
      ],
      "held": 200,
      "current": null,
      "notice": null,
      "timers": [
        1000
      ]
    },
    {
      "step": "filled",
      "requests": [
        "GET /api/plugin/github/pull-files?number=106&offset=200"
      ],
      "held": 249,
      "current": null,
      "notice": null,
      "timers": [
        60000
      ]
    },
    {
      "step": "held keys jump every file but replace history once on release",
      "jumps": 5,
      "opens": [
        {
          "file": "src/app/plugins/github/mod_002.py",
          "replace": true,
          "jumped": true
        }
      ]
    },
    {
      "step": "Enter pushes the focused file",
      "opens": [
        {
          "file": "src/app/plugins/github/mod_002.py",
          "replace": false,
          "jumped": false
        }
      ]
    },
    {
      "step": "a file reported by the page is revealed without moving its address",
      "requests": [],
      "held": 249,
      "current": "weird/bell\u0007name.txt",
      "notice": null,
      "timers": [
        60000
      ]
    },
    {
      "step": "the walk's own scroll report does not cancel its final address",
      "opens": [
        {
          "file": "docs/removed.md",
          "replace": true,
          "jumped": true
        }
      ]
    },
    {
      "step": "a later route cancels a pending file walk",
      "requests": [],
      "held": 249,
      "current": "weird/bell\u0007name.txt",
      "notice": null,
      "timers": [
        60000
      ]
    },
    {
      "step": "hiding the panel cancels a pending file walk",
      "requests": [],
      "held": 249,
      "current": "docs/removed.md",
      "notice": null,
      "timers": []
    },
    {
      "step": "a closed or hidden tree has no timer",
      "requests": [],
      "held": 249,
      "current": "docs/removed.md",
      "notice": null,
      "timers": []
    }
  ],
  "invariants": {
    "filled rows are the list's rows": true,
    "no single-child folder is its own row": true,
    "each folder counts the files under it": true,
    "each folder's lines are the sum of its files' lines": true,
    "every name is the server's display": true,
    "a list for another read starts again at 0": true
  }
}
? 0
```

## A Tree Opens Once and Updates Automatically

A row’s tree waits `FILES_OPEN_HOLD_MS` for the cached list it reads at once, so a list
the cache holds opens in one step (`cached`), as does a tree opened again on a list
GitHub returned while it was closed (`reopenedFilled`). Once open, every later page,
refreshed file list, emptied list (`refreshListsNone`, `refreshNotDueListsNone`), or
disappeared list (`listGone`, `listGoneUnavailable`) updates the tree automatically in
place without withholding rows behind a manual offer button.
`invariants` holds across every rendered model that no model ever carries a manual
offer, that an open empty tree shows progress, a notice, or its line, that drawn rows
never stand under “No changed files.”, and that drawn rows never sit under progress.

```console
$ node tests/dom/github-pull-files-opening-behavior.js
{
  "cached": [
    "closed",
    "4 rows"
  ],
  "lateRows": [
    "closed",
    "loading line",
    "4 rows"
  ],
  "slowCachedRead": [
    "closed",
    "loading line",
    "4 rows"
  ],
  "afterFailedRead": [
    "closed",
    "notice: The server did not answer.",
    "4 rows"
  ],
  "reopened": [
    "closed",
    "loading line",
    "closed",
    "loading line",
    "4 rows"
  ],
  "reopenedFilled": [
    "closed",
    "loading line",
    "closed",
    "4 rows"
  ],
  "shownAgain": [
    "closed",
    "loading line",
    "4 rows"
  ],
  "refreshNotDue": {
    "painted": [
      "closed",
      "loading line",
      "4 rows"
    ],
    "betweenReplies": {
      "loading": true,
      "line": null,
      "rows": 0
    },
    "drawnAt": 0
  },
  "refreshNotDueFailing": {
    "readsAt": [
      0,
      0,
      60000,
      120000,
      121000
    ],
    "readsBy10s": 2,
    "readsByTwoWindows": 4,
    "notice": {
      "text": "The server did not answer.",
      "action": "retry"
    },
    "painted": [
      "closed",
      "loading line",
      "notice: The server did not answer.",
      "4 rows"
    ],
    "drawnAt": 121000
  },
  "fill": {
    "painted": [
      "closed",
      "loading line",
      "103 rows",
      "203 rows",
      "256 rows"
    ],
    "drawnFirst": 103,
    "drawnAfterFill": 256
  },
  "refreshed": [
    "closed",
    "4 rows",
    "5 rows"
  ],
  "refreshListsNone": {
    "painted": [
      "closed",
      "4 rows",
      "empty"
    ],
    "shown": {
      "rows": 0,
      "line": "No changed files."
    },
    "reads": [
      "/api/plugin/github/pull-files?number=7&offset=0",
      "/api/plugin/github/pull-files?number=7&offset=2"
    ]
  },
  "refreshNotDueListsNone": {
    "painted": [
      "closed",
      "4 rows",
      "empty"
    ],
    "shown": {
      "rows": 0,
      "line": "No changed files."
    }
  },
  "listGone": [
    "closed",
    "4 rows",
    "loading line",
    "4 rows"
  ],
  "listGoneUnavailable": [
    "closed",
    "4 rows",
    "notice: The list of changed files is unavailable."
  ],
  "unchangedRefresh": {
    "painted": [
      "closed",
      "4 rows"
    ],
    "reads": 3
  },
  "slowRead": [
    "closed",
    "loading line"
  ],
  "spans": {
    "cached": [
      "opening met 0 ms"
    ],
    "lateRows": [
      "opening met 0 ms"
    ],
    "slowCachedRead": [
      "opening bound 150 ms"
    ],
    "reopened": [
      "opening met 0 ms",
      "opening met 0 ms"
    ],
    "fill": [
      "opening met 0 ms"
    ],
    "failedRead": [
      "opening failed 0 ms"
    ],
    "slowRead": [
      "opening bound 150 ms"
    ]
  },
  "invariants": {
    "no model ever carries a manual offer": true,
    "an open tree with no rows drawn shows progress, a notice, or its line": true,
    "rows drawn never stand under the line of a list with no files": true,
    "rows drawn never sit under progress": true
  }
}
? 0
```
