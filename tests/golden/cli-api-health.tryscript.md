---
sandbox: true
path:
  - ../../.venv/bin
env:
  TERM: "dumb"
  TZ: "UTC"
  METABROWSER_PLUGINS_DIRS: ""
  METABROWSER_LOG_LEVEL: "ERROR"
  METABROWSER_EVENT_LOG: "0"
  METABROWSER_NETWORK_PROBE: "0"
  METABROWSER_ORIGIN_STORE: "0"
  GIT_CONFIG_GLOBAL: "/dev/null"
  GIT_CONFIG_SYSTEM: "/dev/null"
  GIT_AUTHOR_NAME: "Test"
  GIT_AUTHOR_EMAIL: "test@example.com"
  GIT_COMMITTER_NAME: "Test"
  GIT_COMMITTER_EMAIL: "test@example.com"
  GIT_AUTHOR_DATE: "2020-01-01T00:00:00Z"
  GIT_COMMITTER_DATE: "2020-01-01T00:00:00Z"
before: >-
  unset GIT_DIR GIT_WORK_TREE GIT_INDEX_FILE GIT_COMMON_DIR GIT_OBJECT_DIRECTORY GIT_ALTERNATE_OBJECT_DIRECTORIES GIT_PREFIX GIT_NAMESPACE GIT_CEILING_DIRECTORIES METABROWSER_OFFLINE METABROWSER_STATE_DIR XDG_STATE_HOME &&
  mkdir -p plainroot checkout &&
  printf 'hello\n' > plainroot/README.md &&
  cd checkout &&
  git init -q --initial-branch=main . &&
  printf 'hello\n' > README.md &&
  git add -A &&
  git commit -q -m 'first commit' &&
  cd .. &&
  install -d -m 700 state state/events &&
  install -m 600 "$TRYSCRIPT_TEST_DIR/../fixtures/event-log/events-20261119T210201Z-p4242-000.jsonl"
  state/events/ &&
  touch -t 202611192103.41 state/events/events-20261119T210201Z-p4242-000.jsonl
---
# Golden tests: `GET /api/health` and live `/api/event-log/view/*` routes

`GET /api/health` reports the server’s in-memory reachability level, mode, per-host
connectivity state, subsystem summaries, event-log status, and rolling `ActivityMeter`
buckets (`ACTIVITY_WINDOW_S` and `ACTIVITY_BUCKET_S` in `event_log.py`) with zero
subprocesses and zero disk scans.
`GET /api/event-log/view/{timeline,slowest,kinds,errors}` serves the four structured
event-log views over the active segment plus live in-memory open spans, with optional
`filter=network` scoping or multi-category `traffic=api,git_sync,local,link` filtering.

## Test: plain folder health is online and excludes self-observation

```console
$ metab api /api/health -C plainroot
api: /api/health
status: 200
{
  "level": "online",
  "mode": "folder",
  "connectivity": {
    "state": "online",
    "cause": null,
    "manual_offline": false,
    "constrained": false,
    "recovery_epoch": 0,
    "hosts": {},
    "recent_transitions": []
  },
  "subsystems": [
    {
      "id": "watcher",
      "level": "online",
      "summary": "Watching folder for changes.",
      "last_ok_at": null,
      "refreshing": false,
      "reset_at": null,
      "consecutive_failures": 0
    },
    {
      "id": "event_log",
      "level": "online",
      "summary": "Activity log is turned off.",
      "last_ok_at": null,
      "refreshing": false,
      "reset_at": null,
      "consecutive_failures": 0
    }
  ],
  "activity": {
    "bucket_s": 10,
    "rate_window_s": 10,
    "window_s": 240,
    "in_flight": {
      "api": 0,
      "git_sync": 0,
      "tool": 0,
      "local": 0,
      "by_tool": {},
      "names": []
    },
    "tools": {},
    "buckets": [
      [
        0,
        0,
        0,
        0,
        0,
        0,
        0
      ],
      [
        0,
        0,
        0,
        0,
        0,
        0,
        0
      ],
      [
        0,
        0,
        0,
        0,
        0,
        0,
        0
      ],
      [
        0,
        0,
        0,
        0,
        0,
        0,
        0
      ],
      [
        0,
        0,
        0,
        0,
        0,
        0,
        0
      ],
      [
        0,
        0,
        0,
        0,
        0,
        0,
        0
      ],
      [
        0,
        0,
        0,
        0,
        0,
        0,
        0
      ],
      [
        0,
        0,
        0,
        0,
        0,
        0,
        0
      ],
      [
        0,
        0,
        0,
        0,
        0,
        0,
        0
      ],
      [
        0,
        0,
        0,
        0,
        0,
        0,
        0
      ],
      [
        0,
        0,
        0,
        0,
        0,
        0,
        0
      ],
      [
        0,
        0,
        0,
        0,
        0,
        0,
        0
      ],
      [
        0,
        0,
        0,
        0,
        0,
        0,
        0
      ],
      [
        0,
        0,
        0,
        0,
        0,
        0,
        0
      ],
      [
        0,
        0,
        0,
        0,
        0,
        0,
        0
      ],
      [
        0,
        0,
        0,
        0,
        0,
        0,
        0
      ],
      [
        0,
        0,
        0,
        0,
        0,
        0,
        0
      ],
      [
        0,
        0,
        0,
        0,
        0,
        0,
        0
      ],
      [
        0,
        0,
        0,
        0,
        0,
        0,
        0
      ],
      [
        0,
        0,
        0,
        0,
        0,
        0,
        0
      ],
      [
        0,
        0,
        0,
        0,
        0,
        0,
        0
      ],
      [
        0,
        0,
        0,
        0,
        0,
        0,
        0
      ],
      [
        0,
        0,
        0,
        0,
        0,
        0,
        0
      ],
      [
        0,
        0,
        0,
        0,
        0,
        0,
        0
      ]
    ]
  },
  "event_log": {
    "state": "disabled",
    "summary": "Activity log is turned off.",
    "directory": "~/.local/state/metabrowser/events"
  }
}
? 0
```

