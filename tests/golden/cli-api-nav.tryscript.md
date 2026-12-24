---
sandbox: true
path:
  - ../../.venv/bin
env:
  TERM: "dumb"
  TZ: "UTC"
  METABROWSER_PLUGINS_DIRS: ""
  METABROWSER_LOG_LEVEL: "WARNING"
before: >-
  mkdir -p navroot/docs &&
  printf '# Sample\n' > navroot/README.md &&
  printf 'plain\n' > navroot/notes.txt &&
  printf 'nested\n' > navroot/docs/a.md &&
  touch -t 202311142213.20 navroot/README.md navroot/notes.txt navroot/docs/a.md
  navroot/docs navroot
---
# Golden tests: the navigation routes through `--api`

`/api/rollup` drives Folder Overview and the treemap, `/api/recent` the recency window,
and `/api/activity` the active-file badges.
None had a transcript.

Mtimes are pinned so the recency window and rollup tallies are deterministic.

This transcript uses the default discovery budget, so `truncated` is `false`. The budget
comes from the global inventory setting.
The rollup request has no parameter that changes it.
`test_rollup_route_reports_a_truncated_index` in `tests/test_rollup_route.py` pins the
truncated case by lowering the budget.

## Test: a folder rollup

```console
$ metab api '/api/rollup?path=.&depth=1' -C navroot
api: /api/rollup?path=.&depth=1
status: 200
{
  "root": "<ROOT>",
  "path": "",
  "node": {
    "name": "navroot",
    "path": "",
    "type": "dir",
    "state": "complete",
    "total_files": 3,
    "total_size": 22,
    "unignored_files": 3,
    "unignored_size": 22,
    "mtime": 1700000000.0,
    "gitignored": false,
    "dominant_ext": ".md",
    "children": [
      {
        "name": "README.md",
        "path": "README.md",
        "type": "file",
        "size": 9,
        "mtime": 1700000000.0,
        "ext": ".md",
        "gitignored": false
      },
      {
        "name": "docs",
        "path": "docs",
        "type": "dir",
        "state": "complete",
        "total_files": 1,
        "total_size": 7,
        "unignored_files": 1,
        "unignored_size": 7,
        "mtime": 1700000000.0,
        "gitignored": false,
        "dominant_ext": ".md",
        "children": null
      },
      {
        "name": "notes.txt",
        "path": "notes.txt",
        "type": "file",
        "size": 6,
        "mtime": 1700000000.0,
        "ext": ".txt",
        "gitignored": false
      }
    ]
  },
  "ext_tallies": [
    [
      ".md",
      2,
      16,
      2,
      16
    ],
    [
      ".txt",
      1,
      6,
      1,
      6
    ]
  ],
  "file_type_breakdown": {
    "schema": "file-type-breakdown-v1",
    "registry": {
      "schema_version": 5,
      "revision": 6,
      "fingerprint": "543bdc2b720f4c582a4e6df8c815fb0408a6fa39b9e52629fa18db2d8b3513c6"
    },
    "metrics": {
      "all": {
        "files": 3,
        "bytes": 22
      },
      "unignored": {
        "files": 3,
        "bytes": 22
      }
    },
    "groups": [
      {
        "id": "docs",
        "families": [
          {
            "id": "markdown",
            "metrics": {
              "all": {
                "files": 2,
                "bytes": 16
              },
              "unignored": {
                "files": 2,
                "bytes": 16
              }
            },
            "extensions": [
              {
                "extension": ".md",
                "metrics": {
                  "all": {
                    "files": 2,
                    "bytes": 16
                  },
                  "unignored": {
                    "files": 2,
                    "bytes": 16
                  }
                }
              }
            ]
          },
          {
            "id": "plain-text",
            "metrics": {
              "all": {
                "files": 1,
                "bytes": 6
              },
              "unignored": {
                "files": 1,
                "bytes": 6
              }
            },
            "extensions": [
              {
                "extension": ".txt",
                "metrics": {
                  "all": {
                    "files": 1,
                    "bytes": 6
                  },
                  "unignored": {
                    "files": 1,
                    "bytes": 6
                  }
                }
              }
            ]
          }
        ]
      }
    ],
    "no_extension": {
      "metrics": {
        "all": {
          "files": 0,
          "bytes": 0
        },
        "unignored": {
          "files": 0,
          "bytes": 0
        }
      },
      "filenames": [],
      "others": null
    },
    "remaining_types": {
      "metrics": {
        "all": {
          "files": 0,
          "bytes": 0
        },
        "unignored": {
          "files": 0,
          "bytes": 0
        }
      },
      "extensions": [],
      "others": null
    }
  },
  "file_type_legend": {
    "schema": "file-type-legend-v1",
    "limit": 9,
    "minimum_share_percent": 1,
    "files": {
      "all": {
        "total": 3,
        "named": [
          {
            "family": "markdown",
            "value": 2
          },
          {
            "family": "plain-text",
            "value": 1
          }
        ],
        "other": 0
      },
      "unignored": {
        "total": 3,
        "named": [
          {
            "family": "markdown",
            "value": 2
          },
          {
            "family": "plain-text",
            "value": 1
          }
        ],
        "other": 0
      }
    },
    "bytes": {
      "all": {
        "total": 22,
        "named": [
          {
            "family": "markdown",
            "value": 16
          },
          {
            "family": "plain-text",
            "value": 6
          }
        ],
        "other": 0
      },
      "unignored": {
        "total": 22,
        "named": [
          {
            "family": "markdown",
            "value": 16
          },
          {
            "family": "plain-text",
            "value": 6
          }
        ],
        "other": 0
      }
    }
  },
  "index_status": "done",
  "indexed_files": 3,
  "max_files": 1000000,
  "truncated": false
}
? 0
```

