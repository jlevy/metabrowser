---
sandbox: true
path:
  - ../fixtures/github-pull/no-gh
  - ../../.venv/bin
env:
  TERM: "dumb"
  TZ: "UTC"
  METABROWSER_PLUGINS_DIRS: ""
  METABROWSER_LOG_LEVEL: "WARNING"
patterns:
  TIMESTAMP: '\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?Z'
  EPOCH: '[0-9a-f]{32}'
  DURATION_MS: '\d+'
before: >-
  uv --config-file "$TRYSCRIPT_TEST_DIR/../../uv.toml" run --frozen --no-sync
  --project "$TRYSCRIPT_TEST_DIR/../.." python "$TRYSCRIPT_TEST_DIR/../github_pull_fixture.py" . --issues-fake-gh
---
# Golden tests: GitHub Issues catalog (`issues` and `issues-refresh`)

`GET /api/plugin/github/issues` reads strictly offline from `catalog.sqlite3` (never
invoking `gh`) and supports shared SQLite filtering, sorting, deterministic keyset
pagination, facets, and Quick Search completions (`mode=quick`).
`POST /api/plugin/github/issues-refresh` starts or joins a single-flight resumable
GraphQL backfill syncing all open issues plus a bounded newest-first closed-issue
window.

## Test: non-GitHub folder returns `not_github` on GET and 409 on POST

```console
$ metab api /api/plugin/github/issues -C plainroot --cache-dir home --config-dir config
api: /api/plugin/github/issues
status: 200
{
  "state": "absent",
  "reason": "not_github",
  "source": null,
  "list": "open",
  "fetched_at": null,
  "checked_at": null,
  "reader": null,
  "fresh_for_s": 60.0,
  "probe_every_s": null,
  "refreshing": false,
  "last_refresh": null,
  "has_issues_enabled": true,
  "total": null,
  "repository_total": null,
  "filter_totals": null,
  "totals": null,
  "cached": null,
  "matched": 0,
  "count_at": null,
  "catalog_fetched": 0,
  "generation": null,
  "fetched": 0,
  "complete": false,
  "backfill_capped": false,
  "truncated": false,
  "limit": 100,
  "next_after": null,
  "rows": [],
  "facets": {
    "authors": [],
    "labels": [],
    "assignees": [],
    "milestones": [],
    "types": []
  }
}
? 0
```

```console
$ metab api /api/plugin/github/issues-refresh -C plainroot --cache-dir home --config-dir config --data empty.json
api: /api/plugin/github/issues-refresh
status: 409
{
  "error": "this server serves no GitHub repository",
  "code": "not_github"
}
Error: /api/plugin/github/issues-refresh returned HTTP 409
? 1
```

## Test: offline GET before any refresh answers `absent` without calling `gh`

```console
$ metab api /api/plugin/github/issues -C checkout --cache-dir home --config-dir config
api: /api/plugin/github/issues
status: 200
{
  "state": "absent",
  "reason": "not_cached",
  "source": "https://github.com/octo/demo",
  "list": "open",
  "fetched_at": null,
  "checked_at": null,
  "reader": null,
  "fresh_for_s": 60.0,
  "probe_every_s": null,
  "refreshing": false,
  "last_refresh": null,
  "has_issues_enabled": true,
  "total": null,
  "repository_total": null,
  "filter_totals": null,
  "totals": null,
  "cached": null,
  "matched": 0,
  "count_at": null,
  "catalog_fetched": 0,
  "generation": null,
  "fetched": 0,
  "complete": false,
  "backfill_capped": false,
  "truncated": false,
  "limit": 100,
  "next_after": null,
  "rows": [],
  "facets": {
    "authors": [],
    "labels": [],
    "assignees": [],
    "milestones": [],
    "types": []
  }
}
? 0
```

## Test: POST issues-refresh populates the Issues catalog and serves filtered windows offline

