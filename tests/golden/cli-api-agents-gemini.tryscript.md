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
  uv --config-file "$TRYSCRIPT_TEST_DIR/../../uv.toml" run --frozen --no-sync
  --project "$TRYSCRIPT_TEST_DIR/../.." python "$TRYSCRIPT_TEST_DIR/../agents_synthetic_home.py" root --gemini-only
  > fixture.log 2>&1
---
# Golden tests: Gemini (Antigravity and Gemini CLI) through `metab api` and `metab show`

Pins Gemini provider discovery, catalog, session detail with parent/child nesting,
records streaming, and file classification (`agent-log` for Antigravity transcripts and
`agent-thread` for Gemini CLI JSON chats) across serving `~`, `~/.gemini`, and
`~/.gemini/antigravity`.

## Test: the catalog of a root holding `.gemini` and `.gemini/antigravity`

```console
$ METABROWSER_CACHE_DIR=$PWD/cache metab api '/api/plugin/agents/catalog?sync=1&now=1800000000' -C root
api: /api/plugin/agents/catalog?sync=1&now=1800000000
status: 200
{
  "folder": "",
  "now": 1800000000.0,
  "homes": [
    {
      "agent": "antigravity",
      "path": ".gemini/antigravity",
      "state": "idle",
      "sessions": 3,
      "summarized": 3,
      "running": 0,
      "size_bytes": 2220,
      "oldest_activity": 1799913714.0,
      "newest_activity": 1799913805.0,
      "discover_limit_reached": false
    },
    {
      "agent": "gemini",
      "path": ".gemini",
      "state": "idle",
      "sessions": 2,
      "summarized": 2,
      "running": 0,
      "size_bytes": 1161,
      "oldest_activity": 1799914140.0,
      "newest_activity": 1799914210.0,
      "discover_limit_reached": false
    }
  ],
  "totals": {
    "sessions": 5,
    "summarized": 5,
    "running": 0,
    "size_bytes": 3381,
    "by_agent": {
      "antigravity": 3,
      "gemini": 2
    },
    "by_origin": {
      "human": 4,
      "subagent": 1
    }
  },
  "size_histogram": {
    "unit": "bytes",
    "buckets": [
      {
        "lower": 0,
        "upper": 1024,
        "count": 4
      },
      {
        "lower": 1024,
        "upper": 4096,
        "count": 1
      },
      {
        "lower": 4096,
        "upper": 16384,
        "count": 0
      },
      {
        "lower": 16384,
        "upper": 65536,
        "count": 0
      },
      {
        "lower": 65536,
        "upper": 262144,
        "count": 0
      },
      {
        "lower": 262144,
        "upper": 1048576,
        "count": 0
      },
      {
        "lower": 1048576,
        "upper": 4194304,
        "count": 0
      },
      {
        "lower": 4194304,
        "upper": 16777216,
        "count": 0
      },
      {
        "lower": 16777216,
        "upper": 67108864,
        "count": 0
      },
      {
        "lower": 67108864,
        "upper": 268435456,
        "count": 0
      },
      {
        "lower": 268435456,
        "upper": 1073741824,
        "count": 0
      },
      {
        "lower": 1073741824,
        "upper": 4294967296,
        "count": 0
      },
      {
        "lower": 4294967296,
        "upper": null,
        "count": 0
      }
    ]
  },
  "per_day": [
    {
      "day": "2027-01-14",
      "sessions": 5
    }
  ],
  "progress": {
    "state": "idle",
    "total": 5,
    "summarized": 5,
    "from_cache": 0,
    "read": 5,
    "failed": 0,
    "complete": true
  },
  "freshness": {
    "fast_pass_at": [..],
    "summary_pass_at": [..],
    "passes": 2
  },
  "cache": {
    "state": "ok",
    "write_errors": 0
  },
  "drift": {
    "clean": false,
    "unknown_types": {
      "FUTURE_STEP_TYPE/DONE": 1
    },
    "unexpected_columns": {},
    "missing_columns": {},
    "read_errors": {},
    "truncated": false
  },
  "engines": {
    "session": "builtin",
    "drift": "builtin"
  }
}
? 0
```

## Test: serving `.gemini` directly discovers both Gemini CLI and nested Antigravity

