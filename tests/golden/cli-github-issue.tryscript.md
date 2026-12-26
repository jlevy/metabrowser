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
  DURATION_MS: '\d+'
  ASSET_HASH: '[0-9a-f]{12}'
before: >-
  uv --config-file "$TRYSCRIPT_TEST_DIR/../../uv.toml" run --frozen --no-sync
  --project "$TRYSCRIPT_TEST_DIR/../.." python "$TRYSCRIPT_TEST_DIR/../github_pull_fixture.py" . --issues-fake-gh
---
# Golden tests: GitHub Issue records, Markdown, timeline, and prefetch

`GET /api/plugin/github/issue`, `GET /api/plugin/github/issue-markdown`, and
`GET /api/plugin/github/issues-prefetch` read strictly offline from cache and memory
without calling `gh`. `POST /api/plugin/github/issue-refresh` persists a validated Model
3 `IssueRecord` (`ProviderBlobStore` + `issue_ops`), and
`POST /api/plugin/github/issue-timeline` caches the bounded Conversation timeline.

## Test: non-GitHub folder returns `not_github` on GET and 409 on POST

```console
$ metab api '/api/plugin/github/issue?number=101' -C plainroot --cache-dir home --config-dir config
api: /api/plugin/github/issue?number=101
status: 200
{
  "state": "absent",
  "reason": "not_github",
  "source": null,
  "number": 101,
  "has_issues_enabled": true,
  "fetched_at": null,
  "verified_at": null,
  "verified_by": null,
  "changed": false,
  "record_revision": null,
  "fresh_for_s": 60.0,
  "probe_every_s": null,
  "refreshing": false,
  "last_refresh": null,
  "record": null,
  "repository_labels": [],
  "labels_pending": false
}
? 0
```

```console
$ printf '{"number": 101, "retry": true}\n' > refresh-101.json && metab api /api/plugin/github/issue-refresh -C plainroot --cache-dir home --config-dir config --data refresh-101.json
api: /api/plugin/github/issue-refresh
status: 409
{
  "error": "this server serves no GitHub repository",
  "code": "not_github"
}
Error: /api/plugin/github/issue-refresh returned HTTP 409
? 1
```

## Test: offline GET before refresh answers `absent` without calling `gh`

```console
$ metab api '/api/plugin/github/issue?number=101' -C checkout --cache-dir home --config-dir config
api: /api/plugin/github/issue?number=101
status: 200
{
  "state": "absent",
  "reason": "not_cached",
  "source": "https://github.com/octo/demo",
  "number": 101,
  "has_issues_enabled": true,
  "fetched_at": null,
  "verified_at": null,
  "verified_by": null,
  "changed": false,
  "record_revision": null,
  "fresh_for_s": 60.0,
  "probe_every_s": null,
  "refreshing": false,
  "last_refresh": null,
  "record": null,
  "repository_labels": [],
  "labels_pending": false
}
? 0
```

## Test: POST issue-refresh populates Model 3 IssueRecord and serves offline

```console
$ PATH="$PWD/fake-gh-bin:$PATH" FAKE_GH_SCENARIO="$PWD/fake-gh-scenario.json" FAKE_GH_STATE="$PWD/fake-gh-state.json" metab api /api/plugin/github/issue-refresh -C checkout --cache-dir home --config-dir config --data refresh-101.json > /dev/null
? 0
```