## Test: a rollup with no children

```console
$ metab api '/api/rollup?path=docs&depth=0' -C navroot
api: /api/rollup?path=docs&depth=0
status: 200
{
  "root": "<ROOT>",
  "path": "docs",
  "node": {
    "name": "docs",
    "path": "docs",
    "type": "dir",
    "state": "complete",
    "total_files": 1,
    "total_size": 7,
    "unignored_files": 1,
    "unignored_size": 7,
    "mtime": 1700000000.0,
    "gitignored": false,
    "dominant_ext": ".md",
    "children": null
  },
  "ext_tallies": [
    [
      ".md",
      1,
      7,
      1,
      7
    ]
  ],
  "file_type_breakdown": {
    "schema": "file-type-breakdown-v1",
    "registry": {
      "schema_version": 5,
      "revision": 6,
      "fingerprint": "543bdc2b720f4c582a4e6df8c815fb0408a6fa39b9e52629fa18db2d8b3513c6"
    },
    "metrics": {
      "all": {
        "files": 1,
        "bytes": 7
      },
      "unignored": {
        "files": 1,
        "bytes": 7
      }
    },
    "groups": [
      {
        "id": "docs",
        "families": [
          {
            "id": "markdown",
            "metrics": {
              "all": {
                "files": 1,
                "bytes": 7
              },
              "unignored": {
                "files": 1,
                "bytes": 7
              }
            },
            "extensions": [
              {
                "extension": ".md",
                "metrics": {
                  "all": {
                    "files": 1,
                    "bytes": 7
                  },
                  "unignored": {
                    "files": 1,
                    "bytes": 7
                  }
                }
              }
            ]
          }
        ]
      }
    ],
    "no_extension": {
      "metrics": {
        "all": {
          "files": 0,
          "bytes": 0
        },
        "unignored": {
          "files": 0,
          "bytes": 0
        }
      },
      "filenames": [],
      "others": null
    },
    "remaining_types": {
      "metrics": {
        "all": {
          "files": 0,
          "bytes": 0
        },
        "unignored": {
          "files": 0,
          "bytes": 0
        }
      },
      "extensions": [],
      "others": null
    }
  },
  "file_type_legend": {
    "schema": "file-type-legend-v1",
    "limit": 9,
    "minimum_share_percent": 1,
    "files": {
      "all": {
        "total": 1,
        "named": [
          {
            "family": "markdown",
            "value": 1
          }
        ],
        "other": 0
      },
      "unignored": {
        "total": 1,
        "named": [
          {
            "family": "markdown",
            "value": 1
          }
        ],
        "other": 0
      }
    },
    "bytes": {
      "all": {
        "total": 7,
        "named": [
          {
            "family": "markdown",
            "value": 7
          }
        ],
        "other": 0
      },
      "unignored": {
        "total": 7,
        "named": [
          {
            "family": "markdown",
            "value": 7
          }
        ],
        "other": 0
      }
    }
  },
  "index_status": "done",
  "indexed_files": 3,
  "max_files": 1000000,
  "truncated": false
}
? 0
```