## Test: checkout mode and manual offline flag surface in `/api/health`

```console
$ metab api --offline /api/health -C checkout
api: /api/health
status: 200
{
  "level": "manual_offline",
  "mode": "checkout",
  "connectivity": {
    "state": "manual_offline",
    "cause": null,
    "manual_offline": true,
    "constrained": false,
    "recovery_epoch": 0,
    "hosts": {},
    "recent_transitions": []
  },
  "subsystems": [
    {
      "id": "watcher",
      "level": "online",
      "summary": "Watching folder for changes.",
      "last_ok_at": null,
      "refreshing": false,
      "reset_at": null,
      "consecutive_failures": 0
    },
    {
      "id": "event_log",
      "level": "online",
      "summary": "Activity log is turned off.",
      "last_ok_at": null,
      "refreshing": false,
      "reset_at": null,
      "consecutive_failures": 0
    }
  ],
  "activity": {
    "bucket_s": 10,
    "rate_window_s": 10,
    "window_s": 240,
    "in_flight": {
      "api": 0,
      "git_sync": 0,
      "tool": 0,
      "local": 0,
      "by_tool": {},
      "names": []
    },
    "tools": {},
    "buckets": [
      [
        0,
        0,
        0,
        0,
        0,
        0,
        0
      ],
      [
        0,
        0,
        0,
        0,
        0,
        0,
        0
      ],
      [
        0,
        0,
        0,
        0,
        0,
        0,
        0
      ],
      [
        0,
        0,
        0,
        0,
        0,
        0,
        0
      ],
      [
        0,
        0,
        0,
        0,
        0,
        0,
        0
      ],
      [
        0,
        0,
        0,
        0,
        0,
        0,
        0
      ],
      [
        0,
        0,
        0,
        0,
        0,
        0,
        0
      ],
      [
        0,
        0,
        0,
        0,
        0,
        0,
        0
      ],
      [
        0,
        0,
        0,
        0,
        0,
        0,
        0
      ],
      [
        0,
        0,
        0,
        0,
        0,
        0,
        0
      ],
      [
        0,
        0,
        0,
        0,
        0,
        0,
        0
      ],
      [
        0,
        0,
        0,
        0,
        0,
        0,
        0
      ],
      [
        0,
        0,
        0,
        0,
        0,
        0,
        0
      ],
      [
        0,
        0,
        0,
        0,
        0,
        0,
        0
      ],
      [
        0,
        0,
        0,
        0,
        0,
        0,
        0
      ],
      [
        0,
        0,
        0,
        0,
        0,
        0,
        0
      ],
      [
        0,
        0,
        0,
        0,
        0,
        0,
        0
      ],
      [
        0,
        0,
        0,
        0,
        0,
        0,
        0
      ],
      [
        0,
        0,
        0,
        0,
        0,
        0,
        0
      ],
      [
        0,
        0,
        0,
        0,
        0,
        0,
        0
      ],
      [
        0,
        0,
        0,
        0,
        0,
        0,
        0
      ],
      [
        0,
        0,
        0,
        0,
        0,
        0,
        0
      ],
      [
        0,
        0,
        0,
        0,
        0,
        0,
        0
      ],
      [
        0,
        0,
        0,
        0,
        0,
        0,
        0
      ]
    ]
  },
  "event_log": {
    "state": "disabled",
    "summary": "Activity log is turned off.",
    "directory": "~/.local/state/metabrowser/events"
  }
}
? 0
```