```console
$ PATH=$PWD/fake-gh-bin:$PATH FAKE_GH_SCENARIO=$PWD/fake-gh-scenario.json FAKE_GH_STATE=$PWD/fake-gh-state.json FAKE_GH_LOG=$PWD/fake-gh-log.jsonl metab api /api/plugin/github/issues-refresh -C checkout --cache-dir home --config-dir config --data empty.json
api: /api/plugin/github/issues-refresh
status: 202
{
  "refresh": "started",
  "issues": {
    "state": "pending",
    "reason": null,
    "source": "https://github.com/octo/demo",
    "list": "open",
    "fetched_at": null,
    "checked_at": null,
    "reader": null,
    "fresh_for_s": 60.0,
    "probe_every_s": null,
    "refreshing": true,
    "last_refresh": null,
    "has_issues_enabled": true,
    "total": null,
    "repository_total": null,
    "filter_totals": null,
    "totals": null,
    "cached": null,
    "matched": 0,
    "count_at": null,
    "catalog_fetched": 0,
    "generation": null,
    "fetched": 0,
    "complete": false,
    "backfill_capped": false,
    "truncated": false,
    "limit": 0,
    "next_after": null,
    "rows": []
  },
  "status_route": "/api/plugin/github/issues?state=open&limit=0"
}
after: /api/plugin/github/issues?state=open&limit=0
status: 200
{
  "state": "current",
  "reason": null,
  "source": "https://github.com/octo/demo",
  "list": "open",
  "fetched_at": "[TIMESTAMP]",
  "checked_at": null,
  "reader": "gh:octo-reader",
  "fresh_for_s": 60.0,
  "probe_every_s": 10.0,
  "refreshing": false,
  "last_refresh": {
    "outcome": "succeeded",
    "message": null,
    "reset_at": null,
    "at": "[TIMESTAMP]"
  },
  "has_issues_enabled": true,
  "total": 2,
  "repository_total": 4,
  "filter_totals": {
    "all": 4,
    "open": 2,
    "closed": 2
  },
  "totals": {
    "all": 4,
    "open": 2,
    "closed": 2
  },
  "cached": {
    "all": 4,
    "open": 2,
    "closed": 2
  },
  "matched": 2,
  "count_at": "[TIMESTAMP]",
  "catalog_fetched": 4,
  "generation": "[EPOCH]:0",
  "fetched": 2,
  "complete": true,
  "backfill_capped": false,
  "truncated": false,
  "limit": 0,
  "next_after": null,
  "rows": [],
  "refresh_timing": {
    "finished_at": "[TIMESTAMP]",
    "duration_ms": [DURATION_MS],
    "provider": "github_cli",
    "request_count": 3,
    "response_body_bytes": [DURATION_MS]
  }
}
? 0
```

## Test: offline GET serves open issues, filtered substates, label AND, sort, and Quick Search