```console
$ METABROWSER_CACHE_DIR=$PWD/cache metab api '/api/plugin/agents/catalog?folder=.gemini&sync=1&now=1800000000' -C root
api: /api/plugin/agents/catalog?folder=.gemini&sync=1&now=1800000000
status: 200
{
  "folder": ".gemini",
  "now": 1800000000.0,
  "homes": [
    {
      "agent": "gemini",
      "path": ".gemini",
      "state": "idle",
      "sessions": 2,
      "summarized": 2,
      "running": 0,
      "size_bytes": 1161,
      "oldest_activity": 1799914140.0,
      "newest_activity": 1799914210.0,
      "discover_limit_reached": false
    },
    {
      "agent": "antigravity",
      "path": ".gemini/antigravity",
      "state": "idle",
      "sessions": 3,
      "summarized": 3,
      "running": 0,
      "size_bytes": 2220,
      "oldest_activity": 1799913714.0,
      "newest_activity": 1799913805.0,
      "discover_limit_reached": false
    }
  ],
  "totals": {
    "sessions": 5,
    "summarized": 5,
    "running": 0,
    "size_bytes": 3381,
    "by_agent": {
      "antigravity": 3,
      "gemini": 2
    },
    "by_origin": {
      "human": 4,
      "subagent": 1
    }
  },
  "size_histogram": {
    "unit": "bytes",
    "buckets": [
      {
        "lower": 0,
        "upper": 1024,
        "count": 4
      },
      {
        "lower": 1024,
        "upper": 4096,
        "count": 1
      },
      {
        "lower": 4096,
        "upper": 16384,
        "count": 0
      },
      {
        "lower": 16384,
        "upper": 65536,
        "count": 0
      },
      {
        "lower": 65536,
        "upper": 262144,
        "count": 0
      },
      {
        "lower": 262144,
        "upper": 1048576,
        "count": 0
      },
      {
        "lower": 1048576,
        "upper": 4194304,
        "count": 0
      },
      {
        "lower": 4194304,
        "upper": 16777216,
        "count": 0
      },
      {
        "lower": 16777216,
        "upper": 67108864,
        "count": 0
      },
      {
        "lower": 67108864,
        "upper": 268435456,
        "count": 0
      },
      {
        "lower": 268435456,
        "upper": 1073741824,
        "count": 0
      },
      {
        "lower": 1073741824,
        "upper": 4294967296,
        "count": 0
      },
      {
        "lower": 4294967296,
        "upper": null,
        "count": 0
      }
    ]
  },
  "per_day": [
    {
      "day": "2027-01-14",
      "sessions": 5
    }
  ],
  "progress": {
    "state": "idle",
    "total": 5,
    "summarized": 5,
    "from_cache": 5,
    "read": 0,
    "failed": 0,
    "complete": true
  },
  "freshness": {
    "fast_pass_at": [..],
    "summary_pass_at": [..],
    "passes": 2
  },
  "cache": {
    "state": "ok",
    "write_errors": 0
  },
  "drift": {
    "clean": false,
    "unknown_types": {
      "FUTURE_STEP_TYPE/DONE": 1
    },
    "unexpected_columns": {},
    "missing_columns": {},
    "read_errors": {},
    "truncated": false
  },
  "engines": {
    "session": "builtin",
    "drift": "builtin"
  }
}
? 0
```

## Test: sessions filtered by agent across Antigravity and Gemini CLI

