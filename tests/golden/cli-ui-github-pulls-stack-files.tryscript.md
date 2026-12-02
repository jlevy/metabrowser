---
cwd: ../..
sandbox: false
env:
  TZ: "UTC"
---
# Golden Test: A Stack’s Combined Changed Files in the Pulls Tab

A stack’s Stack Overview row in the Pulls tab ends with the stack’s change line and a
chevron, and a press on them, or Space or Right on the row, lists the whole stack’s
changed files under it, in the tree a pull request’s row lists its own with (mb-odt4).
They are the files the stack’s own page lists in its Diff summary, from the same two
reads, which `builtin_plugins/github/stack-files.js` makes: the stack (`GET stack`),
then the stack’s comparison, once for each comparison.
This browserless session mounts the production tree controller
(`builtin_plugins/github/pull-files-tree.js`) on that list.
The stack’s answers are the route’s own, recorded in
`tests/fixtures/github-stack-responses.json`, and so is the comparison its `current`
answer names (`tests/fixtures/github-stack-comparison-responses.json`), whose rows the
diff view’s own `summaryRows` makes here, as it makes them for the panel: the Diff
summary’s rows of it, with their statuses and counts.
No comparison is recorded for the answer the stack moves to, so there each file the
answer names stands in for its row, with no counts.
The panel’s own step from the diff view to the tree runs only in a browser, where
`tests/test_github_stack_page_chrome.py` holds that the rows listed are the stack page’s
Diff summary’s.

`a stack's files` opens the tree on a stack whose members are not fetched yet: it asks
for each member and waits on its loading line; draws the stack’s files once the
comparison is there; reads the stack alone a freshness window on, and no comparison it
already read; reads the next comparison once when the stack moves; and says so, with
Retry, when the stack can no longer be shown as one comparison.
`a member that cannot be fetched` is a member still pending two reads after its fetch
ended: the tree says the list could not be had, and Retry asks for each member again.
`a refresh that starts no job` offers Retry and keeps the tree idle on the next read.
`the queue is at capacity` admits idle members while another member is fetching, then
resumes with the first slot a completed job frees.
If no jobs are admitted, the tree offers Retry without waiting for a job.
Closing the tree or observing a member already fetched drops any corresponding requests
that have yet to be sent.
The final two sessions cover a delayed queue refusal after capacity becomes available
and a refresh reply that arrives while the new comparison’s files are loading.

