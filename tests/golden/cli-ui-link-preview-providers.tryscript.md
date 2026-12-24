---
cwd: ../..
sandbox: false
env:
  TZ: "UTC"
---
# Golden Test: What a Link Card Says, and What a Rest on a Link Loads

A link in rendered text that opens a page in Metabrowser shows a card when the pointer
rests on it, and the rest starts loading what the link opens.
`static/link-preview-providers.js` answers both for each kind of page: a pull request, a
stack, a commit, a file or a folder, and the list of pull requests.
The
[link preview tooltips plan](../../docs/project/specs/done/plan-2026-11-26-link-preview-tooltips.md)
is the design, and its “Data and Prefetch” table is the reads each kind makes.

This session runs the exact module whole, with the exact modules it reads: the Commits
panel (`static/git-panel.js`), whose commit summary and prefetch it calls, the shared
formatters, and the GitPath codec.
The card’s registry is a stand-in that keeps what each provider registers, and the
session calls each as the card does.
Every read replays the server’s own answer:
`tests/fixtures/link-preview-providers-responses.json`, which
`tests/test_link_preview_providers_session.py` records from the real routes, and the
stacks snapshot the Pulls tab’s session replays.
A read with no recorded answer fails the session.

- `provided` is each kind a provider registered for.
- Each of `summaries` is one rest: the link’s object, what its provider holds as the
  pointer arrives (`known`, which reads nothing), what its card says once the pointer
  has rested, and the reads that rest made.
  The card’s registry keeps no answer, so each provider’s own keeping is what shows
  here: what holds a fresh answer says it at once and reads nothing.
  A pull request’s title and state come from the catalog’s exact-number search, kept for
  as long as the Pulls tab waits between its reads; a read that fails, and a number a
  catalog still filling does not hold, are read again at the next rest.
  A stack’s come from one read of the stacks snapshot, reused as long, or for a second
  while the snapshot is being refreshed.
  A commit’s come from the Commits panel’s detail cache, which asks once for a commit
  the repository lacks, until the panel lets go of what it knew.
  A folder’s come from what the page holds when it is asked, with no read and nothing
  kept, and `listed` says whether the page’s whole Quick File catalog lists a file.
  A file’s size and age come from a metadata-only read, independently of the catalog.
- No summary says what its data does not give: a pull request the catalog does not hold,
  a stack the snapshot does not, a folder the tree has not totaled, and the list have
  none. No file is called missing, whether its catalog lists it or not: a served folder’s
  leaves out its hidden, gitignored, and symlinked files, and a pin’s lists no folder,
  so a folder linked with no closing slash is one it lacks.
- Each of `prefetches` is what one rest started: the reads it made, the plugin assets it
  loaded, and the pages whose View on GitHub answer it asked for.
  A pull request’s record is read with `warm=1`, once a page; a commit is prepared as a
  hover on its row prepares it, and a commit the repository lacks is not.
- `a commit's card and prefetch together` shows the two sharing one read of its detail.
- `requests` is every request any module made, in order, and `aborted` those whose
  signal aborted them before their answer came.