## Test: live event-log views with network filter

```console
$ METABROWSER_STATE_DIR=$PWD/state metab api '/api/event-log/view/timeline?filter=network&limit=2' -C plainroot
api: /api/event-log/view/timeline?filter=network&limit=2
status: 200
{
  "view": "timeline",
  "log": {
    "schema_version": 1,
    "kinds": [
      "request",
      "job",
      "subprocess",
      "browser",
      "lifecycle",
      "loop",
      "probe",
      "connectivity"
    ],
    "outcomes": [
      "ok",
      "failed",
      "timeout",
      "cancelled",
      "abandoned",
      "never_completed",
      "in_progress"
    ],
    "traffic": [
      "api",
      "git_sync",
      "tool",
      "local",
      "link"
    ],
    "edges_ms": [
      1.0,
      10.0,
      100.0,
      500.0,
      2000.0,
      10000.0
    ],
    "bytes": 3130,
    "records": 13,
    "skipped": 2,
    "spans": 2,
    "unfinished": 1,
    "started": "2026-11-19T21:02:34.756Z",
    "ended": "2026-11-19T21:03:40.515Z",
    "extent_ms": 65758.8,
    "pids": [
      4242
    ],
    "continues": false
  },
  "query": {
    "kind": [],
    "outcome": [],
    "name": null,
    "client": null,
    "cause": null,
    "min_ms": null
  },
  "order": "oldest",
  "parent": null,
  "total": 2,
  "offset": 0,
  "limit": 2,
  "max_limit": 1000,
  "has_more": false,
  "rows": [
    {
      "type": "span",
      "key": "4242:9",
      "kind": "subprocess",
      "traffic": "api",
      "provider": "github",
      "tool": "gh",
      "name": "gh auth",
      "cli": "gh auth status --active --hostname github.com --json hosts",
      "summary": "Check active GitHub CLI account",
      "params": {
        "subcommand": "auth status",
        "hostname": "github.com",
        "flags": [
          "--active",
          "--json",
          "hosts"
        ]
      },
      "caller": {
        "job": "mirror_refresh.MirrorSession._pull_job",
        "job_label": "Refresh pull request #615",
        "job_key": "demo:pull/615",
        "request": "POST /api/plugin/github/pull-refresh"
      },
      "start_ms": 0.0,
      "dur_ms": 15007.8,
      "outcome": "timeout",
      "state": "ended",
      "client": null,
      "pid": 4242,
      "span": 9,
      "parent": null,
      "attrs": {
        "args": [
          "auth",
          "status",
          "--active",
          "--hostname",
          "github.com",
          "--json",
          "hosts"
        ],
        "timeout_s": 15.0,
        "stdout_bytes": 0,
        "stderr_tail": "",
        "stalled": "before any answer"
      },
      "elapsed_ms": 15007.8,
      "children": 0,
      "below": 0,
      "matched": true
    },
    {
      "type": "span",
      "key": "4242:12",
      "kind": "job",
      "traffic": "local",
      "name": "comparison_cache.manifest",
      "summary": "Build diff file list",
      "caller": {
        "request": "GET /api/plugin/github/pull-comparison",
        "request_query": "number=615&left=4922384&right=519dabc&base_policy=merge_base"
      },
      "start_ms": 35755.8,
      "dur_ms": null,
      "outcome": null,
      "state": "unfinished",
      "client": null,
      "pid": 4242,
      "span": 12,
      "parent": null,
      "attrs": {
        "key": "store 4922384 519dabc merge_base"
      },
      "elapsed_ms": 30003.0,
      "opens": 3,
      "children": 0,
      "below": 0,
      "matched": true
    }
  ],
  "file": "events-20261119T210201Z-p4242-000.jsonl",
  "filter": "network"
}
? 0
```