```console
$ metab api '/api/plugin/github/issue?number=101' -C checkout --cache-dir home --config-dir config
api: /api/plugin/github/issue?number=101
status: 200
{
  "state": "current",
  "reason": null,
  "source": "https://github.com/octo/demo",
  "number": 101,
  "has_issues_enabled": true,
  "fetched_at": "[TIMESTAMP]",
  "verified_at": "[TIMESTAMP]",
  "verified_by": "fetch",
  "changed": false,
  "record_revision": "b997413071c652fd12ab7515d41df0da6bc3e3c05b422cdb6ff3e77e2a6e5d12",
  "fresh_for_s": 60.0,
  "probe_every_s": 5.0,
  "refreshing": false,
  "last_refresh": {
    "outcome": "succeeded",
    "message": null,
    "reset_at": null,
    "at": "[TIMESTAMP]"
  },
  "record": {
    "schema_version": 1,
    "projection_version": 1,
    "source": "https://github.com/octo/demo",
    "number": 101,
    "fetched_at": "[TIMESTAMP]",
    "reader": "gh:octo-reader",
    "etags": {
      "repos/octo/demo/issues/101": "W/\"6892ca6e49a968d9d30fbeac5e5d408a97fccc99a8fe59e5cfd22941390879e5\"",
      "repos/octo/demo/issues/101/comments?per_page=100&page=1": "W/\"d57cce3d54d6945f973708c443d9831b439a50ae5165ceba9bda3de0880990ee\""
    },
    "enriched": true,
    "issue": {
      "number": 101,
      "title": "feat: add GitHub Issues browsing tab",
      "body": "Add a read-only **Issues** tab alongside Pulls.\n\nTracks #99 and pull request #7.",
      "body_truncated": false,
      "state": "open",
      "state_reason": null,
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
      "author": "maintainer",
      "author_avatar_url": "https://avatars.githubusercontent.com/u/9919?s=40",
      "author_association": "owner",
      "author_is_bot": false,
      "assignees": [
        {
          "login": "maintainer",
          "avatar_url": "https://avatars.githubusercontent.com/u/9919?s=40",
          "is_bot": false
        }
      ],
      "milestone": {
        "number": 1,
        "title": "v1.3",
        "state": "open",
        "due_on": "2026-11-01T00:00:00Z",
        "open_issues": 2,
        "closed_issues": 1
      },
      "issue_type": {
        "name": "Feature",
        "color": "blue",
        "description": "A new capability"
      },
      "reactions": [
        {
          "content": "+1",
          "count": 6
        },
        {
          "content": "hooray",
          "count": 2
        },
        {
          "content": "heart",
          "count": 1
        }
      ],
      "comments_count": 1,
      "locked": false,
      "active_lock_reason": null,
      "pinned": false,
      "last_edited_at": "2026-09-16T11:00:00Z",
      "created_at": "2026-09-16T10:00:00Z",
      "updated_at": "2026-09-16T18:00:00Z",
      "closed_at": null,
      "closed_by": null,
      "closed_by_avatar_url": null,
      "parent_issue": null,
      "sub_issues": [
        {
          "number": 99,
          "title": "docs: document local SQLite WAL layout",
          "state": "closed",
          "state_reason": "completed",
          "html_url": "https://github.com/octo/demo/issues/99"
        },
        {
          "number": 102,
          "title": "fix: handle empty cache directory cleanly",
          "state": "open",
          "state_reason": null,
          "html_url": "https://github.com/octo/demo/issues/102"
        }
      ],
      "sub_issues_total": 2,
      "sub_issues_completed": 1,
      "linked_prs": [
        {
          "type": "pull-request",
          "number": 7,
          "title": "Count to two",
          "state": "open",
          "state_reason": null,
          "href": "/pull/7",
          "repository": null
        }
      ],
      "participants": [
        {
          "login": "maintainer",
          "avatar_url": "https://avatars.githubusercontent.com/u/9919?s=40",
          "is_bot": false
        },
        {
          "login": "contributor",
          "avatar_url": "https://avatars.githubusercontent.com/u/9919?s=40",
          "is_bot": false
        }
      ],
      "html_url": "https://github.com/octo/demo/issues/101"
    },
    "comments": [
      {
        "id": 910001,
        "author": "contributor",
        "author_avatar_url": "https://avatars.githubusercontent.com/u/9919?s=40",
        "author_association": "contributor",
        "author_is_bot": false,
        "body": "Looks great! Ready to review in #7.",
        "body_truncated": false,
        "reactions": [
          {
            "content": "+1",
            "count": 2
          },
          {
            "content": "heart",
            "count": 1
          }
        ],
        "last_edited_at": "2026-09-16T12:45:00Z",
        "is_minimized": false,
        "minimized_reason": null,
        "html_url": "https://github.com/octo/demo/issues/101#issuecomment-910001",
        "created_at": "2026-09-16T12:30:00Z",
        "updated_at": "2026-09-16T12:45:00Z"
      }
    ],
    "truncated": {
      "comments": false,
      "text": false
    }
  },
  "repository_labels": [],
  "labels_pending": false,
  "refresh_timing": {
    "finished_at": "[TIMESTAMP]",
    "duration_ms": [DURATION_MS],
    "provider": "github_cli",
    "request_count": 5,
    "response_body_bytes": 3035
  }
}
? 0
```