```console
$ node tests/dom/link-preview-providers-session.js
{
  "provided": [
    "pull",
    "stack",
    "commit",
    "file",
    "folder",
    "pulls",
    "issue",
    "issues"
  ],
  "summaries": {
    "a pull request, open": {
      "subject": {
        "kind": "pull",
        "number": 12,
        "tab": "",
        "file": ""
      },
      "known": null,
      "summary": {
        "title": "feat(links): preview what a link opens",
        "state": "open"
      },
      "asked": [
        "GET /api/plugin/github/pulls?q=12"
      ]
    },
    "a draft": {
      "subject": {
        "kind": "pull",
        "number": 13,
        "tab": "",
        "file": ""
      },
      "known": null,
      "summary": {
        "title": "Draft: a tooltip for every in-app link",
        "state": "draft"
      },
      "asked": [
        "GET /api/plugin/github/pulls?q=13"
      ]
    },
    "a closed one, whose read fails": {
      "subject": {
        "kind": "pull",
        "number": 14,
        "tab": "",
        "file": ""
      },
      "known": null,
      "summary": null,
      "asked": [
        "GET /api/plugin/github/pulls?q=14"
      ]
    },
    "the closed one, rested on again": {
      "subject": {
        "kind": "pull",
        "number": 14,
        "tab": "",
        "file": ""
      },
      "known": null,
      "summary": {
        "title": "Retire the native link title",
        "state": "closed"
      },
      "asked": [
        "GET /api/plugin/github/pulls?q=14"
      ]
    },
    "a merged one": {
      "subject": {
        "kind": "pull",
        "number": 15,
        "tab": "",
        "file": ""
      },
      "known": null,
      "summary": {
        "title": "docs: the rule for tooltips on links",
        "state": "merged"
      },
      "asked": [
        "GET /api/plugin/github/pulls?q=15"
      ]
    },
    "one the catalog does not hold": {
      "subject": {
        "kind": "pull",
        "number": 99,
        "tab": "",
        "file": ""
      },
      "known": null,
      "summary": null,
      "asked": [
        "GET /api/plugin/github/pulls?q=99"
      ]
    },
    "the open one again": {
      "subject": {
        "kind": "pull",
        "number": 12,
        "tab": "",
        "file": ""
      },
      "known": {
        "title": "feat(links): preview what a link opens",
        "state": "open"
      },
      "summary": {
        "title": "feat(links): preview what a link opens",
        "state": "open"
      },
      "asked": []
    },
    "a changed file in its Changes": {
      "subject": {
        "kind": "pull",
        "number": 12,
        "tab": "files",
        "file": "docs/guide.md"
      },
      "known": {
        "title": "feat(links): preview what a link opens",
        "state": "open"
      },
      "summary": {
        "title": "feat(links): preview what a link opens",
        "state": "open"
      },
      "asked": []
    },
    "one a catalog still filling does not hold": {
      "subject": {
        "kind": "pull",
        "number": 98,
        "tab": "",
        "file": ""
      },
      "known": null,
      "summary": null,
      "asked": [
        "GET /api/plugin/github/pulls?q=98"
      ]
    },
    "the same, at the next rest": {
      "subject": {
        "kind": "pull",
        "number": 98,
        "tab": "",
        "file": ""
      },
      "known": null,
      "summary": null,
      "asked": [
        "GET /api/plugin/github/pulls?q=98"
      ]
    },
    "the open one, once its summary is too old to reuse": {
      "subject": {
        "kind": "pull",
        "number": 12,
        "tab": "",
        "file": ""
      },
      "known": null,
      "summary": {
        "title": "feat(links): preview what a link opens",
        "state": "open"
      },
      "asked": [
        "GET /api/plugin/github/pulls?q=12"
      ]
    },
    "a stack the snapshot holds": {
      "subject": {
        "kind": "stack",
        "number": 286,
        "file": ""
      },
      "known": null,
      "summary": {
        "title": "Stack change 8",
        "detail": "3 pull requests"
      },
      "asked": [
        "GET /api/plugin/github/stacks"
      ]
    },
    "another, from the same read": {
      "subject": {
        "kind": "stack",
        "number": 290,
        "file": ""
      },
      "known": {
        "title": "Stack change 10",
        "detail": "3 pull requests"
      },
      "summary": {
        "title": "Stack change 10",
        "detail": "3 pull requests"
      },
      "asked": []
    },
    "one the snapshot does not hold": {
      "subject": {
        "kind": "stack",
        "number": 300,
        "file": ""
      },
      "known": null,
      "summary": null,
      "asked": []
    },
    "a stack, once the read is too old to reuse": {
      "subject": {
        "kind": "stack",
        "number": 286,
        "file": ""
      },
      "known": null,
      "summary": null,
      "asked": [
        "GET /api/plugin/github/stacks"
      ]
    },
    "a stack, from a snapshot being refreshed": {
      "subject": {
        "kind": "stack",
        "number": 286,
        "file": ""
      },
      "known": null,
      "summary": {
        "title": "Stack change 8",
        "detail": "3 pull requests"
      },
      "asked": [
        "GET /api/plugin/github/stacks"
      ]
    },
    "the same stack, a second later": {
      "subject": {
        "kind": "stack",
        "number": 286,
        "file": ""
      },
      "known": null,
      "summary": {
        "title": "Stack change 8",
        "detail": "3 pull requests"
      },
      "asked": [
        "GET /api/plugin/github/stacks"
      ]
    },
    "a commit the repository has": {
      "subject": {
        "kind": "commit",
        "revision": "5ed518dc01e604da80e752ddd5ee4de4b6e14bd1"
      },
      "known": null,
      "summary": {
        "title": "docs: write the guide",
        "detail": "Ada Author",
        "timestamp": 1795176000
      },
      "asked": [
        "GET /api/git/commit/5ed518dc01e604da80e752ddd5ee4de4b6e14bd1"
      ]
    },
    "the same commit again": {
      "subject": {
        "kind": "commit",
        "revision": "5ed518dc01e604da80e752ddd5ee4de4b6e14bd1"
      },
      "known": {
        "title": "docs: write the guide",
        "detail": "Ada Author",
        "timestamp": 1795176000
      },
      "summary": {
        "title": "docs: write the guide",
        "detail": "Ada Author",
        "timestamp": 1795176000
      },
      "asked": []
    },
    "a commit it lacks": {
      "subject": {
        "kind": "commit",
        "revision": "0123456789abcdef0123456789abcdef01234567"
      },
      "known": null,
      "summary": {
        "missing": "Not in this repository"
      },
      "asked": [
        "GET /api/git/commit/0123456789abcdef0123456789abcdef01234567"
      ]
    },
    "the missing commit again": {
      "subject": {
        "kind": "commit",
        "revision": "0123456789abcdef0123456789abcdef01234567"
      },
      "known": {
        "missing": "Not in this repository"
      },
      "summary": {
        "missing": "Not in this repository"
      },
      "asked": []
    },
    "the missing commit, once the panel let go of what it knew": {
      "subject": {
        "kind": "commit",
        "revision": "0123456789abcdef0123456789abcdef01234567"
      },
      "known": null,
      "summary": {
        "missing": "Not in this repository"
      },
      "asked": [
        "GET /api/git/commit/0123456789abcdef0123456789abcdef01234567"
      ]
    },
    "a commit, before the Commits panel has loaded": {
      "subject": {
        "kind": "commit",
        "revision": "5ed518dc01e604da80e752ddd5ee4de4b6e14bd1"
      },
      "known": null,
      "summary": null,
      "asked": []
    },
    "a file the served tree holds": {
      "subject": {
        "kind": "file",
        "path": "docs/guide.md",
        "opens": "here",
        "target": {
          "path": "docs/guide.md"
        }
      },
      "known": null,
      "summary": {
        "title": "Getting Started",
        "bytes": 48,
        "timestamp": 1795608000
      },
      "asked": [
        "GET /api/file?path=docs%2Fguide.md&metadata=1"
      ],
      "listed": true
    },
    "the same file, opened in the served working tree": {
      "subject": {
        "kind": "file",
        "path": "docs/guide.md",
        "opens": "working-tree",
        "target": {
          "path": "docs/guide.md"
        }
      },
      "known": null,
      "summary": {
        "title": "Getting Started",
        "bytes": 48,
        "timestamp": 1795608000
      },
      "asked": [
        "GET /api/file?path=docs%2Fguide.md&metadata=1"
      ],
      "listed": true
    },
    "a served file the catalog leaves out, .github/CONTRIBUTING.md": {
      "subject": {
        "kind": "file",
        "path": ".github/CONTRIBUTING.md",
        "opens": "here",
        "target": {
          "path": ".github/CONTRIBUTING.md"
        }
      },
      "known": null,
      "summary": {
        "bytes": 96,
        "timestamp": 1795608000
      },
      "asked": [
        "GET /api/file?path=.github%2FCONTRIBUTING.md&metadata=1"
      ],
      "listed": false
    },
    "a served file the catalog leaves out, build/report.md": {
      "subject": {
        "kind": "file",
        "path": "build/report.md",
        "opens": "here",
        "target": {
          "path": "build/report.md"
        }
      },
      "known": null,
      "summary": {
        "bytes": 128,
        "timestamp": 1795608000
      },
      "asked": [
        "GET /api/file?path=build%2Freport.md&metadata=1"
      ],
      "listed": false
    },
    "a served file the catalog leaves out, alias.md": {
      "subject": {
        "kind": "file",
        "path": "alias.md",
        "opens": "here",
        "target": {
          "path": "alias.md"
        }
      },
      "known": null,
      "summary": {
        "bytes": 48,
        "timestamp": 1795608000
      },
      "asked": [
        "GET /api/file?path=alias.md&metadata=1"
      ],
      "listed": false
    },
    "a file the served folder lacks": {
      "subject": {
        "kind": "file",
        "path": "docs/old-guide.md",
        "opens": "here",
        "target": {
          "path": "docs/old-guide.md"
        }
      },
      "known": null,
      "summary": null,
      "asked": [
        "GET /api/file?path=docs%2Fold-guide.md&metadata=1"
      ],
      "listed": false
    },
    "a name with a percent sign": {
      "subject": {
        "kind": "file",
        "path": "notes/100%.md",
        "opens": "here",
        "target": {
          "path": "notes/100%25.md"
        }
      },
      "known": null,
      "summary": {
        "bytes": 64,
        "timestamp": 1795608000
      },
      "asked": [
        "GET /api/file?path=notes%2F100%2525.md&metadata=1"
      ],
      "listed": true
    },
    "a folder the tree has totaled": {
      "subject": {
        "kind": "folder",
        "path": "docs/",
        "opens": "here",
        "target": {
          "path": "docs/"
        }
      },
      "known": {
        "detail": "1 file",
        "bytes": 48
      },
      "summary": {
        "detail": "1 file",
        "bytes": 48
      },
      "asked": []
    },
    "the served root": {
      "subject": {
        "kind": "folder",
        "path": "",
        "opens": "here",
        "target": {
          "path": ""
        }
      },
      "known": {
        "detail": "3 files",
        "bytes": 112
      },
      "summary": {
        "detail": "3 files",
        "bytes": 112
      },
      "asked": []
    },
    "a folder it has not": {
      "subject": {
        "kind": "folder",
        "path": "src/",
        "opens": "here",
        "target": {
          "path": "src/"
        }
      },
      "known": null,
      "summary": null,
      "asked": []
    },
    "a file of a pinned revision": {
      "subject": {
        "kind": "file",
        "path": "docs/guide.md",
        "opens": "here",
        "target": {
          "path": "g1-ZG9jcw/g1-Z3VpZGUubWQ"
        }
      },
      "known": null,
      "summary": {
        "title": "Getting Started",
        "bytes": 48
      },
      "asked": [
        "GET /api/file?path=g1-ZG9jcw%2Fg1-Z3VpZGUubWQ&metadata=1"
      ],
      "listed": true
    },
    "a pinned revision's folder, linked with no closing slash": {
      "subject": {
        "kind": "file",
        "path": "docs",
        "opens": "here",
        "target": {
          "path": "g1-ZG9jcw"
        }
      },
      "known": null,
      "summary": null,
      "asked": [
        "GET /api/file?path=g1-ZG9jcw&metadata=1"
      ],
      "listed": false
    },
    "a file the pinned revision lacks": {
      "subject": {
        "kind": "file",
        "path": "docs/old-guide.md",
        "opens": "here",
        "target": {
          "path": "g1-ZG9jcw/g1-b2xkLWd1aWRlLm1k"
        }
      },
      "known": null,
      "summary": null,
      "asked": [
        "GET /api/file?path=g1-ZG9jcw%2Fg1-b2xkLWd1aWRlLm1k&metadata=1"
      ],
      "listed": false
    },
    "the pull request list": {
      "subject": {
        "kind": "pulls"
      },
      "known": null,
      "summary": null,
      "asked": []
    },
    "an issue, open": {
      "subject": {
        "kind": "issue",
        "number": 101
      },
      "known": null,
      "summary": {
        "title": "Track read-only issue views",
        "state": "open"
      },
      "asked": [
        "GET /api/plugin/github/issues?q=101&mode=quick"
      ]
    },
    "an issue, completed": {
      "subject": {
        "kind": "issue",
        "number": 102
      },
      "known": null,
      "summary": {
        "title": "Add issue state glyphs",
        "state": "completed"
      },
      "asked": [
        "GET /api/plugin/github/issues?q=102&mode=quick"
      ]
    },
    "an issue, not planned": {
      "subject": {
        "kind": "issue",
        "number": 103
      },
      "known": null,
      "summary": {
        "title": "Skip legacy widget",
        "state": "not_planned"
      },
      "asked": [
        "GET /api/plugin/github/issues?q=103&mode=quick"
      ]
    },
    "an issue link that names a cached pull request": {
      "subject": {
        "kind": "issue",
        "number": 15
      },
      "known": null,
      "summary": {
        "title": "docs: the rule for tooltips on links",
        "state": "merged"
      },
      "asked": [
        "GET /api/plugin/github/issues?q=15&mode=quick",
        "GET /api/plugin/github/pulls?q=15"
      ]
    },
    "an issue the catalog does not hold": {
      "subject": {
        "kind": "issue",
        "number": 999
      },
      "known": null,
      "summary": null,
      "asked": [
        "GET /api/plugin/github/issues?q=999&mode=quick",
        "GET /api/plugin/github/pulls?q=999"
      ]
    },
    "the open issue again": {
      "subject": {
        "kind": "issue",
        "number": 101
      },
      "known": {
        "title": "Track read-only issue views",
        "state": "open"
      },
      "summary": {
        "title": "Track read-only issue views",
        "state": "open"
      },
      "asked": []
    },
    "the issues list": {
      "subject": {
        "kind": "issues"
      },
      "known": null,
      "summary": null,
      "asked": []
    }
  },
  "prefetches": {
    "a pull request": {
      "subject": {
        "kind": "pull",
        "number": 12,
        "tab": "",
        "file": ""
      },
      "asked": [
        "GET /api/plugin/github/pull?number=12&warm=1"
      ],
      "assets": [
        "pull-request"
      ],
      "counterparts": []
    },
    "the same pull request again": {
      "subject": {
        "kind": "pull",
        "number": 12,
        "tab": "files",
        "file": "docs/guide.md"
      },
      "asked": [],
      "assets": [
        "pull-request"
      ],
      "counterparts": []
    },
    "an issue": {
      "subject": {
        "kind": "issue",
        "number": 101
      },
      "asked": [
        "GET /api/plugin/github/issue?number=101&warm=1"
      ],
      "assets": [
        "issue"
      ],
      "counterparts": []
    },
    "the same issue again": {
      "subject": {
        "kind": "issue",
        "number": 101
      },
      "asked": [],
      "assets": [
        "issue"
      ],
      "counterparts": []
    },
    "the issues list": {
      "subject": {
        "kind": "issues"
      },
      "asked": [],
      "assets": [
        "issue-list"
      ],
      "counterparts": []
    },
    "a stack": {
      "subject": {
        "kind": "stack",
        "number": 286,
        "file": ""
      },
      "asked": [],
      "assets": [
        "pull-stack"
      ],
      "counterparts": []
    },
    "a commit the repository has": {
      "subject": {
        "kind": "commit",
        "revision": "5ed518dc01e604da80e752ddd5ee4de4b6e14bd1"
      },
      "asked": [
        "GET /api/git/commit/5ed518dc01e604da80e752ddd5ee4de4b6e14bd1",
        "GET /api/plugin/diff/comparison?revision=5ed518dc01e604da80e752ddd5ee4de4b6e14bd1"
      ],
      "assets": [
        "diff"
      ],
      "counterparts": []
    },
    "a commit it lacks": {
      "subject": {
        "kind": "commit",
        "revision": "0123456789abcdef0123456789abcdef01234567"
      },
      "asked": [],
      "assets": [],
      "counterparts": []
    },
    "a file": {
      "subject": {
        "kind": "file",
        "path": "docs/guide.md",
        "opens": "here",
        "target": {
          "path": "docs/guide.md"
        }
      },
      "asked": [],
      "assets": [],
      "counterparts": [
        "/view/docs/guide.md"
      ]
    },
    "a folder": {
      "subject": {
        "kind": "folder",
        "path": "docs/",
        "opens": "here",
        "target": {
          "path": "docs/"
        }
      },
      "asked": [],
      "assets": [],
      "counterparts": [
        "/view/docs/"
      ]
    },
    "the served root": {
      "subject": {
        "kind": "folder",
        "path": "",
        "opens": "here",
        "target": {
          "path": ""
        }
      },
      "asked": [],
      "assets": [],
      "counterparts": [
        "/view/"
      ]
    },
    "a file of a pinned revision": {
      "subject": {
        "kind": "file",
        "path": "docs/guide.md",
        "opens": "here",
        "target": {
          "path": "g1-ZG9jcw/g1-Z3VpZGUubWQ"
        }
      },
      "asked": [],
      "assets": [],
      "counterparts": [
        "/view/g1-ZG9jcw/g1-Z3VpZGUubWQ"
      ]
    },
    "a file, on a page with no GitHub repository": {
      "subject": {
        "kind": "file",
        "path": "README.md",
        "opens": "here",
        "target": {
          "path": "README.md"
        }
      },
      "asked": [],
      "assets": [],
      "counterparts": []
    },
    "the pull request list": {
      "subject": {
        "kind": "pulls"
      },
      "asked": [],
      "assets": [
        "pull-request-list"
      ],
      "counterparts": []
    }
  },
  "a commit's card and prefetch together": {
    "subject": {
      "kind": "commit",
      "revision": "837bda622f37d716397d71eac1ca8abb7263e01f"
    },
    "summary": {
      "title": "Start the demo",
      "detail": "Ada Author",
      "timestamp": 1795176000
    },
    "asked": [
      "GET /api/git/commit/837bda622f37d716397d71eac1ca8abb7263e01f",
      "GET /api/plugin/diff/comparison?revision=837bda622f37d716397d71eac1ca8abb7263e01f"
    ],
    "assets": [
      "diff"
    ]
  },
  "requests": [
    "GET /api/plugin/github/pulls?q=12",
    "GET /api/plugin/github/pulls?q=13",
    "GET /api/plugin/github/pulls?q=14",
    "GET /api/plugin/github/pulls?q=14",
    "GET /api/plugin/github/pulls?q=15",
    "GET /api/plugin/github/pulls?q=99",
    "GET /api/plugin/github/pulls?q=98",
    "GET /api/plugin/github/pulls?q=98",
    "GET /api/plugin/github/pulls?q=12",
    "GET /api/plugin/github/stacks",
    "GET /api/plugin/github/stacks",
    "GET /api/plugin/github/stacks",
    "GET /api/plugin/github/stacks",
    "GET /api/git/commit/5ed518dc01e604da80e752ddd5ee4de4b6e14bd1",
    "GET /api/git/commit/0123456789abcdef0123456789abcdef01234567",
    "GET /api/git/commit/0123456789abcdef0123456789abcdef01234567",
    "GET /api/file?path=docs%2Fguide.md&metadata=1",
    "GET /api/file?path=docs%2Fguide.md&metadata=1",
    "GET /api/file?path=.github%2FCONTRIBUTING.md&metadata=1",
    "GET /api/file?path=build%2Freport.md&metadata=1",
    "GET /api/file?path=alias.md&metadata=1",
    "GET /api/file?path=docs%2Fold-guide.md&metadata=1",
    "GET /api/file?path=notes%2F100%2525.md&metadata=1",
    "GET /api/file?path=g1-ZG9jcw%2Fg1-Z3VpZGUubWQ&metadata=1",
    "GET /api/file?path=g1-ZG9jcw&metadata=1",
    "GET /api/file?path=g1-ZG9jcw%2Fg1-b2xkLWd1aWRlLm1k&metadata=1",
    "GET /api/plugin/github/issues?q=101&mode=quick",
    "GET /api/plugin/github/issues?q=102&mode=quick",
    "GET /api/plugin/github/issues?q=103&mode=quick",
    "GET /api/plugin/github/issues?q=15&mode=quick",
    "GET /api/plugin/github/pulls?q=15",
    "GET /api/plugin/github/issues?q=999&mode=quick",
    "GET /api/plugin/github/pulls?q=999",
    "GET /api/plugin/github/pull?number=12&warm=1",
    "GET /api/plugin/github/issue?number=101&warm=1",
    "GET /api/git/commit/5ed518dc01e604da80e752ddd5ee4de4b6e14bd1",
    "GET /api/plugin/diff/comparison?revision=5ed518dc01e604da80e752ddd5ee4de4b6e14bd1",
    "GET /api/git/commit/837bda622f37d716397d71eac1ca8abb7263e01f",
    "GET /api/plugin/diff/comparison?revision=837bda622f37d716397d71eac1ca8abb7263e01f"
  ],
  "aborted": []
}
? 0
```

<!-- This document follows common-doc-guidelines.md.
See github.com/jlevy/practical-prose and review guidelines before editing.
-->