```console
$ METABROWSER_CACHE_DIR=$PWD/cache metab api '/api/plugin/agents/sessions?sync=1&now=1800000000&agent=antigravity' -C root
api: /api/plugin/agents/sessions?sync=1&now=1800000000&agent=antigravity
status: 200
{
  "folder": "",
  "now": 1800000000.0,
  "filters": {
    "agent": "antigravity",
    "origin": [],
    "status": [],
    "project": null,
    "model": null,
    "since": null,
    "until": null
  },
  "sort": "activity",
  "order": "desc",
  "offset": 0,
  "limit": 100,
  "next_offset": null,
  "total": 3,
  "available": 5,
  "totals": {
    "size_bytes": 2220,
    "running": 0
  },
  "facets": {
    "agent": {
      "antigravity": 3,
      "gemini": 2
    },
    "origin": {
      "human": 4,
      "subagent": 1
    },
    "status": {
      "finished": 3,
      "failed": 2
    },
    "project": [
      [
        "/work/delta",
        2
      ],
      [
        "/work/zeta",
        2
      ],
      [
        "/work/epsilon",
        1
      ]
    ],
    "model": [
      [
        "gemini-cli-2.5",
        1
      ],
      [
        "gemini-test-flash",
        1
      ],
      [
        "gemini-test-pro",
        1
      ]
    ]
  },
  "progress": {
    "state": "idle",
    "total": 5,
    "summarized": 5,
    "from_cache": 5,
    "read": 0,
    "failed": 0,
    "complete": true
  },
  "freshness": {
    "fast_pass_at": [..],
    "summary_pass_at": [..],
    "passes": 2
  },
  "cache": {
    "state": "ok",
    "write_errors": 0
  },
  "sessions": [
    {
      "agent": "antigravity",
      "session_id": "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaa3",
      "home": ".gemini/antigravity",
      "title": "Deploy check",
      "parent_id": null,
      "child_ids": [],
      "origin": "human",
      "project": "/work/epsilon",
      "git_branch": null,
      "started_at": 1799913800.0,
      "ended_at": 1799913805.0,
      "last_activity": 1799913805.0,
      "duration_seconds": 5.0,
      "size_bytes": 323,
      "records": 2,
      "replayed_records": 0,
      "turns": 1,
      "models": [],
      "status": "failed",
      "summarized": true,
      "source_paths": [
        ".gemini/antigravity/brain/aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaa3/.system_generated/logs/transcript.jsonl"
      ]
    },
    {
      "agent": "antigravity",
      "session_id": "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaa1",
      "home": ".gemini/antigravity",
      "title": "Auth inspection",
      "parent_id": null,
      "child_ids": [
        "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaa2"
      ],
      "origin": "human",
      "project": "/work/delta",
      "git_branch": null,
      "started_at": 1799913700.0,
      "ended_at": 1799913718.0,
      "last_activity": 1799913718.0,
      "duration_seconds": 18.0,
      "size_bytes": 1516,
      "records": 7,
      "replayed_records": 0,
      "turns": 1,
      "models": [
        "gemini-test-pro"
      ],
      "status": "finished",
      "summarized": true,
      "source_paths": [
        ".gemini/antigravity/brain/aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaa1/.system_generated/logs/transcript_full.jsonl"
      ]
    },
    {
      "agent": "antigravity",
      "session_id": "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaa2",
      "home": ".gemini/antigravity",
      "title": "Security Reviewer",
      "parent_id": "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaa1",
      "child_ids": [],
      "origin": "subagent",
      "project": "/work/delta",
      "git_branch": null,
      "started_at": 1799913713.0,
      "ended_at": 1799913714.0,
      "last_activity": 1799913714.0,
      "duration_seconds": 1.0,
      "size_bytes": 381,
      "records": 2,
      "replayed_records": 0,
      "turns": 1,
      "models": [
        "gemini-test-flash"
      ],
      "status": "finished",
      "summarized": true,
      "source_paths": [
        ".gemini/antigravity/brain/aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaa2/.system_generated/logs/transcript_full.jsonl"
      ]
    }
  ]
}
? 0
```