```console
$ metab api '/api/plugin/github/issues?state=open&limit=1' -C checkout --cache-dir home --config-dir config
api: /api/plugin/github/issues?state=open&limit=1
status: 200
{
  "state": "current",
  "reason": null,
  "source": "https://github.com/octo/demo",
  "list": "open",
  "fetched_at": "[TIMESTAMP]",
  "checked_at": null,
  "reader": "gh:octo-reader",
  "fresh_for_s": 60.0,
  "probe_every_s": 10.0,
  "refreshing": false,
  "last_refresh": {
    "outcome": "succeeded",
    "message": null,
    "reset_at": null,
    "at": "[TIMESTAMP]"
  },
  "has_issues_enabled": true,
  "total": 2,
  "repository_total": 4,
  "filter_totals": {
    "all": 4,
    "open": 2,
    "closed": 2
  },
  "totals": {
    "all": 4,
    "open": 2,
    "closed": 2
  },
  "cached": {
    "all": 4,
    "open": 2,
    "closed": 2
  },
  "matched": 2,
  "count_at": "[TIMESTAMP]",
  "catalog_fetched": 4,
  "generation": "[EPOCH]:0",
  "fetched": 2,
  "complete": true,
  "backfill_capped": false,
  "truncated": false,
  "limit": 1,
  "next_after": "v1:[EPOCH]:2:created:desc:2026-09-16T10:00:00Z:101",
  "rows": [
    {
      "type": "issue",
      "id": "101",
      "href": "/issue/101",
      "title": "feat: add GitHub Issues browsing tab",
      "updated_at": "2026-09-16T18:00:00Z",
      "actor": {
        "name": "maintainer",
        "login": "maintainer",
        "avatar_url": "https://avatars.githubusercontent.com/u/9919?s=40",
        "is_bot": false,
        "contributor_id": "gh:maintainer"
      },
      "number": 101,
      "state": "open",
      "state_reason": null,
      "created_at": "2026-09-16T10:00:00Z",
      "closed_at": null,
      "labels": [
        {
          "name": "enhancement",
          "color": "2700af",
          "description": "New feature or request"
        },
        {
          "name": "ui",
          "color": "0e8a16",
          "description": "User interface"
        }
      ],
      "assignees": [
        {
          "name": "maintainer",
          "login": "maintainer",
          "avatar_url": "https://avatars.githubusercontent.com/u/9919?s=40",
          "is_bot": false,
          "contributor_id": "gh:maintainer"
        }
      ],
      "milestone": {
        "number": 1,
        "title": "v1.3",
        "state": "open",
        "due_on": "2026-11-01T00:00:00Z",
        "open_issues": null,
        "closed_issues": null
      },
      "issue_type": {
        "name": "Feature",
        "color": "blue",
        "description": "A new capability"
      },
      "comments_count": 4,
      "reactions_count": 9,
      "sub_issues": {
        "total": 5,
        "completed": 2,
        "percent_completed": 40
      },
      "locked": false,
      "pinned": false,
      "author_association": "owner"
    }
  ],
  "facets": {
    "authors": [
      "contributor",
      "github-actions",
      "maintainer"
    ],
    "labels": [
      {
        "name": "bug",
        "color": "d73a4a",
        "description": "Something isn't working"
      },
      {
        "name": "enhancement",
        "color": "2700af",
        "description": "New feature or request"
      },
      {
        "name": "invalid",
        "color": "e4e669",
        "description": null
      },
      {
        "name": "ui",
        "color": "0e8a16",
        "description": "User interface"
      }
    ],
    "assignees": [
      "maintainer"
    ],
    "milestones": [
      "v1.3"
    ],
    "types": [
      {
        "name": "Bug",
        "color": null,
        "description": null
      },
      {
        "name": "Feature",
        "color": null,
        "description": null
      },
      {
        "name": "Task",
        "color": null,
        "description": null
      }
    ]
  },
  "refresh_timing": {
    "finished_at": "[TIMESTAMP]",
    "duration_ms": [DURATION_MS],
    "provider": "github_cli",
    "request_count": 3,
    "response_body_bytes": [DURATION_MS]
  }
}
? 0
```

```console
$ metab api '/api/plugin/github/issues?mode=quick&q=browsing' -C checkout --cache-dir home --config-dir config
api: /api/plugin/github/issues?mode=quick&q=browsing
status: 200
{
  "rows": [
    {
      "number": 101,
      "title": "feat: add GitHub Issues browsing tab",
      "state": "open",
      "state_reason": null
    }
  ],
  "complete": true,
  "limited": false,
  "truncated": false,
  "has_issues_enabled": true,
  "refreshing": false
}
? 0
```