```console
$ node tests/dom/github-pulls-stack-files-session.js
{
  "a stack's files": [
    {
      "step": "opened on a stack whose members are not fetched: it asks for each, and waits",
      "requests": [
        "GET /api/plugin/github/stack?number=70",
        "POST /api/plugin/github/pull-refresh {\"number\":8,\"retry\":true}",
        "POST /api/plugin/github/pull-refresh {\"number\":10,\"retry\":true}"
      ],
      "comparisons read": [],
      "label": "Changed files of Stack #70",
      "loading": true,
      "notice": null,
      "line": null,
      "rows": [],
      "next poll in": [
        1000
      ]
    },
    {
      "step": "the members arrive: the stack's comparison is read once, and its files are drawn",
      "requests": [
        "GET /api/plugin/github/stack?number=70"
      ],
      "comparisons read": [
        "<base>..<draft_"
      ],
      "label": "Changed files of Stack #70: 1 file",
      "loading": false,
      "notice": null,
      "line": null,
      "rows": [
        "v docs/ (1) +1",
        "  A draft.md +1"
      ],
      "next poll in": [
        60000
      ]
    },
    {
      "step": "a freshness window on, the same comparison: the stack is read, and nothing else",
      "requests": [
        "GET /api/plugin/github/stack?number=70"
      ],
      "comparisons read": [],
      "label": "Changed files of Stack #70: 1 file",
      "loading": false,
      "notice": null,
      "line": null,
      "rows": [
        "v docs/ (1) +1",
        "  A draft.md +1"
      ],
      "next poll in": [
        60000
      ]
    },
    {
      "step": "the stack moves: another comparison, read once, replaces the files",
      "requests": [
        "GET /api/plugin/github/stack?number=70",
        "GET /api/plugin/github/stack?number=70"
      ],
      "comparisons read": [
        "<base>..<fork_h"
      ],
      "label": "Changed files of Stack #70: 2 files",
      "loading": false,
      "notice": null,
      "line": null,
      "rows": [
        "v docs/ (1)",
        "  M new.md",
        "v src/ (1)",
        "  M app.txt"
      ],
      "next poll in": [
        60000
      ]
    },
    {
      "step": "the stack can no longer be shown as one comparison: no list, and Retry",
      "requests": [
        "GET /api/plugin/github/stack?number=70"
      ],
      "comparisons read": [],
      "label": "Changed files of Stack #70",
      "loading": false,
      "notice": "This stack cannot be shown as one comparison. [retry]",
      "line": null,
      "rows": [],
      "next poll in": [
        60000
      ]
    }
  ],
  "a member that cannot be fetched": [
    {
      "step": "opened on a pending stack: each member is asked for",
      "requests": [
        "GET /api/plugin/github/stack?number=70",
        "POST /api/plugin/github/pull-refresh {\"number\":8,\"retry\":true}",
        "POST /api/plugin/github/pull-refresh {\"number\":10,\"retry\":true}"
      ],
      "comparisons read": [],
      "label": "Changed files of Stack #70",
      "loading": true,
      "notice": null,
      "line": null,
      "rows": [],
      "next poll in": [
        1000
      ]
    },
    {
      "step": "one read on, still pending with no fetch running: it waits once more",
      "requests": [
        "GET /api/plugin/github/stack?number=70"
      ],
      "comparisons read": [],
      "label": "Changed files of Stack #70",
      "loading": true,
      "notice": null,
      "line": null,
      "rows": [],
      "next poll in": [
        1000
      ]
    },
    {
      "step": "two reads on: the fetch is taken as failed, and the tree offers Retry",
      "requests": [
        "GET /api/plugin/github/stack?number=70"
      ],
      "comparisons read": [],
      "label": "Changed files of Stack #70",
      "loading": false,
      "notice": "Could not list the changed files. [retry]",
      "line": null,
      "rows": [],
      "next poll in": [
        60000
      ]
    },
    {
      "step": "Retry asks for each member again, as a reader's retry",
      "requests": [
        "POST /api/plugin/github/pull-refresh {\"number\":8,\"retry\":true}",
        "POST /api/plugin/github/pull-refresh {\"number\":10,\"retry\":true}"
      ],
      "comparisons read": [],
      "label": "Changed files of Stack #70",
      "loading": true,
      "notice": null,
      "line": null,
      "rows": [],
      "next poll in": [
        1000
      ]
    }
  ],
  "a refresh that starts no job": [
    {
      "step": "no member refresh started: the tree offers Retry without a spinner",
      "requests": [
        "GET /api/plugin/github/stack?number=70",
        "POST /api/plugin/github/pull-refresh {\"number\":8,\"retry\":true}",
        "POST /api/plugin/github/pull-refresh {\"number\":10,\"retry\":true}"
      ],
      "comparisons read": [],
      "label": "Changed files of Stack #70",
      "loading": false,
      "notice": "Could not list the changed files. [retry]",
      "line": null,
      "rows": [],
      "next poll in": [
        60000
      ]
    },
    {
      "step": "a freshness window later, the same pending members are not asked for again",
      "requests": [
        "GET /api/plugin/github/stack?number=70"
      ],
      "comparisons read": [],
      "label": "Changed files of Stack #70",
      "loading": false,
      "notice": "Could not list the changed files. [retry]",
      "line": null,
      "rows": [],
      "next poll in": [
        60000
      ]
    }
  ],
  "the queue is at capacity": [
    {
      "step": "an external job is already active: the tree asks for both idle members",
      "requests": [
        "GET /api/plugin/github/stack?number=70",
        "POST /api/plugin/github/pull-refresh {\"number\":10,\"retry\":true}",
        "POST /api/plugin/github/pull-refresh {\"number\":12,\"retry\":true}"
      ],
      "comparisons read": [],
      "label": "Changed files of Stack #70",
      "loading": true,
      "notice": null,
      "line": null,
      "rows": [],
      "next poll in": [
        1000
      ]
    },
    {
      "step": "both admitted jobs are fetching: the deferred member remains queued",
      "requests": [
        "GET /api/plugin/github/stack?number=70"
      ],
      "comparisons read": [],
      "label": "Changed files of Stack #70",
      "loading": true,
      "notice": null,
      "line": null,
      "rows": [],
      "next poll in": [
        1000
      ]
    },
    {
      "step": "one slot frees while another job runs: the deferred member is asked for promptly",
      "requests": [
        "GET /api/plugin/github/stack?number=70",
        "POST /api/plugin/github/pull-refresh {\"number\":12,\"retry\":true}"
      ],
      "comparisons read": [],
      "label": "Changed files of Stack #70",
      "loading": true,
      "notice": null,
      "line": null,
      "rows": [],
      "next poll in": [
        1000
      ]
    },
    {
      "step": "all members have arrived: the combined changed files are drawn",
      "requests": [
        "GET /api/plugin/github/stack?number=70"
      ],
      "comparisons read": [
        "<base>..<draft_"
      ],
      "label": "Changed files of Stack #70: 1 file",
      "loading": false,
      "notice": null,
      "line": null,
      "rows": [
        "v docs/ (1)",
        "  M draft.md"
      ],
      "next poll in": [
        60000
      ]
    }
  ],
  "no jobs were admitted": [
    {
      "step": "the queue is full before any stack job starts",
      "requests": [
        "GET /api/plugin/github/stack?number=70",
        "POST /api/plugin/github/pull-refresh {\"number\":8,\"retry\":true}"
      ],
      "comparisons read": [],
      "label": "Changed files of Stack #70",
      "loading": false,
      "notice": "The refresh of the list of files could not start while other pull requests are being fetched. [retry]",
      "line": null,
      "rows": [],
      "next poll in": [
        1000
      ]
    },
    {
      "step": "nothing finished for this stack, so it stays idle",
      "requests": [
        "GET /api/plugin/github/stack?number=70",
        "GET /api/plugin/github/stack?number=70"
      ],
      "comparisons read": [],
      "label": "Changed files of Stack #70",
      "loading": false,
      "notice": "Could not list the changed files. [retry]",
      "line": null,
      "rows": [],
      "next poll in": [
        60000
      ]
    },
    {
      "step": "a completed comparison ends the old admission block before the stack changes again",
      "requests": [
        "GET /api/plugin/github/stack?number=70",
        "GET /api/plugin/github/stack?number=70",
        "POST /api/plugin/github/pull-refresh {\"number\":8,\"retry\":true}"
      ],
      "comparisons read": [
        "<base>..<draft_"
      ],
      "label": "Changed files of Stack #70",
      "loading": false,
      "notice": "The refresh of the list of files could not start while other pull requests are being fetched. [retry]",
      "line": null,
      "rows": [],
      "next poll in": [
        1000
      ]
    }
  ],
  "closing the tree mid-batch": [
    {
      "step": "closing a tree leaves its sent request alone and drops the rest of the batch",
      "requests": [
        "GET /api/plugin/github/stack?number=70",
        "POST /api/plugin/github/pull-refresh {\"number\":8,\"retry\":true}"
      ],
      "comparisons read": [],
      "label": "Changed files of Stack #70",
      "loading": true,
      "notice": null,
      "line": null,
      "rows": [],
      "next poll in": []
    }
  ],
  "the stack updates mid-batch": [
    {
      "step": "another member arrives mid-batch: its unsent request is dropped",
      "requests": [
        "GET /api/plugin/github/stack?number=70",
        "POST /api/plugin/github/pull-refresh {\"number\":8,\"retry\":true}",
        "GET /api/plugin/github/stack?number=70"
      ],
      "comparisons read": [],
      "label": "Changed files of Stack #70",
      "loading": true,
      "notice": null,
      "line": null,
      "rows": [],
      "next poll in": [
        1000
      ]
    }
  ],
  "capacity becomes available mid-request": [
    {
      "step": "an older queue refusal arrives after the tree observes a slot free",
      "requests": [
        "GET /api/plugin/github/stack?number=70",
        "POST /api/plugin/github/pull-refresh {\"number\":10,\"retry\":true}",
        "GET /api/plugin/github/stack?number=70"
      ],
      "comparisons read": [],
      "label": "Changed files of Stack #70",
      "loading": true,
      "notice": null,
      "line": null,
      "rows": [],
      "next poll in": [
        1000
      ]
    },
    {
      "step": "the tree uses the available capacity on its next read",
      "requests": [
        "GET /api/plugin/github/stack?number=70",
        "POST /api/plugin/github/pull-refresh {\"number\":10,\"retry\":true}"
      ],
      "comparisons read": [],
      "label": "Changed files of Stack #70",
      "loading": true,
      "notice": null,
      "line": null,
      "rows": [],
      "next poll in": [
        1000
      ]
    }
  ],
  "the comparison is still loading": [
    {
      "step": "a refresh reply arrives while the new comparison's rows are still loading",
      "requests": [
        "GET /api/plugin/github/stack?number=70",
        "POST /api/plugin/github/pull-refresh {\"number\":8,\"retry\":true}",
        "GET /api/plugin/github/stack?number=70"
      ],
      "comparisons read": [
        "<base>..<draft_"
      ],
      "label": "Changed files of Stack #70",
      "loading": true,
      "notice": null,
      "line": null,
      "rows": [],
      "next poll in": [
        1000
      ]
    },
    {
      "step": "the completed comparison supplies the rows",
      "requests": [],
      "comparisons read": [],
      "label": "Changed files of Stack #70: 1 file",
      "loading": false,
      "notice": null,
      "line": null,
      "rows": [
        "v docs/ (1) +1",
        "  A draft.md +1"
      ],
      "next poll in": [
        60000
      ]
    }
  ],
  "retrying a failed comparison read": [
    {
      "step": "the comparison is known, but reading its rows failed",
      "requests": [
        "GET /api/plugin/github/stack?number=70",
        "POST /api/plugin/github/pull-refresh {\"number\":8,\"retry\":true}",
        "POST /api/plugin/github/pull-refresh {\"number\":10,\"retry\":true}",
        "GET /api/plugin/github/stack?number=70"
      ],
      "comparisons read": [
        "<base>..<draft_"
      ],
      "label": "Changed files of Stack #70",
      "loading": false,
      "notice": "The server did not answer. [retry]",
      "line": null,
      "rows": [],
      "next poll in": [
        1000
      ]
    },
    {
      "step": "Retry immediately reads the comparison again without asking for members",
      "requests": [
        "GET /api/plugin/github/stack?number=70"
      ],
      "comparisons read": [
        "<base>..<draft_"
      ],
      "label": "Changed files of Stack #70: 1 file",
      "loading": false,
      "notice": null,
      "line": null,
      "rows": [
        "v docs/ (1) +1",
        "  A draft.md +1"
      ],
      "next poll in": [
        60000
      ]
    }
  ],
  "retrying after a late acknowledgement": [
    {
      "step": "a late refresh acknowledgement cannot clear a failed comparison read",
      "requests": [
        "GET /api/plugin/github/stack?number=70",
        "POST /api/plugin/github/pull-refresh {\"number\":8,\"retry\":true}",
        "GET /api/plugin/github/stack?number=70"
      ],
      "comparisons read": [
        "<base>..<draft_"
      ],
      "label": "Changed files of Stack #70",
      "loading": false,
      "notice": "The server did not answer. [retry]",
      "line": null,
      "rows": [],
      "next poll in": [
        1000
      ]
    },
    {
      "step": "Retry still immediately reissues the failed read after the late reply",
      "requests": [
        "GET /api/plugin/github/stack?number=70"
      ],
      "comparisons read": [
        "<base>..<draft_"
      ],
      "label": "Changed files of Stack #70: 1 file",
      "loading": false,
      "notice": null,
      "line": null,
      "rows": [
        "v docs/ (1) +1",
        "  A draft.md +1"
      ],
      "next poll in": [
        60000
      ]
    }
  ],
  "a stalled refresh acknowledgement": [
    {
      "step": "an unanswered refresh still owns progress while its deadline is pending",
      "requests": [
        "GET /api/plugin/github/stack?number=70",
        "POST /api/plugin/github/pull-refresh {\"number\":8,\"retry\":true}",
        "GET /api/plugin/github/stack?number=70",
        "GET /api/plugin/github/stack?number=70"
      ],
      "comparisons read": [],
      "label": "Changed files of Stack #70",
      "loading": true,
      "notice": null,
      "line": null,
      "rows": [],
      "next poll in": [
        1000
      ]
    },
    {
      "step": "the acknowledgement times out: polling can still observe an admitted job",
      "requests": [
        "POST /api/plugin/github/pull-refresh {\"number\":10,\"retry\":true}"
      ],
      "comparisons read": [],
      "label": "Changed files of Stack #70",
      "loading": true,
      "notice": null,
      "line": null,
      "rows": [],
      "next poll in": [
        1000
      ]
    },
    {
      "step": "later reads find no active job: the tree settles to Retry",
      "requests": [
        "GET /api/plugin/github/stack?number=70",
        "GET /api/plugin/github/stack?number=70"
      ],
      "comparisons read": [],
      "label": "Changed files of Stack #70",
      "loading": false,
      "notice": "Could not list the changed files. [retry]",
      "line": null,
      "rows": [],
      "next poll in": [
        60000
      ]
    },
    {
      "step": "a server-admitted job remains observable after its acknowledgement timed out",
      "requests": [
        "GET /api/plugin/github/stack?number=70"
      ],
      "comparisons read": [],
      "label": "Changed files of Stack #70",
      "loading": true,
      "notice": null,
      "line": null,
      "rows": [],
      "next poll in": [
        1000
      ]
    },
    {
      "step": "the admitted job finishes: the comparison's files arrive",
      "requests": [
        "GET /api/plugin/github/stack?number=70"
      ],
      "comparisons read": [
        "<base>..<draft_"
      ],
      "label": "Changed files of Stack #70: 1 file",
      "loading": false,
      "notice": null,
      "line": null,
      "rows": [
        "v docs/ (1) +1",
        "  A draft.md +1"
      ],
      "next poll in": [
        60000
      ]
    }
  ],
  "closing during a stalled acknowledgement": [
    {
      "step": "closing stops unsent asks and leaves the sent request to its own deadline",
      "requests": [
        "GET /api/plugin/github/stack?number=70",
        "POST /api/plugin/github/pull-refresh {\"number\":8,\"retry\":true}"
      ],
      "comparisons read": [],
      "label": "Changed files of Stack #70",
      "loading": true,
      "notice": null,
      "line": null,
      "rows": [],
      "next poll in": []
    }
  ],
  "a stalled stack metadata read": [
    {
      "step": "the stack metadata read times out and offers Retry",
      "requests": [
        "GET /api/plugin/github/stack?number=70"
      ],
      "comparisons read": [],
      "label": "Changed files of Stack #70",
      "loading": false,
      "notice": "The server did not answer. [retry]",
      "line": null,
      "rows": [],
      "next poll in": [
        1000
      ]
    },
    {
      "step": "Retry immediately reissues the failed metadata read",
      "requests": [
        "GET /api/plugin/github/stack?number=70"
      ],
      "comparisons read": [
        "<base>..<draft_"
      ],
      "label": "Changed files of Stack #70: 1 file",
      "loading": false,
      "notice": null,
      "line": null,
      "rows": [
        "v docs/ (1) +1",
        "  A draft.md +1"
      ],
      "next poll in": [
        60000
      ]
    }
  ],
  "comparison downloads keep their owner signal": [
    {
      "step": "a comparison download outlives the completed metadata request's deadline",
      "requests": [
        "GET /api/plugin/github/stack?number=70"
      ],
      "comparisons read": [
        "<base>..<draft_"
      ],
      "label": "Changed files of Stack #70: 1 file",
      "loading": false,
      "notice": null,
      "line": null,
      "rows": [
        "v docs/ (1) +1",
        "  A draft.md +1"
      ],
      "next poll in": [
        60000
      ]
    }
  ],
  "comparison download cancellation": [
    {
      "step": "closing a tree still cancels its comparison download",
      "requests": [
        "GET /api/plugin/github/stack?number=70"
      ],
      "comparisons read": [
        "<base>..<draft_"
      ],
      "label": "Changed files of Stack #70",
      "loading": true,
      "notice": null,
      "line": null,
      "rows": [],
      "next poll in": []
    }
  ]
}
? 0
```