```console
$ METABROWSER_CACHE_DIR=$PWD/cache metab api '/api/plugin/agents/sessions?sync=1&now=1800000000&agent=gemini' -C root
api: /api/plugin/agents/sessions?sync=1&now=1800000000&agent=gemini
status: 200
{
  "folder": "",
  "now": 1800000000.0,
  "filters": {
    "agent": "gemini",
    "origin": [],
    "status": [],
    "project": null,
    "model": null,
    "since": null,
    "until": null
  },
  "sort": "activity",
  "order": "desc",
  "offset": 0,
  "limit": 100,
  "next_offset": null,
  "total": 2,
  "available": 5,
  "totals": {
    "size_bytes": 1161,
    "running": 0
  },
  "facets": {
    "agent": {
      "antigravity": 3,
      "gemini": 2
    },
    "origin": {
      "human": 4,
      "subagent": 1
    },
    "status": {
      "finished": 3,
      "failed": 2
    },
    "project": [
      [
        "/work/delta",
        2
      ],
      [
        "/work/zeta",
        2
      ],
      [
        "/work/epsilon",
        1
      ]
    ],
    "model": [
      [
        "gemini-cli-2.5",
        1
      ],
      [
        "gemini-test-flash",
        1
      ],
      [
        "gemini-test-pro",
        1
      ]
    ]
  },
  "progress": {
    "state": "idle",
    "total": 5,
    "summarized": 5,
    "from_cache": 5,
    "read": 0,
    "failed": 0,
    "complete": true
  },
  "freshness": {
    "fast_pass_at": [..],
    "summary_pass_at": [..],
    "passes": 2
  },
  "cache": {
    "state": "ok",
    "write_errors": 0
  },
  "sessions": [
    {
      "agent": "gemini",
      "session_id": "session-2026-11-18T11-00-gemini2",
      "home": ".gemini",
      "title": "Run failing shell command",
      "parent_id": null,
      "child_ids": [],
      "origin": "human",
      "project": "/work/zeta",
      "git_branch": null,
      "started_at": 1799914200.0,
      "ended_at": 1799914210.0,
      "last_activity": 1799914210.0,
      "duration_seconds": 10.0,
      "size_bytes": 371,
      "records": 2,
      "replayed_records": 0,
      "turns": 1,
      "models": [],
      "status": "failed",
      "summarized": true,
      "source_paths": [
        ".gemini/tmp/proj-zeta/chats/session-2026-11-18T11-00-gemini2.json"
      ]
    },
    {
      "agent": "gemini",
      "session_id": "session-2026-11-18T10-00-gemini1",
      "home": ".gemini",
      "title": "Summarize the build scripts",
      "parent_id": null,
      "child_ids": [],
      "origin": "human",
      "project": "/work/zeta",
      "git_branch": null,
      "started_at": 1799914100.0,
      "ended_at": 1799914140.0,
      "last_activity": 1799914140.0,
      "duration_seconds": 40.0,
      "size_bytes": 790,
      "records": 3,
      "replayed_records": 0,
      "turns": 1,
      "models": [
        "gemini-cli-2.5"
      ],
      "status": "finished",
      "summarized": true,
      "source_paths": [
        ".gemini/tmp/proj-zeta/chats/session-2026-11-18T10-00-gemini1.json"
      ]
    }
  ]
}
? 0
```

## Test: Antigravity session detail with nested child and compact transcript path lookup

```console
$ METABROWSER_CACHE_DIR=$PWD/cache metab api '/api/plugin/agents/session?sync=1&now=1800000000&path=.gemini/antigravity/brain/aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaa1/.system_generated/logs/transcript_full.jsonl' -C root
api: /api/plugin/agents/session?sync=1&now=1800000000&path=.gemini/antigravity/brain/aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaa1/.system_generated/logs/transcript_full.jsonl
status: 200
{
  "folder": ".gemini/antigravity",
  "now": 1800000000.0,
  "session": {
    "agent": "antigravity",
    "session_id": "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaa1",
    "home": ".gemini/antigravity",
    "title": "Auth inspection",
    "parent_id": null,
    "child_ids": [
      "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaa2"
    ],
    "origin": "human",
    "project": "/work/delta",
    "git_branch": null,
    "started_at": 1799913700.0,
    "ended_at": 1799913718.0,
    "last_activity": 1799913718.0,
    "duration_seconds": 18.0,
    "size_bytes": 1516,
    "records": 7,
    "replayed_records": 0,
    "turns": 1,
    "models": [
      "gemini-test-pro"
    ],
    "status": "finished",
    "summarized": true,
    "source_paths": [
      ".gemini/antigravity/brain/aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaa1/.system_generated/logs/transcript_full.jsonl"
    ]
  },
  "parent": null,
  "children": [
    {
      "agent": "antigravity",
      "session_id": "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaa2",
      "home": ".gemini/antigravity",
      "title": "Security Reviewer",
      "parent_id": "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaa1",
      "child_ids": [],
      "origin": "subagent",
      "project": "/work/delta",
      "git_branch": null,
      "started_at": 1799913713.0,
      "ended_at": 1799913714.0,
      "last_activity": 1799913714.0,
      "duration_seconds": 1.0,
      "size_bytes": 381,
      "records": 2,
      "replayed_records": 0,
      "turns": 1,
      "models": [
        "gemini-test-flash"
      ],
      "status": "finished",
      "summarized": true,
      "source_paths": [
        ".gemini/antigravity/brain/aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaa2/.system_generated/logs/transcript_full.jsonl"
      ]
    }
  ],
  "children_total": 1,
  "drift": {
    "clean": false,
    "unknown_types": {
      "FUTURE_STEP_TYPE/DONE": 1
    },
    "unexpected_columns": {},
    "missing_columns": {},
    "read_errors": {},
    "truncated": false
  },
  "provider_sections": [],
  "progress": {
    "state": "idle",
    "total": 3,
    "summarized": 3,
    "from_cache": 3,
    "read": 0,
    "failed": 0,
    "complete": true
  },
  "freshness": {
    "fast_pass_at": [..],
    "summary_pass_at": [..],
    "passes": 1
  }
}
? 0
```