## Test: offline issue-markdown renders body and comment as inert HTML

```console
$ metab api '/api/plugin/github/issue-markdown?number=101&part=body' -C checkout --cache-dir home --config-dir config
api: /api/plugin/github/issue-markdown?number=101&part=body
status: 200
{
  "number": 101,
  "fetched_at": "[TIMESTAMP]",
  "record_revision": "b997413071c652fd12ab7515d41df0da6bc3e3c05b422cdb6ff3e77e2a6e5d12",
  "part": "body",
  "html": "\n<div><div><p>Add a read-only <strong>Issues</strong> tab alongside Pulls.</p>\n<p>Tracks <a href=\"https://github.com/octo/demo/issues/99\" target=\"_blank\" rel=\"noopener noreferrer\">#99</a> and pull request <a href=\"https://github.com/octo/demo/issues/7\" target=\"_blank\" rel=\"noopener noreferrer\">#7</a>.</p></div></div>",
  "assets": {
    "schema_version": "kpress-asset-manifest-v2",
    "assets": [
      {
        "id": "css/style-tokens.css",
        "kind": "package",
        "path": "css/style-tokens.css",
        "mode": "hosted",
        "media_type": "text/css",
        "content_hash": "8efb2fa07a0a0370",
        "output_path": "css/style-tokens.css",
        "public_url": "/kpress-static/@d5d8f1b526343e97/v0.3.12/css/style-tokens.css",
        "entry_point": true,
        "loading": "stylesheet"
      },
      {
        "id": "css/syntax.css",
        "kind": "package",
        "path": "css/syntax.css",
        "mode": "hosted",
        "media_type": "text/css",
        "content_hash": "807cf5be35b5a8dd",
        "output_path": "css/syntax.css",
        "public_url": "/kpress-static/@d5d8f1b526343e97/v0.3.12/css/syntax.css",
        "entry_point": true,
        "loading": "stylesheet"
      },
      {
        "id": "css/document.css",
        "kind": "package",
        "path": "css/document.css",
        "mode": "hosted",
        "media_type": "text/css",
        "content_hash": "bc14c4d38a7a4d65",
        "output_path": "css/document.css",
        "public_url": "/kpress-static/@d5d8f1b526343e97/v0.3.12/css/document.css",
        "entry_point": true,
        "loading": "stylesheet"
      },
      {
        "id": "css/components.css",
        "kind": "package",
        "path": "css/components.css",
        "mode": "hosted",
        "media_type": "text/css",
        "content_hash": "dd7a6187fed676c7",
        "output_path": "css/components.css",
        "public_url": "/kpress-static/@d5d8f1b526343e97/v0.3.12/css/components.css",
        "entry_point": true,
        "loading": "stylesheet"
      },
      {
        "id": "css/print.css",
        "kind": "package",
        "path": "css/print.css",
        "mode": "hosted",
        "media_type": "text/css",
        "content_hash": "8a8f7b928ad6be2f",
        "output_path": "css/print.css",
        "public_url": "/kpress-static/@d5d8f1b526343e97/v0.3.12/css/print.css",
        "entry_point": true,
        "loading": "stylesheet"
      },
      {
        "id": "css/print-fonts.css",
        "kind": "package",
        "path": "css/print-fonts.css",
        "mode": "hosted",
        "media_type": "text/css",
        "content_hash": "f4a0751b8416f372",
        "output_path": "css/print-fonts.css",
        "public_url": "/kpress-static/@d5d8f1b526343e97/v0.3.12/css/print-fonts.css",
        "entry_point": true,
        "loading": "stylesheet"
      },
      {
        "id": "css/mono-planetaire-400-normal.css",
        "kind": "package",
        "path": "css/mono-planetaire-400-normal.css",
        "mode": "hosted",
        "media_type": "text/css",
        "content_hash": "9a5f82ca54019902",
        "output_path": "css/mono-planetaire-400-normal.css",
        "public_url": "/kpress-static/@d5d8f1b526343e97/v0.3.12/css/mono-planetaire-400-normal.css",
        "entry_point": true,
        "loading": "stylesheet"
      },
      {
        "id": "css/mono-planetaire-700-normal.css",
        "kind": "package",
        "path": "css/mono-planetaire-700-normal.css",
        "mode": "hosted",
        "media_type": "text/css",
        "content_hash": "c5232ad5d38dc5a6",
        "output_path": "css/mono-planetaire-700-normal.css",
        "public_url": "/kpress-static/@d5d8f1b526343e97/v0.3.12/css/mono-planetaire-700-normal.css",
        "entry_point": true,
        "loading": "stylesheet"
      },
      {
        "id": "css/mono-planetaire-400-italic.css",
        "kind": "package",
        "path": "css/mono-planetaire-400-italic.css",
        "mode": "hosted",
        "media_type": "text/css",
        "content_hash": "34bd1d5b7aa5a794",
        "output_path": "css/mono-planetaire-400-italic.css",
        "public_url": "/kpress-static/@d5d8f1b526343e97/v0.3.12/css/mono-planetaire-400-italic.css",
        "entry_point": true,
        "loading": "stylesheet"
      },
      {
        "id": "css/mono-planetaire-700-italic.css",
        "kind": "package",
        "path": "css/mono-planetaire-700-italic.css",
        "mode": "hosted",
        "media_type": "text/css",
        "content_hash": "8fe04148a6caac2d",
        "output_path": "css/mono-planetaire-700-italic.css",
        "public_url": "/kpress-static/@d5d8f1b526343e97/v0.3.12/css/mono-planetaire-700-italic.css",
        "entry_point": true,
        "loading": "stylesheet"
      }
    ]
  }
}
? 0
```