```console
$ METABROWSER_STATE_DIR=$PWD/state metab api '/api/event-log/view/slowest?filter=network&limit=2' -C plainroot
api: /api/event-log/view/slowest?filter=network&limit=2
status: 200
{
  "view": "slowest",
  "log": {
    "schema_version": 1,
    "kinds": [
      "request",
      "job",
      "subprocess",
      "browser",
      "lifecycle",
      "loop",
      "probe",
      "connectivity"
    ],
    "outcomes": [
      "ok",
      "failed",
      "timeout",
      "cancelled",
      "abandoned",
      "never_completed",
      "in_progress"
    ],
    "traffic": [
      "api",
      "git_sync",
      "tool",
      "local",
      "link"
    ],
    "edges_ms": [
      1.0,
      10.0,
      100.0,
      500.0,
      2000.0,
      10000.0
    ],
    "bytes": 3130,
    "records": 13,
    "skipped": 2,
    "spans": 2,
    "unfinished": 1,
    "started": "2026-11-19T21:02:34.756Z",
    "ended": "2026-11-19T21:03:40.515Z",
    "extent_ms": 65758.8,
    "pids": [
      4242
    ],
    "continues": false
  },
  "query": {
    "kind": [],
    "outcome": [],
    "name": null,
    "client": null,
    "cause": null,
    "min_ms": null
  },
  "edges_ms": [
    1.0,
    10.0,
    100.0,
    500.0,
    2000.0,
    10000.0
  ],
  "histogram": [
    0,
    0,
    0,
    0,
    0,
    0,
    2
  ],
  "timed": 2,
  "limit": 2,
  "max_limit": 1000,
  "items": [
    {
      "type": "span",
      "key": "4242:12",
      "kind": "job",
      "traffic": "local",
      "name": "comparison_cache.manifest",
      "summary": "Build diff file list",
      "caller": {
        "request": "GET /api/plugin/github/pull-comparison",
        "request_query": "number=615&left=4922384&right=519dabc&base_policy=merge_base"
      },
      "start_ms": 35755.8,
      "dur_ms": null,
      "outcome": null,
      "state": "unfinished",
      "client": null,
      "pid": 4242,
      "span": 12,
      "parent": null,
      "attrs": {
        "key": "store 4922384 519dabc merge_base"
      },
      "elapsed_ms": 30003.0,
      "opens": 3,
      "path": []
    },
    {
      "type": "span",
      "key": "4242:9",
      "kind": "subprocess",
      "traffic": "api",
      "provider": "github",
      "tool": "gh",
      "name": "gh auth",
      "cli": "gh auth status --active --hostname github.com --json hosts",
      "summary": "Check active GitHub CLI account",
      "params": {
        "subcommand": "auth status",
        "hostname": "github.com",
        "flags": [
          "--active",
          "--json",
          "hosts"
        ]
      },
      "caller": {
        "job": "mirror_refresh.MirrorSession._pull_job",
        "job_label": "Refresh pull request #615",
        "job_key": "demo:pull/615",
        "request": "POST /api/plugin/github/pull-refresh"
      },
      "start_ms": 0.0,
      "dur_ms": 15007.8,
      "outcome": "timeout",
      "state": "ended",
      "client": null,
      "pid": 4242,
      "span": 9,
      "parent": null,
      "attrs": {
        "args": [
          "auth",
          "status",
          "--active",
          "--hostname",
          "github.com",
          "--json",
          "hosts"
        ],
        "timeout_s": 15.0,
        "stdout_bytes": 0,
        "stderr_tail": "",
        "stalled": "before any answer"
      },
      "elapsed_ms": 15007.8,
      "path": []
    }
  ],
  "file": "events-20261119T210201Z-p4242-000.jsonl",
  "filter": "network"
}
? 0
```