```console
$ METABROWSER_CACHE_DIR=$PWD/cache metab api '/api/plugin/agents/records?sync=1&now=1800000000&path=.gemini/antigravity/brain/aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaa1/.system_generated/logs/transcript_full.jsonl' -C root
api: /api/plugin/agents/records?sync=1&now=1800000000&path=.gemini/antigravity/brain/aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaa1/.system_generated/logs/transcript_full.jsonl
status: 200
{
  "folder": ".gemini/antigravity",
  "session": {
    "agent": "antigravity",
    "session_id": "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaa1",
    "home": ".gemini/antigravity"
  },
  "filters": {
    "kind": null,
    "tool": null,
    "locator": null
  },
  "cursor": 0,
  "limit": 200,
  "examined": 13,
  "next_cursor": null,
  "truncated": false,
  "events": [
    {
      "session_id": "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaa1",
      "ordinal": 1,
      "locator": "1",
      "timestamp": 1799913700.0,
      "kind": "context",
      "raw_type": "SYSTEM_MESSAGE",
      "raw_subtype": "SYSTEM",
      "tool_name": null,
      "tool_family": null,
      "summary": "Workspace ready",
      "replay": false
    },
    {
      "session_id": "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaa1",
      "ordinal": 2,
      "locator": "2",
      "timestamp": 1799913705.0,
      "kind": "prompt",
      "raw_type": "USER_INPUT",
      "raw_subtype": "USER_EXPLICIT",
      "tool_name": null,
      "tool_family": null,
      "summary": "Inspect the auth module",
      "replay": false
    },
    {
      "session_id": "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaa1",
      "ordinal": 3,
      "locator": "3:thinking",
      "timestamp": 1799913708.0,
      "kind": "thinking",
      "raw_type": "PLANNER_RESPONSE",
      "raw_subtype": null,
      "tool_name": null,
      "tool_family": null,
      "summary": "Check auth files first",
      "replay": false
    },
    {
      "session_id": "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaa1",
      "ordinal": 3,
      "locator": "3:text",
      "timestamp": 1799913708.0,
      "kind": "text",
      "raw_type": "PLANNER_RESPONSE",
      "raw_subtype": null,
      "tool_name": null,
      "tool_family": null,
      "summary": "Reading auth.py now.",
      "replay": false
    },
    {
      "session_id": "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaa1",
      "ordinal": 3,
      "locator": "3:tool:0",
      "timestamp": 1799913708.0,
      "kind": "tool-call",
      "raw_type": "PLANNER_RESPONSE",
      "raw_subtype": null,
      "tool_name": "read_file",
      "tool_family": "read",
      "summary": "read_file /work/delta/auth.py",
      "replay": false
    },
    {
      "session_id": "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaa1",
      "ordinal": 3,
      "locator": "3:tool:1",
      "timestamp": 1799913708.0,
      "kind": "tool-call",
      "raw_type": "PLANNER_RESPONSE",
      "raw_subtype": null,
      "tool_name": "mcp:docs.search",
      "tool_family": "mcp",
      "summary": "mcp:docs.search oauth",
      "replay": false
    },
    {
      "session_id": "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaa1",
      "ordinal": 3,
      "locator": "3:usage",
      "timestamp": 1799913708.0,
      "kind": "metering",
      "raw_type": "PLANNER_RESPONSE",
      "raw_subtype": null,
      "tool_name": null,
      "tool_family": null,
      "summary": "in=120 out=45 cache=60",
      "replay": false
    },
    {
      "session_id": "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaa1",
      "ordinal": 4,
      "locator": "4",
      "timestamp": 1799913710.0,
      "kind": "tool-result",
      "raw_type": "GENERIC",
      "raw_subtype": "DONE",
      "tool_name": null,
      "tool_family": null,
      "summary": "def verify(): return True",
      "replay": false
    },
    {
      "session_id": "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaa1",
      "ordinal": 5,
      "locator": "5:tool:0",
      "timestamp": 1799913712.0,
      "kind": "tool-call",
      "raw_type": "PLANNER_RESPONSE",
      "raw_subtype": null,
      "tool_name": "invoke_subagent",
      "tool_family": "subagent",
      "summary": "invoke_subagent Security Reviewer",
      "replay": false
    },
    {
      "session_id": "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaa1",
      "ordinal": 5,
      "locator": "5:usage",
      "timestamp": 1799913712.0,
      "kind": "metering",
      "raw_type": "PLANNER_RESPONSE",
      "raw_subtype": null,
      "tool_name": null,
      "tool_family": null,
      "summary": "in=180 out=20 cache=0",
      "replay": false
    },
    {
      "session_id": "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaa1",
      "ordinal": 6,
      "locator": "6",
      "timestamp": 1799913715.0,
      "kind": "context",
      "raw_type": "CHECKPOINT",
      "raw_subtype": null,
      "tool_name": null,
      "tool_family": null,
      "summary": "Checkpoint saved",
      "replay": false
    },
    {
      "session_id": "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaa1",
      "ordinal": 6,
      "locator": "6:usage",
      "timestamp": 1799913715.0,
      "kind": "metering",
      "raw_type": "CHECKPOINT",
      "raw_subtype": null,
      "tool_name": null,
      "tool_family": null,
      "summary": "in=50 out=10 cache=0",
      "replay": false
    },
    {
      "session_id": "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaa1",
      "ordinal": 7,
      "locator": "7",
      "timestamp": 1799913718.0,
      "kind": "unknown",
      "raw_type": "FUTURE_STEP_TYPE",
      "raw_subtype": "DONE",
      "tool_name": null,
      "tool_family": null,
      "summary": "",
      "replay": false
    }
  ]
}
? 0
```