## Test: issue-timeline caches expanded events and serves `cached_only` offline

```console
$ metab api '/api/plugin/github/issue?number=101' -C checkout --cache-dir home --config-dir config --json > issue-101.json
? 0
```

```console
$ rev=$(sed -n 's/.*"record_revision": "\([0-9a-f]*\)".*/\1/p' issue-101.json | head -n 1) && printf '{"number": 101, "record_revision": "%s"}\n' "$rev" > timeline-101.json && printf '{"number": 101, "record_revision": "%s", "cached_only": true}\n' "$rev" > timeline-101-cached.json && PATH="$PWD/fake-gh-bin:$PATH" FAKE_GH_SCENARIO="$PWD/fake-gh-scenario.json" FAKE_GH_STATE="$PWD/fake-gh-state.json" metab api /api/plugin/github/issue-timeline -C checkout --cache-dir home --config-dir config --data timeline-101.json
api: /api/plugin/github/issue-timeline
status: 200
{
  "record_revision": "b997413071c652fd12ab7515d41df0da6bc3e3c05b422cdb6ff3e77e2a6e5d12",
  "state": "complete",
  "events": [
    {
      "kind": "labeled",
      "id": "LE_101_1",
      "actor": "maintainer",
      "actor_avatar_url": "https://avatars.githubusercontent.com/u/9919?s=40",
      "created_at": "2026-09-16T10:05:00Z",
      "label": {
        "name": "enhancement",
        "color": "2700af",
        "description": "New feature or request"
      }
    },
    {
      "kind": "comment",
      "id": "910001"
    },
    {
      "kind": "cross_referenced",
      "id": "CRE_101_7",
      "actor": "contributor",
      "actor_avatar_url": "https://avatars.githubusercontent.com/u/9919?s=40",
      "created_at": "2026-09-16T14:00:00Z",
      "source_kind": "pull",
      "source_number": 7,
      "source_title": "Count to two",
      "source_state": "open",
      "source_repository": "octo/demo",
      "source_url": "https://github.com/octo/demo/pull/7",
      "will_close_target": true
    }
  ],
  "comment_meta": {
    "comment:910001": {
      "last_edited_at": "2026-09-16T12:45:00Z"
    }
  },
  "description_edited_at": "2026-09-16T11:00:00Z"
}
? 0
```