```console
$ METABROWSER_STATE_DIR=$PWD/state metab api '/api/event-log/view/kinds?filter=network' -C plainroot
api: /api/event-log/view/kinds?filter=network
status: 200
{
  "view": "kinds",
  "log": {
    "schema_version": 1,
    "kinds": [
      "request",
      "job",
      "subprocess",
      "browser",
      "lifecycle",
      "loop",
      "probe",
      "connectivity"
    ],
    "outcomes": [
      "ok",
      "failed",
      "timeout",
      "cancelled",
      "abandoned",
      "never_completed",
      "in_progress"
    ],
    "traffic": [
      "api",
      "git_sync",
      "tool",
      "local",
      "link"
    ],
    "edges_ms": [
      1.0,
      10.0,
      100.0,
      500.0,
      2000.0,
      10000.0
    ],
    "bytes": 3130,
    "records": 13,
    "skipped": 2,
    "spans": 2,
    "unfinished": 1,
    "started": "2026-11-19T21:02:34.756Z",
    "ended": "2026-11-19T21:03:40.515Z",
    "extent_ms": 65758.8,
    "pids": [
      4242
    ],
    "continues": false
  },
  "query": {
    "kind": [],
    "outcome": [],
    "name": null,
    "client": null,
    "cause": null,
    "min_ms": null
  },
  "edges_ms": [
    1.0,
    10.0,
    100.0,
    500.0,
    2000.0,
    10000.0
  ],
  "histogram": [
    0,
    0,
    0,
    0,
    0,
    0,
    2
  ],
  "kinds": [
    {
      "kind": "job",
      "count": 1,
      "timed": 1,
      "outcomes": {
        "unfinished": 1
      },
      "p50_ms": 30003.0,
      "p95_ms": 30003.0,
      "max_ms": 30003.0,
      "total_ms": 30003.0,
      "histogram": [
        0,
        0,
        0,
        0,
        0,
        0,
        1
      ],
      "names": [
        {
          "name": "comparison_cache.manifest",
          "count": 1,
          "failed": 1,
          "p50_ms": 30003.0,
          "p95_ms": 30003.0,
          "max_ms": 30003.0,
          "total_ms": 30003.0
        }
      ],
      "names_more": 0
    },
    {
      "kind": "subprocess",
      "count": 1,
      "timed": 1,
      "outcomes": {
        "timeout": 1
      },
      "p50_ms": 15007.8,
      "p95_ms": 15007.8,
      "max_ms": 15007.8,
      "total_ms": 15007.8,
      "histogram": [
        0,
        0,
        0,
        0,
        0,
        0,
        1
      ],
      "names": [
        {
          "name": "gh auth",
          "count": 1,
          "failed": 1,
          "p50_ms": 15007.8,
          "p95_ms": 15007.8,
          "max_ms": 15007.8,
          "total_ms": 15007.8
        }
      ],
      "names_more": 0
    }
  ],
  "file": "events-20261119T210201Z-p4242-000.jsonl",
  "filter": "network"
}
? 0
```

```console
$ METABROWSER_STATE_DIR=$PWD/state metab api '/api/event-log/view/errors?filter=network' -C plainroot
api: /api/event-log/view/errors?filter=network
status: 200
{
  "view": "errors",
  "log": {
    "schema_version": 1,
    "kinds": [
      "request",
      "job",
      "subprocess",
      "browser",
      "lifecycle",
      "loop",
      "probe",
      "connectivity"
    ],
    "outcomes": [
      "ok",
      "failed",
      "timeout",
      "cancelled",
      "abandoned",
      "never_completed",
      "in_progress"
    ],
    "traffic": [
      "api",
      "git_sync",
      "tool",
      "local",
      "link"
    ],
    "edges_ms": [
      1.0,
      10.0,
      100.0,
      500.0,
      2000.0,
      10000.0
    ],
    "bytes": 3130,
    "records": 13,
    "skipped": 2,
    "spans": 2,
    "unfinished": 1,
    "started": "2026-11-19T21:02:34.756Z",
    "ended": "2026-11-19T21:03:40.515Z",
    "extent_ms": 65758.8,
    "pids": [
      4242
    ],
    "continues": false
  },
  "kinds": [],
  "failures": 1,
  "causes": [
    {
      "cause": "timeout",
      "source": "outcome",
      "count": 1,
      "kinds": {
        "subprocess": 1
      },
      "names": {
        "gh auth": 1
      },
      "first": "2026-11-19T21:02:49.764Z",
      "last": "2026-11-19T21:02:49.764Z",
      "message": "timed out before any answer",
      "addresses": [],
      "examples": [
        {
          "ts": "2026-11-19T21:02:49.764Z",
          "key": "4242:9",
          "pid": 4242,
          "span": 9,
          "kind": "subprocess",
          "name": "gh auth",
          "outcome": "timeout",
          "dur_ms": 15007.8,
          "address": null,
          "path": [],
          "cli": "gh auth status --active --hostname github.com --json hosts",
          "summary": "Check active GitHub CLI account",
          "caller": {
            "job": "mirror_refresh.MirrorSession._pull_job",
            "job_label": "Refresh pull request #615",
            "job_key": "demo:pull/615",
            "request": "POST /api/plugin/github/pull-refresh"
          }
        }
      ]
    }
  ],
  "connectivity": [],
  "probe": null,
  "page_reports": {
    "count": 0,
    "outcomes": {},
    "names": {},
    "examples": []
  },
  "unfinished": {
    "total": 1,
    "shown": 1,
    "rows": [
      {
        "type": "span",
        "key": "4242:12",
        "kind": "job",
        "traffic": "local",
        "name": "comparison_cache.manifest",
        "summary": "Build diff file list",
        "caller": {
          "request": "GET /api/plugin/github/pull-comparison",
          "request_query": "number=615&left=4922384&right=519dabc&base_policy=merge_base"
        },
        "start_ms": 35755.8,
        "dur_ms": null,
        "outcome": null,
        "state": "unfinished",
        "client": null,
        "pid": 4242,
        "span": 12,
        "parent": null,
        "attrs": {
          "key": "store 4922384 519dabc merge_base"
        },
        "elapsed_ms": 30003.0,
        "opens": 3,
        "path": []
      }
    ]
  },
  "not_failures": {},
  "file": "events-20261119T210201Z-p4242-000.jsonl",
  "filter": "network"
}
? 0
```