## Test: Gemini CLI single-document JSON chat session and records

```console
$ METABROWSER_CACHE_DIR=$PWD/cache metab api '/api/plugin/agents/session?sync=1&now=1800000000&path=.gemini/tmp/proj-zeta/chats/session-2026-11-18T10-00-gemini1.json' -C root
api: /api/plugin/agents/session?sync=1&now=1800000000&path=.gemini/tmp/proj-zeta/chats/session-2026-11-18T10-00-gemini1.json
status: 200
{
  "folder": ".gemini",
  "now": 1800000000.0,
  "session": {
    "agent": "gemini",
    "session_id": "session-2026-11-18T10-00-gemini1",
    "home": ".gemini",
    "title": "Summarize the build scripts",
    "parent_id": null,
    "child_ids": [],
    "origin": "human",
    "project": "/work/zeta",
    "git_branch": null,
    "started_at": 1799914100.0,
    "ended_at": 1799914140.0,
    "last_activity": 1799914140.0,
    "duration_seconds": 40.0,
    "size_bytes": 790,
    "records": 3,
    "replayed_records": 0,
    "turns": 1,
    "models": [
      "gemini-cli-2.5"
    ],
    "status": "finished",
    "summarized": true,
    "source_paths": [
      ".gemini/tmp/proj-zeta/chats/session-2026-11-18T10-00-gemini1.json"
    ]
  },
  "parent": null,
  "children": [],
  "children_total": 0,
  "drift": {
    "clean": true,
    "unknown_types": {},
    "unexpected_columns": {},
    "missing_columns": {},
    "read_errors": {},
    "truncated": false
  },
  "provider_sections": [],
  "progress": {
    "state": "idle",
    "total": 2,
    "summarized": 2,
    "from_cache": 2,
    "read": 0,
    "failed": 0,
    "complete": true
  },
  "freshness": {
    "fast_pass_at": [..],
    "summary_pass_at": [..],
    "passes": 1
  }
}
? 0
```