```console
$ metab api /api/plugin/github/issue-timeline -C checkout --cache-dir home --config-dir config --data timeline-101-cached.json
api: /api/plugin/github/issue-timeline
status: 200
{
  "record_revision": "b997413071c652fd12ab7515d41df0da6bc3e3c05b422cdb6ff3e77e2a6e5d12",
  "state": "complete",
  "events": [
    {
      "kind": "labeled",
      "id": "LE_101_1",
      "actor": "maintainer",
      "actor_avatar_url": "https://avatars.githubusercontent.com/u/9919?s=40",
      "created_at": "2026-09-16T10:05:00Z",
      "label": {
        "name": "enhancement",
        "color": "2700af",
        "description": "New feature or request"
      }
    },
    {
      "kind": "comment",
      "id": "910001"
    },
    {
      "kind": "cross_referenced",
      "id": "CRE_101_7",
      "actor": "contributor",
      "actor_avatar_url": "https://avatars.githubusercontent.com/u/9919?s=40",
      "created_at": "2026-09-16T14:00:00Z",
      "source_kind": "pull",
      "source_number": 7,
      "source_title": "Count to two",
      "source_state": "open",
      "source_repository": "octo/demo",
      "source_url": "https://github.com/octo/demo/pull/7",
      "will_close_target": true
    }
  ],
  "comment_meta": {
    "comment:910001": {
      "last_edited_at": "2026-09-16T12:45:00Z"
    }
  },
  "description_edited_at": "2026-09-16T11:00:00Z"
}
? 0
```

## Test: issues-prefetch reports idle lane and queues speculative work

```console
$ metab api /api/plugin/github/issues-prefetch -C checkout --cache-dir home --config-dir config
api: /api/plugin/github/issues-prefetch
status: 200
{
  "state": "idle",
  "source": "https://github.com/octo/demo",
  "running": null,
  "queue": [],
  "caps": {
    "records_per_hour": 16,
    "records_per_scan": 8,
    "records_used_hour": 0,
    "records_used_scan": 0
  },
  "recent": []
}
? 0
```

```console
$ printf '{"records": [101], "changed": false}\n' > prefetch-101.json && metab api /api/plugin/github/issues-prefetch -C checkout --cache-dir home --config-dir config --data prefetch-101.json
api: /api/plugin/github/issues-prefetch
status: 202
{
  "prefetch": "started",
  "lane": {
    "state": "running",
    "source": "https://github.com/octo/demo",
    "running": null,
    "queue": [
      101
    ],
    "caps": {
      "records_per_hour": 16,
      "records_per_scan": 8,
      "records_used_hour": 0,
      "records_used_scan": 0
    },
    "recent": []
  }
}
? 0
```

## Test: `metab show /issue/101` reports the issue kind and summary offline

```console
$ metab show /issue/101 -C checkout --cache-dir home --config-dir config
show: /issue/101
route: /issue/101
object: issue 101
kind: issue
views: issue (default)
model: issue envelope; state=current issue_state=open fetched_at=[TIMESTAMP] reader=gh:octo-reader comments=1
? 0
```