```console
$ metab api '/api/plugin/github/issues?state=closed&substate=not_planned' -C checkout --cache-dir home --config-dir config
api: /api/plugin/github/issues?state=closed&substate=not_planned
status: 200
{
  "state": "current",
  "reason": null,
  "source": "https://github.com/octo/demo",
  "list": "closed",
  "fetched_at": "[TIMESTAMP]",
  "checked_at": null,
  "reader": "gh:octo-reader",
  "fresh_for_s": 60.0,
  "probe_every_s": 10.0,
  "refreshing": false,
  "last_refresh": {
    "outcome": "succeeded",
    "message": null,
    "reset_at": null,
    "at": "[TIMESTAMP]"
  },
  "has_issues_enabled": true,
  "total": 2,
  "repository_total": 4,
  "filter_totals": {
    "all": 4,
    "open": 2,
    "closed": 2
  },
  "totals": {
    "all": 4,
    "open": 2,
    "closed": 2
  },
  "cached": {
    "all": 4,
    "open": 2,
    "closed": 2
  },
  "matched": 1,
  "count_at": "[TIMESTAMP]",
  "catalog_fetched": 4,
  "generation": "[EPOCH]:1",
  "fetched": 2,
  "complete": true,
  "backfill_capped": false,
  "truncated": false,
  "limit": 100,
  "next_after": null,
  "rows": [
    {
      "type": "issue",
      "id": "98",
      "href": "/issue/98",
      "title": "chore: drop deprecated legacy fallback",
      "updated_at": "2026-09-09T11:00:00Z",
      "actor": {
        "name": "contributor",
        "login": "contributor",
        "avatar_url": "https://avatars.githubusercontent.com/u/9919?s=40",
        "is_bot": false,
        "contributor_id": "gh:contributor"
      },
      "number": 98,
      "state": "closed",
      "state_reason": "not_planned",
      "created_at": "2026-09-08T08:00:00Z",
      "closed_at": "2026-09-09T11:00:00Z",
      "labels": [
        {
          "name": "invalid",
          "color": "e4e669",
          "description": null
        }
      ],
      "assignees": [],
      "milestone": null,
      "issue_type": null,
      "comments_count": 0,
      "reactions_count": 0,
      "sub_issues": null,
      "locked": false,
      "pinned": false,
      "author_association": "contributor"
    }
  ],
  "facets": {
    "authors": [
      "contributor",
      "github-actions",
      "maintainer"
    ],
    "labels": [
      {
        "name": "bug",
        "color": "d73a4a",
        "description": "Something isn't working"
      },
      {
        "name": "enhancement",
        "color": "2700af",
        "description": "New feature or request"
      },
      {
        "name": "invalid",
        "color": "e4e669",
        "description": null
      },
      {
        "name": "ui",
        "color": "0e8a16",
        "description": "User interface"
      }
    ],
    "assignees": [
      "maintainer"
    ],
    "milestones": [
      "v1.3"
    ],
    "types": [
      {
        "name": "Bug",
        "color": null,
        "description": null
      },
      {
        "name": "Feature",
        "color": null,
        "description": null
      },
      {
        "name": "Task",
        "color": null,
        "description": null
      }
    ]
  },
  "refresh_timing": {
    "finished_at": "[TIMESTAMP]",
    "duration_ms": [DURATION_MS],
    "provider": "github_cli",
    "request_count": 3,
    "response_body_bytes": [DURATION_MS]
  }
}
? 0
```

## Test: `metab show /issues` reports the `issue-list` kind and cached list summary

```console
$ metab show /issues -C checkout --cache-dir home --config-dir config
show: /issues
route: /issues
object: none
kind: issue-list
views: issue-list (default)
model: issue list envelope; state=current list=open has_issues_enabled=True total=2 repository_total=4 catalog_fetched=4 fetched=2 complete=True backfill_capped=False truncated=False refreshing=False reader=gh:octo-reader fetched_at=[TIMESTAMP]
? 0
```

```console
$ metab show '/issues?state=closed' -C checkout --cache-dir home --config-dir config
show: /issues?state=closed
route: /issues?state=closed
object: none
kind: issue-list
views: issue-list (default)
model: issue list envelope; state=current list=closed has_issues_enabled=True total=2 repository_total=4 catalog_fetched=4 fetched=2 complete=True backfill_capped=False truncated=False refreshing=False reader=gh:octo-reader fetched_at=[TIMESTAMP]
? 0
```