```console
$ METABROWSER_CACHE_DIR=$PWD/cache metab api '/api/plugin/agents/records?sync=1&now=1800000000&path=.gemini/tmp/proj-zeta/chats/session-2026-11-18T10-00-gemini1.json' -C root
api: /api/plugin/agents/records?sync=1&now=1800000000&path=.gemini/tmp/proj-zeta/chats/session-2026-11-18T10-00-gemini1.json
status: 200
{
  "folder": ".gemini",
  "session": {
    "agent": "gemini",
    "session_id": "session-2026-11-18T10-00-gemini1",
    "home": ".gemini"
  },
  "filters": {
    "kind": null,
    "tool": null,
    "locator": null
  },
  "cursor": 0,
  "limit": 200,
  "examined": 7,
  "next_cursor": null,
  "truncated": false,
  "events": [
    {
      "session_id": "session-2026-11-18T10-00-gemini1",
      "ordinal": 1,
      "locator": "1",
      "timestamp": 1799914100.0,
      "kind": "prompt",
      "raw_type": "user",
      "raw_subtype": null,
      "tool_name": null,
      "tool_family": null,
      "summary": "Summarize the build scripts",
      "replay": false
    },
    {
      "session_id": "session-2026-11-18T10-00-gemini1",
      "ordinal": 2,
      "locator": "2:thought:0",
      "timestamp": 1799914120.0,
      "kind": "thinking",
      "raw_type": "gemini",
      "raw_subtype": null,
      "tool_name": null,
      "tool_family": null,
      "summary": "Plan: Read Makefile first",
      "replay": false
    },
    {
      "session_id": "session-2026-11-18T10-00-gemini1",
      "ordinal": 2,
      "locator": "2:text",
      "timestamp": 1799914120.0,
      "kind": "text",
      "raw_type": "gemini",
      "raw_subtype": null,
      "tool_name": null,
      "tool_family": null,
      "summary": "The Makefile drives formatting and tests.",
      "replay": false
    },
    {
      "session_id": "session-2026-11-18T10-00-gemini1",
      "ordinal": 2,
      "locator": "2:tool:0",
      "timestamp": 1799914120.0,
      "kind": "tool-call",
      "raw_type": "gemini",
      "raw_subtype": null,
      "tool_name": "read_file",
      "tool_family": "read",
      "summary": "read_file Makefile",
      "replay": false
    },
    {
      "session_id": "session-2026-11-18T10-00-gemini1",
      "ordinal": 2,
      "locator": "2:tool_result:0",
      "timestamp": 1799914120.0,
      "kind": "tool-result",
      "raw_type": "gemini",
      "raw_subtype": "success",
      "tool_name": "read_file",
      "tool_family": "read",
      "summary": "all: test",
      "replay": false
    },
    {
      "session_id": "session-2026-11-18T10-00-gemini1",
      "ordinal": 2,
      "locator": "2:tokens",
      "timestamp": 1799914120.0,
      "kind": "metering",
      "raw_type": "gemini",
      "raw_subtype": null,
      "tool_name": null,
      "tool_family": null,
      "summary": "in=90 out=30 cache=10",
      "replay": false
    },
    {
      "session_id": "session-2026-11-18T10-00-gemini1",
      "ordinal": 3,
      "locator": "3",
      "timestamp": 1799914130.0,
      "kind": "context",
      "raw_type": "info",
      "raw_subtype": null,
      "tool_name": null,
      "tool_family": null,
      "summary": "Context compacted",
      "replay": false
    }
  ]
}
? 0
```

## Test: Antigravity transcripts classify as `agent-log` and Gemini CLI chats as `agent-thread`

```console
$ metab show .gemini/antigravity/brain/aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaa1/.system_generated/logs/transcript_full.jsonl -C root
show: .gemini/antigravity/brain/aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaa1/.system_generated/logs/transcript_full.jsonl
route: /view/.gemini/antigravity/brain/aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaa1/.system_generated/logs/transcript_full.jsonl
object: file .gemini/antigravity/brain/aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaa1/.system_generated/logs/transcript_full.jsonl
kind: agent-log
views: session (default, key E), log (key V), charts (key C), raw (key S), tail (key L)
model: jsonl envelope; size=1516
? 0
```

```console
$ metab show .gemini/tmp/proj-zeta/chats/session-2026-11-18T10-00-gemini1.json -C root
show: .gemini/tmp/proj-zeta/chats/session-2026-11-18T10-00-gemini1.json
route: /view/.gemini/tmp/proj-zeta/chats/session-2026-11-18T10-00-gemini1.json
object: file .gemini/tmp/proj-zeta/chats/session-2026-11-18T10-00-gemini1.json
kind: agent-thread
views: session (default, key E), log (key V)
model: text envelope; size=790 content_bytes=790 content_truncated=False
? 0
```