```console
$ METABROWSER_STATE_DIR=$PWD/state metab api '/api/event-log/view/timeline?traffic=api&limit=2' -C plainroot
api: /api/event-log/view/timeline?traffic=api&limit=2
status: 200
{
  "view": "timeline",
  "log": {
    "schema_version": 1,
    "kinds": [
      "request",
      "job",
      "subprocess",
      "browser",
      "lifecycle",
      "loop",
      "probe",
      "connectivity"
    ],
    "outcomes": [
      "ok",
      "failed",
      "timeout",
      "cancelled",
      "abandoned",
      "never_completed",
      "in_progress"
    ],
    "traffic": [
      "api",
      "git_sync",
      "tool",
      "local",
      "link"
    ],
    "edges_ms": [
      1.0,
      10.0,
      100.0,
      500.0,
      2000.0,
      10000.0
    ],
    "bytes": 3130,
    "records": 13,
    "skipped": 2,
    "spans": 1,
    "unfinished": 0,
    "started": "2026-11-19T21:02:34.756Z",
    "ended": "2026-11-19T21:03:40.515Z",
    "extent_ms": 65758.8,
    "pids": [
      4242
    ],
    "continues": false
  },
  "query": {
    "kind": [],
    "outcome": [],
    "name": null,
    "client": null,
    "cause": null,
    "min_ms": null
  },
  "order": "oldest",
  "parent": null,
  "total": 1,
  "offset": 0,
  "limit": 2,
  "max_limit": 1000,
  "has_more": false,
  "rows": [
    {
      "type": "span",
      "key": "4242:9",
      "kind": "subprocess",
      "traffic": "api",
      "provider": "github",
      "tool": "gh",
      "name": "gh auth",
      "cli": "gh auth status --active --hostname github.com --json hosts",
      "summary": "Check active GitHub CLI account",
      "params": {
        "subcommand": "auth status",
        "hostname": "github.com",
        "flags": [
          "--active",
          "--json",
          "hosts"
        ]
      },
      "caller": {
        "job": "mirror_refresh.MirrorSession._pull_job",
        "job_label": "Refresh pull request #615",
        "job_key": "demo:pull/615",
        "request": "POST /api/plugin/github/pull-refresh"
      },
      "start_ms": 0.0,
      "dur_ms": 15007.8,
      "outcome": "timeout",
      "state": "ended",
      "client": null,
      "pid": 4242,
      "span": 9,
      "parent": null,
      "attrs": {
        "args": [
          "auth",
          "status",
          "--active",
          "--hostname",
          "github.com",
          "--json",
          "hosts"
        ],
        "timeout_s": 15.0,
        "stdout_bytes": 0,
        "stderr_tail": "",
        "stalled": "before any answer"
      },
      "elapsed_ms": 15007.8,
      "children": 0,
      "below": 0,
      "matched": true
    }
  ],
  "file": "events-20261119T210201Z-p4242-000.jsonl",
  "filter": "all",
  "traffic": [
    "api"
  ]
}
? 0
```

```console
$ METABROWSER_STATE_DIR=$PWD/state metab api '/api/event-log/view/timeline?filter=bogus' -C plainroot
api: /api/event-log/view/timeline?filter=bogus
status: 400
{
  "error": "filter must be among network, all; not bogus",
  "code": "invalid_query"
}
Error: /api/event-log/view/timeline?filter=bogus returned HTTP 400
? 1
```