## Test: the complete recency model is nonempty

```console
$ metab api '/api/recent?window=all' -C navroot
api: /api/recent?window=all
status: 200
{
  "root": "<ROOT>",
  "entries_flat": [
    {
      "name": "README.md",
      "path": "README.md",
      "type": "file",
      "size": 9,
      "mtime": 1700000000.0,
      "ext": ".md"
    },
    {
      "name": "a.md",
      "path": "docs/a.md",
      "type": "file",
      "size": 7,
      "mtime": 1700000000.0,
      "ext": ".md"
    },
    {
      "name": "notes.txt",
      "path": "notes.txt",
      "type": "file",
      "size": 6,
      "mtime": 1700000000.0,
      "ext": ".txt"
    }
  ],
  "gitignored_dirs": [],
  "window": "all",
  "limit": 5000,
  "total_matching": 3,
  "total_matching_exact": true,
  "truncated": false,
  "tally_cache_status": "done"
}
? 0
```

## Test: Recent applies the full filter before clustering and capping

```console
$ metab api '/api/recent?window=all&types=.md&min_size=7&include_ignored=0' -C navroot
api: /api/recent?window=all&types=.md&min_size=7&include_ignored=0
status: 200
{
  "root": "<ROOT>",
  "entries_flat": [
    {
      "name": "README.md",
      "path": "README.md",
      "type": "file",
      "size": 9,
      "mtime": 1700000000.0,
      "ext": ".md"
    },
    {
      "name": "a.md",
      "path": "docs/a.md",
      "type": "file",
      "size": 7,
      "mtime": 1700000000.0,
      "ext": ".md"
    }
  ],
  "gitignored_dirs": [],
  "window": "all",
  "limit": 5000,
  "total_matching": 2,
  "total_matching_exact": true,
  "truncated": false,
  "tally_cache_status": "done"
}
? 0
```

## Test: a recency window that excludes the fixture’s pinned mtimes

```console
$ metab api '/api/recent?window=live' -C navroot
api: /api/recent?window=live
status: 200
{
  "root": "<ROOT>",
  "entries_flat": [],
  "gitignored_dirs": [],
  "window": "live",
  "limit": 5000,
  "total_matching": 0,
  "total_matching_exact": true,
  "truncated": false,
  "tally_cache_status": "done"
}
? 0
```

## Test: active files

This pins reachability and the envelope, not activity.
A file is active only when the tracker sees its size or mtime change between two of its
polls, and a one-shot `metab` process ends before a second poll can run, so no fixture
can make `active_files` nonempty here.
Two tests in `tests/test_browser_active_tracker.py` cover the nonempty case:
`test_tick_refreshes_facts_then_marks_the_overlay_active` drives the tracker across two
polls and asserts the file is marked active, and
`test_api_activity_reads_the_same_overlay_snapshot` reads a nonempty `active_files` back
through this route’s handler.

```console
$ metab api /api/activity -C navroot
api: /api/activity
status: 200
{
  "active_files": [],
  "poll_interval_ms": 5000
}
? 0
```