```console
$ METABROWSER_CACHE_DIR=$PWD/cache metab api '/api/plugin/agents/live?sync=1&now=1800000000' -C root
api: /api/plugin/agents/live?sync=1&now=1800000000
status: 200
{
  "folder": "",
  "now": 1800000000.0,
  "total": 0,
  "sessions": [],
  "recent": {
    "total": 5,
    "limit": 8,
    "sessions": [
      {
        "agent": "gemini",
        "session_id": "session-2026-11-18T11-00-gemini2",
        "home": ".gemini",
        "title": "Run failing shell command",
        "parent_id": null,
        "child_ids": [],
        "origin": "human",
        "project": "/work/zeta",
        "git_branch": null,
        "started_at": 1799914200.0,
        "ended_at": 1799914210.0,
        "last_activity": 1799914210.0,
        "duration_seconds": 10.0,
        "size_bytes": 371,
        "records": 2,
        "replayed_records": 0,
        "turns": 1,
        "models": [],
        "status": "failed",
        "summarized": true,
        "source_paths": [
          ".gemini/tmp/proj-zeta/chats/session-2026-11-18T11-00-gemini2.json"
        ],
        "group": "human"
      },
      {
        "agent": "gemini",
        "session_id": "session-2026-11-18T10-00-gemini1",
        "home": ".gemini",
        "title": "Summarize the build scripts",
        "parent_id": null,
        "child_ids": [],
        "origin": "human",
        "project": "/work/zeta",
        "git_branch": null,
        "started_at": 1799914100.0,
        "ended_at": 1799914140.0,
        "last_activity": 1799914140.0,
        "duration_seconds": 40.0,
        "size_bytes": 790,
        "records": 3,
        "replayed_records": 0,
        "turns": 1,
        "models": [
          "gemini-cli-2.5"
        ],
        "status": "finished",
        "summarized": true,
        "source_paths": [
          ".gemini/tmp/proj-zeta/chats/session-2026-11-18T10-00-gemini1.json"
        ],
        "group": "human"
      },
      {
        "agent": "antigravity",
        "session_id": "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaa3",
        "home": ".gemini/antigravity",
        "title": "Deploy check",
        "parent_id": null,
        "child_ids": [],
        "origin": "human",
        "project": "/work/epsilon",
        "git_branch": null,
        "started_at": 1799913800.0,
        "ended_at": 1799913805.0,
        "last_activity": 1799913805.0,
        "duration_seconds": 5.0,
        "size_bytes": 323,
        "records": 2,
        "replayed_records": 0,
        "turns": 1,
        "models": [],
        "status": "failed",
        "summarized": true,
        "source_paths": [
          ".gemini/antigravity/brain/aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaa3/.system_generated/logs/transcript.jsonl"
        ],
        "group": "human"
      },
      {
        "agent": "antigravity",
        "session_id": "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaa1",
        "home": ".gemini/antigravity",
        "title": "Auth inspection",
        "parent_id": null,
        "child_ids": [
          "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaa2"
        ],
        "origin": "human",
        "project": "/work/delta",
        "git_branch": null,
        "started_at": 1799913700.0,
        "ended_at": 1799913718.0,
        "last_activity": 1799913718.0,
        "duration_seconds": 18.0,
        "size_bytes": 1516,
        "records": 7,
        "replayed_records": 0,
        "turns": 1,
        "models": [
          "gemini-test-pro"
        ],
        "status": "finished",
        "summarized": true,
        "source_paths": [
          ".gemini/antigravity/brain/aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaa1/.system_generated/logs/transcript_full.jsonl"
        ],
        "group": "human"
      },
      {
        "agent": "antigravity",
        "session_id": "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaa2",
        "home": ".gemini/antigravity",
        "title": "Security Reviewer",
        "parent_id": "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaa1",
        "child_ids": [],
        "origin": "subagent",
        "project": "/work/delta",
        "git_branch": null,
        "started_at": 1799913713.0,
        "ended_at": 1799913714.0,
        "last_activity": 1799913714.0,
        "duration_seconds": 1.0,
        "size_bytes": 381,
        "records": 2,
        "replayed_records": 0,
        "turns": 1,
        "models": [
          "gemini-test-flash"
        ],
        "status": "finished",
        "summarized": true,
        "source_paths": [
          ".gemini/antigravity/brain/aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaa2/.system_generated/logs/transcript_full.jsonl"
        ],
        "group": "automated"
      }
    ]
  }
}
? 0
```
