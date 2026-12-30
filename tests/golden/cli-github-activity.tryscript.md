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
  GIT_CONFIG_GLOBAL: "/dev/null"
  GIT_CONFIG_SYSTEM: "/dev/null"
patterns:
  TIMESTAMP: '\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z'
  FRESH_FOR: '\d+(?:\.\d+)?'
before: >-
  unset GIT_DIR GIT_WORK_TREE GIT_INDEX_FILE GIT_COMMON_DIR GIT_OBJECT_DIRECTORY GIT_ALTERNATE_OBJECT_DIRECTORIES GIT_PREFIX GIT_NAMESPACE GIT_CEILING_DIRECTORIES &&
  mkdir -p plainroot checkout &&
  printf 'plain folder\n' > plainroot/notes.txt &&
  git -C checkout init -q --initial-branch=main . &&
  printf '# Demo\n' > checkout/README.md &&
  git -C checkout add README.md &&
  GIT_AUTHOR_NAME='Alice' GIT_AUTHOR_EMAIL='alice@example.com' GIT_COMMITTER_NAME='Alice' GIT_COMMITTER_EMAIL='alice@example.com' GIT_AUTHOR_DATE='2026-09-14T10:00:00Z' GIT_COMMITTER_DATE='2026-09-14T10:00:00Z' git -C checkout commit -q -m 'Initial import' &&
  printf 'def search(): return []\n' > checkout/search.py &&
  git -C checkout add search.py &&
  GIT_AUTHOR_NAME='Alice' GIT_AUTHOR_EMAIL='alice@example.com' GIT_COMMITTER_NAME='Alice' GIT_COMMITTER_EMAIL='alice@example.com' GIT_AUTHOR_DATE='2026-09-16T12:00:00Z' GIT_COMMITTER_DATE='2026-09-16T12:00:00Z' git -C checkout commit -q -m 'Add search index (#41)' &&
  git -C checkout branch feat/activity HEAD &&
  git -C checkout remote add origin https://github.com/octo/demo.git &&
  printf '{}\n' > empty.json &&
  OID1=$(git -C checkout rev-list --reverse HEAD | sed -n '1p') &&
  OID2=$(git -C checkout rev-list --reverse HEAD | sed -n '2p') &&
  printf '{"sample_oids":["%s","%s"],"logins":["maintainer"]}\n' "$OID1" "$OID2" > contrib-refresh.json &&
  uv --config-file "$TRYSCRIPT_TEST_DIR/../../uv.toml" run --frozen --no-sync
  --project "$TRYSCRIPT_TEST_DIR/../.." python "$TRYSCRIPT_TEST_DIR/../github_pull_fixture.py" . --activity-fake-gh
---
# Golden tests: GitHub repository activity, release Markdown, and GitHub-enriched `/api/updates`

`GET /api/plugin/github/activity` reads cached repository `/activity` and bounded
`/events` rows, indexed `pulls` velocity KPIs, `repo_metadata` releases, and optional
linked pull-request chips for named branches strictly from disk with no network or `gh`
calls. `POST /api/plugin/github/activity-refresh` performs conditional-ETag REST fetches
and persists rows in `catalog.sqlite3` (`repo_ops`).
`GET /api/plugin/github/release-markdown` renders cached release notes offline as inert
HTML. When serving a GitHub repository, `/api/updates` and `/api/updates/item` lazily
load `pull-requests` and `github-activity` provider sources for squash-merge pairing,
contributor enrichment, and fallback ref-move suppression.

`tests/fixtures/github-pull/no-gh` sits first on `PATH`, so every bare `metab` command
below fails immediately if it attempts to invoke `gh`. Only explicit refresh calls
prepend `$PWD/fake-gh-bin` (installed by `github_pull_fixture.py --activity-fake-gh`).

## Test: non-GitHub folder returns `not_github` on GET and 409 on POST and release-markdown

```console
$ metab api /api/plugin/github/activity -C plainroot --cache-dir home --config-dir config
api: /api/plugin/github/activity
status: 200
{
  "state": "not_github",
  "reason": "not_github",
  "freshness": "absent",
  "source": null,
  "reader": null,
  "window": "30d",
  "fetched_at": null,
  "fresh_for_s": 0.0,
  "revision": null,
  "refreshing": false,
  "hold": null,
  "last_refresh": null,
  "covers_since": {
    "activity": null,
    "events": null
  },
  "activity_items": [],
  "event_items": [],
  "releases": [],
  "releases_total": null,
  "pull_velocity": {
    "available": false,
    "opened": 0,
    "merged": 0,
    "closed": 0,
    "open_total": 0,
    "open_ready": 0,
    "open_failing": 0,
    "limited": false
  },
  "issue_velocity": {
    "open_total": null,
    "opened": 0,
    "closed": 0,
    "bounded": true,
    "covers_since": null
  },
  "branch_pulls": {},
  "commit_groups": {
    "available": false,
    "pulls": [],
    "stacks": [],
    "stacks_available": false,
    "truncated": false
  }
}
? 0
```

```console
$ metab api /api/plugin/github/activity-refresh -C plainroot --cache-dir home --config-dir config --data empty.json
api: /api/plugin/github/activity-refresh
status: 409
{
  "error": "this server serves no GitHub repository",
  "code": "not_github"
}
Error: /api/plugin/github/activity-refresh returned HTTP 409
? 1
```

```console
$ metab api '/api/plugin/github/release-markdown?id=RE_kwDOdemo0002' -C plainroot --cache-dir home --config-dir config
api: /api/plugin/github/release-markdown?id=RE_kwDOdemo0002
status: 409
{
  "error": "this server serves no GitHub repository",
  "code": "not_github"
}
Error: /api/plugin/github/release-markdown?id=RE_kwDOdemo0002 returned HTTP 409
? 1
```

## Test: offline GET before any refresh answers `absent` without calling `gh`

```console
$ metab api /api/plugin/github/activity -C checkout --cache-dir home --config-dir config
api: /api/plugin/github/activity
status: 200
{
  "state": "absent",
  "reason": "not_cached",
  "freshness": "absent",
  "source": "https://github.com/octo/demo",
  "reader": null,
  "window": "30d",
  "fetched_at": null,
  "fresh_for_s": 0.0,
  "revision": null,
  "refreshing": false,
  "hold": null,
  "last_refresh": null,
  "covers_since": {
    "activity": null,
    "events": null
  },
  "activity_items": [],
  "event_items": [],
  "releases": [],
  "releases_total": null,
  "pull_velocity": {
    "available": false,
    "opened": 0,
    "merged": 0,
    "closed": 0,
    "open_total": 0,
    "open_ready": 0,
    "open_failing": 0,
    "limited": false
  },
  "issue_velocity": {
    "available": false,
    "has_issues_enabled": true,
    "open_total": null,
    "opened": 0,
    "closed": 0,
    "bounded": true,
    "covers_since": null
  },
  "branch_pulls": {},
  "commit_groups": {
    "available": false,
    "pulls": [],
    "stacks": [],
    "stacks_available": false,
    "truncated": false
  }
}
? 0
```

## Test: POST refreshes populate pulls, repo-metadata, contributors, and activity caches

```console
$ PATH=$PWD/fake-gh-bin:$PATH FAKE_GH_SCENARIO=$PWD/fake-gh-scenario.json FAKE_GH_STATE=$PWD/fake-gh-state.json FAKE_GH_LOG=$PWD/fake-gh-log.jsonl metab api /api/plugin/github/pulls-refresh -C checkout --cache-dir home --config-dir config --data empty.json >/dev/null
? 0
```

```console
$ PATH=$PWD/fake-gh-bin:$PATH FAKE_GH_SCENARIO=$PWD/fake-gh-scenario.json FAKE_GH_STATE=$PWD/fake-gh-state.json FAKE_GH_LOG=$PWD/fake-gh-log.jsonl metab api /api/plugin/github/repo-metadata-refresh -C checkout --cache-dir home --config-dir config --data empty.json >/dev/null
? 0
```

```console
$ PATH=$PWD/fake-gh-bin:$PATH FAKE_GH_SCENARIO=$PWD/fake-gh-scenario.json FAKE_GH_STATE=$PWD/fake-gh-state.json FAKE_GH_LOG=$PWD/fake-gh-log.jsonl metab api /api/plugin/github/contributors-refresh -C checkout --cache-dir home --config-dir config --data contrib-refresh.json >/dev/null
? 0
```

```console
$ PATH=$PWD/fake-gh-bin:$PATH FAKE_GH_SCENARIO=$PWD/fake-gh-scenario.json FAKE_GH_STATE=$PWD/fake-gh-state.json FAKE_GH_LOG=$PWD/fake-gh-log.jsonl metab api /api/plugin/github/activity-refresh -C checkout --cache-dir home --config-dir config --data empty.json
api: /api/plugin/github/activity-refresh
status: 202
{
  "refresh": "started",
  "activity": {
    "state": "stale",
    "reason": null,
    "freshness": "stale",
    "source": "https://github.com/octo/demo",
    "reader": "gh:octo-reader",
    "window": "30d",
    "fetched_at": null,
    "fresh_for_s": 0.0,
    "revision": "8f10f7de5375dba7ba691bb4acfb38037449e2e21f0a72bd3c11b12fa7f1cb28",
    "refreshing": true,
    "hold": null,
    "last_refresh": null,
    "covers_since": {
      "activity": null,
      "events": null
    },
    "activity_items": [],
    "event_items": [],
    "releases": [
      {
        "type": "release",
        "id": "RE_kwDOdemo0002",
        "href": "https://github.com/octo/demo/releases/tag/v1.2.0",
        "title": "Demo 1.2.0",
        "updated_at": "2026-09-16T15:00:00Z",
        "actor": {
          "name": "maintainer",
          "login": "maintainer",
          "avatar_url": "https://avatars.githubusercontent.com/u/9919?s=40",
          "is_bot": false,
          "contributor_id": "gh:maintainer"
        },
        "tag_name": "v1.2.0",
        "is_prerelease": false,
        "is_draft": false,
        "published_at": "2026-09-16T15:00:00Z",
        "url": "https://github.com/octo/demo/releases/tag/v1.2.0",
        "notes_excerpt": "## Highlights\n\n- Added **activity** feed and *release notes*.",
        "notes_blob_key": null,
        "has_notes": true,
        "notes_spilled": false
      },
      {
        "type": "release",
        "id": "RE_kwDOdemo0001",
        "href": "https://github.com/octo/demo/releases/tag/v1.1.0",
        "title": "Demo 1.1.0",
        "updated_at": "2026-08-20T10:30:00Z",
        "actor": {
          "name": "maintainer",
          "login": "maintainer",
          "avatar_url": "https://avatars.githubusercontent.com/u/9919?s=40",
          "is_bot": false,
          "contributor_id": "gh:maintainer"
        },
        "tag_name": "v1.1.0",
        "is_prerelease": false,
        "is_draft": false,
        "published_at": "2026-08-20T10:30:00Z",
        "url": "https://github.com/octo/demo/releases/tag/v1.1.0",
        "notes_excerpt": "Initial public preview.",
        "notes_blob_key": null,
        "has_notes": true,
        "notes_spilled": false
      }
    ],
    "releases_total": 2,
    "pull_velocity": {
      "available": true,
      "opened": 0,
      "merged": 0,
      "closed": 0,
      "open_total": 1,
      "open_ready": 0,
      "open_failing": 0,
      "limited": false
    },
    "issue_velocity": {
      "available": false,
      "has_issues_enabled": true,
      "open_total": 5,
      "opened": 0,
      "closed": 0,
      "bounded": true,
      "covers_since": null
    },
    "branch_pulls": {},
    "commit_groups": {
      "available": true,
      "pulls": [],
      "stacks": [],
      "stacks_available": false,
      "truncated": false
    }
  },
  "status_route": "/api/plugin/github/activity"
}
after: /api/plugin/github/activity
status: 200
{
  "state": "current",
  "reason": null,
  "freshness": "current",
  "source": "https://github.com/octo/demo",
  "reader": "gh:octo-reader",
  "window": "30d",
  "fetched_at": "[TIMESTAMP]",
  "fresh_for_s": [FRESH_FOR],
  "revision": "afc81c35405e8a5cc56cef62e0f291754216ebe954332210f81ce82cbabf2905",
  "refreshing": false,
  "hold": null,
  "last_refresh": {
    "outcome": "succeeded",
    "message": null,
    "reset_at": null,
    "at": "[TIMESTAMP]"
  },
  "covers_since": {
    "activity": "2026-09-15T10:00:00Z",
    "events": "2026-09-16T12:00:00Z"
  },
  "activity_items": [],
  "event_items": [],
  "releases": [
    {
      "type": "release",
      "id": "RE_kwDOdemo0002",
      "href": "https://github.com/octo/demo/releases/tag/v1.2.0",
      "title": "Demo 1.2.0",
      "updated_at": "2026-09-16T15:00:00Z",
      "actor": {
        "name": "maintainer",
        "login": "maintainer",
        "avatar_url": "https://avatars.githubusercontent.com/u/9919?s=40",
        "is_bot": false,
        "contributor_id": "gh:maintainer"
      },
      "tag_name": "v1.2.0",
      "is_prerelease": false,
      "is_draft": false,
      "published_at": "2026-09-16T15:00:00Z",
      "url": "https://github.com/octo/demo/releases/tag/v1.2.0",
      "notes_excerpt": "## Highlights\n\n- Added **activity** feed and *release notes*.",
      "notes_blob_key": null,
      "has_notes": true,
      "notes_spilled": false
    },
    {
      "type": "release",
      "id": "RE_kwDOdemo0001",
      "href": "https://github.com/octo/demo/releases/tag/v1.1.0",
      "title": "Demo 1.1.0",
      "updated_at": "2026-08-20T10:30:00Z",
      "actor": {
        "name": "maintainer",
        "login": "maintainer",
        "avatar_url": "https://avatars.githubusercontent.com/u/9919?s=40",
        "is_bot": false,
        "contributor_id": "gh:maintainer"
      },
      "tag_name": "v1.1.0",
      "is_prerelease": false,
      "is_draft": false,
      "published_at": "2026-08-20T10:30:00Z",
      "url": "https://github.com/octo/demo/releases/tag/v1.1.0",
      "notes_excerpt": "Initial public preview.",
      "notes_blob_key": null,
      "has_notes": true,
      "notes_spilled": false
    }
  ],
  "releases_total": 2,
  "pull_velocity": {
    "available": true,
    "opened": 0,
    "merged": 0,
    "closed": 0,
    "open_total": 1,
    "open_ready": 0,
    "open_failing": 0,
    "limited": false
  },
  "issue_velocity": {
    "available": false,
    "has_issues_enabled": true,
    "open_total": 5,
    "opened": 0,
    "closed": 0,
    "bounded": true,
    "covers_since": "2026-09-16T12:00:00Z"
  },
  "branch_pulls": {},
  "commit_groups": {
    "available": true,
    "pulls": [],
    "stacks": [],
    "stacks_available": false,
    "truncated": false
  }
}
? 0
```

## Test: offline GET with window, now, and repeated branch params returns activity, KPIs, releases, and branch pull chips

```console
$ metab api '/api/plugin/github/activity?window=30d&now=1789689600&branch=main&branch=feat/activity' -C checkout --cache-dir home --config-dir config
api: /api/plugin/github/activity?window=30d&now=1789689600&branch=main&branch=feat/activity
status: 200
{
  "state": "current",
  "reason": null,
  "freshness": "current",
  "source": "https://github.com/octo/demo",
  "reader": "gh:octo-reader",
  "window": "30d",
  "fetched_at": "[TIMESTAMP]",
  "fresh_for_s": [FRESH_FOR],
  "revision": "11c5c0455590529f05f6c3cce6897c26b6860a7850e75bf17604fa1cdedf0c71",
  "refreshing": false,
  "hold": null,
  "last_refresh": {
    "outcome": "succeeded",
    "message": null,
    "reset_at": null,
    "at": "[TIMESTAMP]"
  },
  "covers_since": {
    "activity": "2026-09-15T10:00:00Z",
    "events": "2026-09-16T12:00:00Z"
  },
  "activity_items": [
    {
      "id": 8103,
      "activity_type": "push",
      "ref": "refs/heads/feat/activity",
      "before": "7e3456697e3357876af173958d5c85f140aef1e2",
      "after": "b34ca8dfb4eb2b615331dd9e4fac88775be67e5c",
      "timestamp": "2026-09-16T16:30:00Z",
      "actor": {
        "name": "maintainer",
        "login": "maintainer",
        "avatar_url": "https://avatars.githubusercontent.com/u/9919?s=40",
        "is_bot": false,
        "contributor_id": "gh:maintainer"
      }
    },
    {
      "id": 8102,
      "activity_type": "pr_merge",
      "ref": "refs/heads/main",
      "before": "7e3456697e3357876af173958d5c85f140aef1e2",
      "after": "b34ca8dfb4eb2b615331dd9e4fac88775be67e5c",
      "timestamp": "2026-09-16T12:00:00Z",
      "actor": {
        "name": "octocat",
        "login": "octocat",
        "avatar_url": "https://avatars.githubusercontent.com/u/583231?s=40",
        "is_bot": false,
        "contributor_id": "gh:octocat"
      }
    },
    {
      "id": 8101,
      "activity_type": "branch_creation",
      "ref": "refs/heads/feat/activity",
      "before": null,
      "after": "b34ca8dfb4eb2b615331dd9e4fac88775be67e5c",
      "timestamp": "2026-09-15T10:00:00Z",
      "actor": {
        "name": "octocat",
        "login": "octocat",
        "avatar_url": "https://avatars.githubusercontent.com/u/583231?s=40",
        "is_bot": false,
        "contributor_id": "gh:octocat"
      }
    }
  ],
  "event_items": [
    {
      "id": "ev-9102",
      "event_type": "IssueCommentEvent",
      "action": "created",
      "ref": null,
      "ref_type": null,
      "number": 42,
      "title": "Add activity dashboard",
      "url": "https://github.com/octo/demo/pull/42#issuecomment-7001",
      "merge_commit_sha": null,
      "state_reason": null,
      "review_state": null,
      "is_pull_request": true,
      "is_prerelease": false,
      "comment_id": 7001,
      "timestamp": "2026-09-16T17:00:00Z",
      "actor": {
        "name": "maintainer",
        "login": "maintainer",
        "avatar_url": "https://avatars.githubusercontent.com/u/9919?s=40",
        "is_bot": false,
        "contributor_id": "gh:maintainer"
      }
    },
    {
      "id": "ev-9101",
      "event_type": "CreateEvent",
      "action": null,
      "ref": "v1.2.0",
      "ref_type": "tag",
      "number": null,
      "title": null,
      "url": null,
      "merge_commit_sha": null,
      "state_reason": null,
      "review_state": null,
      "is_pull_request": false,
      "is_prerelease": false,
      "comment_id": null,
      "timestamp": "2026-09-16T15:00:00Z",
      "actor": {
        "name": "maintainer",
        "login": "maintainer",
        "avatar_url": "https://avatars.githubusercontent.com/u/9919?s=40",
        "is_bot": false,
        "contributor_id": "gh:maintainer"
      }
    },
    {
      "id": "ev-9103",
      "event_type": "IssuesEvent",
      "action": "opened",
      "ref": null,
      "ref_type": null,
      "number": 101,
      "title": "Investigate cache latency",
      "url": "https://github.com/octo/demo/issues/101",
      "merge_commit_sha": null,
      "state_reason": null,
      "review_state": null,
      "is_pull_request": false,
      "is_prerelease": false,
      "comment_id": null,
      "timestamp": "2026-09-16T14:00:00Z",
      "actor": {
        "name": "octocat",
        "login": "octocat",
        "avatar_url": "https://avatars.githubusercontent.com/u/583231?s=40",
        "is_bot": false,
        "contributor_id": "gh:octocat"
      }
    },
    {
      "id": "ev-9104",
      "event_type": "PullRequestEvent",
      "action": "merged",
      "ref": null,
      "ref_type": null,
      "number": 41,
      "title": "Add search index",
      "url": "https://github.com/octo/demo/pull/41",
      "merge_commit_sha": "b34ca8dfb4eb2b615331dd9e4fac88775be67e5c",
      "state_reason": null,
      "review_state": null,
      "is_pull_request": true,
      "is_prerelease": false,
      "comment_id": null,
      "timestamp": "2026-09-16T12:00:00Z",
      "actor": {
        "name": "octocat",
        "login": "octocat",
        "avatar_url": "https://avatars.githubusercontent.com/u/583231?s=40",
        "is_bot": false,
        "contributor_id": "gh:octocat"
      }
    }
  ],
  "releases": [
    {
      "type": "release",
      "id": "RE_kwDOdemo0002",
      "href": "https://github.com/octo/demo/releases/tag/v1.2.0",
      "title": "Demo 1.2.0",
      "updated_at": "2026-09-16T15:00:00Z",
      "actor": {
        "name": "maintainer",
        "login": "maintainer",
        "avatar_url": "https://avatars.githubusercontent.com/u/9919?s=40",
        "is_bot": false,
        "contributor_id": "gh:maintainer"
      },
      "tag_name": "v1.2.0",
      "is_prerelease": false,
      "is_draft": false,
      "published_at": "2026-09-16T15:00:00Z",
      "url": "https://github.com/octo/demo/releases/tag/v1.2.0",
      "notes_excerpt": "## Highlights\n\n- Added **activity** feed and *release notes*.",
      "notes_blob_key": null,
      "has_notes": true,
      "notes_spilled": false
    },
    {
      "type": "release",
      "id": "RE_kwDOdemo0001",
      "href": "https://github.com/octo/demo/releases/tag/v1.1.0",
      "title": "Demo 1.1.0",
      "updated_at": "2026-08-20T10:30:00Z",
      "actor": {
        "name": "maintainer",
        "login": "maintainer",
        "avatar_url": "https://avatars.githubusercontent.com/u/9919?s=40",
        "is_bot": false,
        "contributor_id": "gh:maintainer"
      },
      "tag_name": "v1.1.0",
      "is_prerelease": false,
      "is_draft": false,
      "published_at": "2026-08-20T10:30:00Z",
      "url": "https://github.com/octo/demo/releases/tag/v1.1.0",
      "notes_excerpt": "Initial public preview.",
      "notes_blob_key": null,
      "has_notes": true,
      "notes_spilled": false
    }
  ],
  "releases_total": 2,
  "pull_velocity": {
    "available": true,
    "opened": 2,
    "merged": 1,
    "closed": 0,
    "open_total": 1,
    "open_ready": 0,
    "open_failing": 0,
    "limited": false
  },
  "issue_velocity": {
    "available": false,
    "has_issues_enabled": true,
    "open_total": 5,
    "opened": 1,
    "closed": 0,
    "bounded": true,
    "covers_since": "2026-09-16T12:00:00Z"
  },
  "branch_pulls": {
    "main": [],
    "feat/activity": [
      {
        "number": 42,
        "title": "Add activity dashboard",
        "state": "open"
      }
    ]
  },
  "commit_groups": {
    "available": true,
    "pulls": [
      {
        "number": 42,
        "title": "Add activity dashboard",
        "state": "open",
        "href": "/pull/42",
        "merged_at": null,
        "head_oid": "0000000000000000000000000000000000000000",
        "merge_commit_oid": null,
        "base_ref": "main",
        "head_ref": "feat/activity",
        "stack_number": null
      },
      {
        "number": 41,
        "title": "Add search index",
        "state": "merged",
        "href": "/pull/41",
        "merged_at": "2026-09-16T12:00:00Z",
        "head_oid": "0000000000000000000000000000000000000000",
        "merge_commit_oid": "b34ca8dfb4eb2b615331dd9e4fac88775be67e5c",
        "base_ref": "main",
        "head_ref": "feat/search",
        "stack_number": null
      }
    ],
    "stacks": [],
    "stacks_available": false,
    "truncated": false
  }
}
? 0
```

## Test: POST activity-refresh while fresh returns 200 `not_due` without calling `gh`

```console
$ metab api /api/plugin/github/activity-refresh -C checkout --cache-dir home --config-dir config --data empty.json
api: /api/plugin/github/activity-refresh
status: 200
{
  "refresh": "not_due",
  "activity": {
    "state": "current",
    "reason": null,
    "freshness": "current",
    "source": "https://github.com/octo/demo",
    "reader": "gh:octo-reader",
    "window": "30d",
    "fetched_at": "[TIMESTAMP]",
    "fresh_for_s": [FRESH_FOR],
    "revision": "afc81c35405e8a5cc56cef62e0f291754216ebe954332210f81ce82cbabf2905",
    "refreshing": false,
    "hold": null,
    "last_refresh": {
      "outcome": "succeeded",
      "message": null,
      "reset_at": null,
      "at": "[TIMESTAMP]"
    },
    "covers_since": {
      "activity": "2026-09-15T10:00:00Z",
      "events": "2026-09-16T12:00:00Z"
    },
    "activity_items": [],
    "event_items": [],
    "releases": [
      {
        "type": "release",
        "id": "RE_kwDOdemo0002",
        "href": "https://github.com/octo/demo/releases/tag/v1.2.0",
        "title": "Demo 1.2.0",
        "updated_at": "2026-09-16T15:00:00Z",
        "actor": {
          "name": "maintainer",
          "login": "maintainer",
          "avatar_url": "https://avatars.githubusercontent.com/u/9919?s=40",
          "is_bot": false,
          "contributor_id": "gh:maintainer"
        },
        "tag_name": "v1.2.0",
        "is_prerelease": false,
        "is_draft": false,
        "published_at": "2026-09-16T15:00:00Z",
        "url": "https://github.com/octo/demo/releases/tag/v1.2.0",
        "notes_excerpt": "## Highlights\n\n- Added **activity** feed and *release notes*.",
        "notes_blob_key": null,
        "has_notes": true,
        "notes_spilled": false
      },
      {
        "type": "release",
        "id": "RE_kwDOdemo0001",
        "href": "https://github.com/octo/demo/releases/tag/v1.1.0",
        "title": "Demo 1.1.0",
        "updated_at": "2026-08-20T10:30:00Z",
        "actor": {
          "name": "maintainer",
          "login": "maintainer",
          "avatar_url": "https://avatars.githubusercontent.com/u/9919?s=40",
          "is_bot": false,
          "contributor_id": "gh:maintainer"
        },
        "tag_name": "v1.1.0",
        "is_prerelease": false,
        "is_draft": false,
        "published_at": "2026-08-20T10:30:00Z",
        "url": "https://github.com/octo/demo/releases/tag/v1.1.0",
        "notes_excerpt": "Initial public preview.",
        "notes_blob_key": null,
        "has_notes": true,
        "notes_spilled": false
      }
    ],
    "releases_total": 2,
    "pull_velocity": {
      "available": true,
      "opened": 0,
      "merged": 0,
      "closed": 0,
      "open_total": 1,
      "open_ready": 0,
      "open_failing": 0,
      "limited": false
    },
    "issue_velocity": {
      "available": false,
      "has_issues_enabled": true,
      "open_total": 5,
      "opened": 0,
      "closed": 0,
      "bounded": true,
      "covers_since": "2026-09-16T12:00:00Z"
    },
    "branch_pulls": {},
    "commit_groups": {
      "available": true,
      "pulls": [],
      "stacks": [],
      "stacks_available": false,
      "truncated": false
    }
  },
  "status_route": "/api/plugin/github/activity"
}
? 0
```

## Test: offline GET release-markdown renders inert HTML and returns 404 for unknown release

```console
$ metab api '/api/plugin/github/release-markdown?id=RE_kwDOdemo0002' -C checkout --cache-dir home --config-dir config
api: /api/plugin/github/release-markdown?id=RE_kwDOdemo0002
status: 200
{
  "release_id": "RE_kwDOdemo0002",
  "tag_name": "v1.2.0",
  "revision": "2dad851070f1d3ae7552112bfada6aa1804c5ad482c029b843ceef74740535bb",
  "truncated": false,
  "html": "\n<div><div><h2>Highlights</h2>\n<ul>\n<li>Added <strong>activity</strong> feed and <em>release notes</em>.</li>\n</ul></div></div>",
  "assets": {
...
  }
}
? 0
```

```console
$ metab api '/api/plugin/github/release-markdown?id=RE_missing' -C checkout --cache-dir home --config-dir config
api: /api/plugin/github/release-markdown?id=RE_missing
status: 404
{
  "error": "Release not found.",
  "code": "release_not_found"
}
Error: /api/plugin/github/release-markdown?id=RE_missing returned HTTP 404
? 1
```

## Test: GitHub-enriched `/api/updates` pairs squash merges, enriches local commits, suppresses ref-moved, and expands `/api/updates/item`

```console
$ metab api '/api/updates?window=30d&scope=default&sync=1&now=1789689600' -C checkout --cache-dir home --config-dir config
api: /api/updates?window=30d&scope=default&sync=1&now=1789689600
status: 200
{
  "rows": [
    {
      "type": "update",
      "id": "pull-request/42@2026-09-16T17:00:00Z",
      "href": "/pull/42",
      "title": "Add activity dashboard",
      "updated_at": "2026-09-16T17:00:00Z",
      "actor": {
        "name": "maintainer",
        "login": "maintainer",
        "avatar_url": "https://avatars.githubusercontent.com/u/9919?s=40",
        "is_bot": false,
        "contributor_id": "gh:maintainer"
      },
      "subject": {
        "type": "pull-request",
        "id": "42",
        "parent": null
      },
      "since": "2026-09-16T17:00:00Z",
      "until": "2026-09-16T17:00:00Z",
      "open": false,
      "counts": {
        "comments": 1
      },
      "members": [
        {
          "type": "event",
          "id": "comment/7001",
          "parent": null
        }
      ],
      "members_truncated": false
    },
    {
      "type": "update",
      "id": "ref/refs/heads/feat/activity@2026-09-16T16:30:00Z",
      "href": "/commit/b34ca8dfb4eb2b615331dd9e4fac88775be67e5c",
      "title": "feat/activity",
      "updated_at": "2026-09-16T16:30:00Z",
      "actor": {
        "name": "maintainer",
        "login": "maintainer",
        "avatar_url": "https://avatars.githubusercontent.com/u/9919?s=40",
        "is_bot": false,
        "contributor_id": "gh:maintainer"
      },
      "subject": {
        "type": "ref",
        "id": "refs/heads/feat/activity",
        "parent": null
      },
      "since": "2026-09-16T16:30:00Z",
      "until": "2026-09-16T16:30:00Z",
      "open": false,
      "counts": {
        "pushes": 1
      },
      "members": [
        {
          "type": "commit",
          "id": "b34ca8dfb4eb2b615331dd9e4fac88775be67e5c",
          "parent": null
        }
      ],
      "members_truncated": false,
      "detail": {
        "pull_number": 42,
        "pull_title": "Add activity dashboard"
      }
    },
    {
      "type": "event",
      "id": "release/RE_kwDOdemo0002/release@2026-09-16T15:00:00Z",
      "href": "https://github.com/octo/demo/releases/tag/v1.2.0",
      "title": "Demo 1.2.0",
      "updated_at": "2026-09-16T15:00:00Z",
      "actor": {
        "name": "maintainer",
        "login": "maintainer",
        "avatar_url": "https://avatars.githubusercontent.com/u/9919?s=40",
        "is_bot": false,
        "contributor_id": "gh:maintainer"
      },
      "kind": "release",
      "subject": {
        "type": "release",
        "id": "RE_kwDOdemo0002",
        "parent": null
      },
      "tier": 1,
      "verb": "published release",
      "detail": {
        "release_id": "RE_kwDOdemo0002",
        "tag_name": "v1.2.0",
        "is_prerelease": false,
        "has_notes": true,
        "url": "https://github.com/octo/demo/releases/tag/v1.2.0"
      },
      "associated_count": 1,
      "associated": [
        {
          "type": "event",
          "id": "ref/refs/tags/v1.2.0/tag-created@2026-09-16T15:00:00Z",
          "href": "/view/",
          "title": "v1.2.0",
          "updated_at": "2026-09-16T15:00:00Z",
          "actor": {
            "name": "maintainer",
            "login": "maintainer",
            "avatar_url": "https://avatars.githubusercontent.com/u/9919?s=40",
            "is_bot": false,
            "contributor_id": "gh:maintainer"
          },
          "kind": "tag-created",
          "subject": {
            "type": "ref",
            "id": "refs/tags/v1.2.0",
            "parent": null
          },
          "tier": 2,
          "verb": "tagged",
          "detail": {
            "ref": "refs/tags/v1.2.0",
            "tag_name": "v1.2.0",
            "event_id": "ev-9101"
          },
          "associated_count": 0,
          "associated_truncated": false
        }
      ],
      "associated_truncated": false
    },
    {
      "type": "event",
      "id": "issue/101/issue-opened@2026-09-16T14:00:00Z",
      "href": "/issue/101",
      "title": "Investigate cache latency",
      "updated_at": "2026-09-16T14:00:00Z",
      "actor": {
        "name": "octocat",
        "login": "octocat",
        "avatar_url": "https://avatars.githubusercontent.com/u/583231?s=40",
        "is_bot": false,
        "contributor_id": "gh:octocat"
      },
      "kind": "issue-opened",
      "subject": {
        "type": "issue",
        "id": "101",
        "parent": null
      },
      "tier": 1,
      "verb": "opened issue",
      "detail": {
        "number": 101,
        "action": "opened",
        "url": "https://github.com/octo/demo/issues/101"
      },
      "associated_count": 0,
      "associated_truncated": false
    },
    {
      "type": "event",
      "id": "pull-request/41/merged@2026-09-16T12:00:00Z",
      "href": "/pull/41",
      "title": "Add search index",
      "updated_at": "2026-09-16T12:00:00Z",
      "actor": {
        "name": "The Octocat",
        "login": "octocat",
        "avatar_url": "https://avatars.githubusercontent.com/u/583231?s=40",
        "is_bot": false,
        "contributor_id": "gh:octocat"
      },
      "kind": "merged",
      "subject": {
        "type": "pull-request",
        "id": "41",
        "parent": null
      },
      "tier": 1,
      "verb": "merged",
      "detail": {
        "number": 41,
        "base_ref": "main",
        "head_ref": "feat/search",
        "comments_count": 0,
        "merge_commit": {
          "type": "commit",
          "id": "b34ca8dfb4eb2b615331dd9e4fac88775be67e5c"
        },
        "merge_commit_short": "b34ca8d"
      },
      "associated_count": 1,
      "associated": [
        {
          "type": "event",
          "id": "commit/b34ca8dfb4eb2b615331dd9e4fac88775be67e5c/commit@2026-09-16T12:00:00Z",
          "href": "/commit/b34ca8dfb4eb2b615331dd9e4fac88775be67e5c",
          "title": "Add search index (#41)",
          "updated_at": "2026-09-16T12:00:00Z",
          "actor": {
            "name": "The Octocat",
            "login": "octocat",
            "avatar_url": "https://avatars.githubusercontent.com/u/583231?s=40",
            "is_bot": false,
            "contributor_id": "gh:octocat"
          },
          "kind": "commit",
          "subject": {
            "type": "commit",
            "id": "b34ca8dfb4eb2b615331dd9e4fac88775be67e5c",
            "parent": null
          },
          "tier": 2,
          "verb": "committed",
          "detail": {
            "short_id": "b34ca8d",
            "authored_at": "2026-09-16T12:00:00Z",
            "is_merge": false
          },
          "associated_count": 0,
          "associated_truncated": false
        }
      ],
      "associated_truncated": false
    },
    {
      "type": "event",
      "id": "pull-request/42/opened@2026-09-15T10:00:00Z",
      "href": "/pull/42",
      "title": "Add activity dashboard",
      "updated_at": "2026-09-15T10:00:00Z",
      "actor": {
        "name": "The Octocat",
        "login": "octocat",
        "avatar_url": "https://avatars.githubusercontent.com/u/583231?s=40",
        "is_bot": false,
        "contributor_id": "gh:octocat"
      },
      "kind": "opened",
      "subject": {
        "type": "pull-request",
        "id": "42",
        "parent": null
      },
      "tier": 1,
      "verb": "opened",
      "detail": {
        "number": 42,
        "base_ref": "main",
        "head_ref": "feat/activity",
        "draft": false,
        "comments_count": 0
      },
      "associated_count": 1,
      "associated": [
        {
          "type": "event",
          "id": "ref/refs/heads/feat/activity/branch-created@2026-09-15T10:00:00Z",
          "href": "/commit/b34ca8dfb4eb2b615331dd9e4fac88775be67e5c",
          "title": "feat/activity",
          "updated_at": "2026-09-15T10:00:00Z",
          "actor": {
            "name": "octocat",
            "login": "octocat",
            "avatar_url": "https://avatars.githubusercontent.com/u/583231?s=40",
            "is_bot": false,
            "contributor_id": "gh:octocat"
          },
          "kind": "branch-created",
          "subject": {
            "type": "ref",
            "id": "refs/heads/feat/activity",
            "parent": null
          },
          "tier": 3,
          "verb": "created branch",
          "detail": {
            "ref": "refs/heads/feat/activity",
            "branch": "feat/activity",
            "after": "b34ca8dfb4eb2b615331dd9e4fac88775be67e5c",
            "activity_id": 8101
          },
          "associated_count": 0,
          "associated_truncated": false
        }
      ],
      "associated_truncated": false
    },
    {
      "type": "event",
      "id": "pull-request/41/opened@2026-09-15T08:00:00Z",
      "href": "/pull/41",
      "title": "Add search index",
      "updated_at": "2026-09-15T08:00:00Z",
      "actor": {
        "name": "The Octocat",
        "login": "octocat",
        "avatar_url": "https://avatars.githubusercontent.com/u/583231?s=40",
        "is_bot": false,
        "contributor_id": "gh:octocat"
      },
      "kind": "opened",
      "subject": {
        "type": "pull-request",
        "id": "41",
        "parent": null
      },
      "tier": 1,
      "verb": "opened",
      "detail": {
        "number": 41,
        "base_ref": "main",
        "head_ref": "feat/search",
        "draft": false,
        "comments_count": 0
      },
      "associated_count": 0,
      "associated_truncated": false
    },
    {
      "type": "event",
      "id": "commit/7e3456697e3357876af173958d5c85f140aef1e2/commit@2026-09-14T10:00:00Z",
      "href": "/commit/7e3456697e3357876af173958d5c85f140aef1e2",
      "title": "Initial import",
      "updated_at": "2026-09-14T10:00:00Z",
      "actor": {
        "name": "The Octocat",
        "login": "octocat",
        "avatar_url": "https://avatars.githubusercontent.com/u/583231?s=40",
        "is_bot": false,
        "contributor_id": "gh:octocat"
      },
      "kind": "commit",
      "subject": {
        "type": "commit",
        "id": "7e3456697e3357876af173958d5c85f140aef1e2",
        "parent": null
      },
      "tier": 2,
      "verb": "committed",
      "detail": {
        "short_id": "7e34566",
        "authored_at": "2026-09-14T10:00:00Z",
        "is_merge": false
      },
      "associated_count": 0,
      "associated_truncated": false
    },
    {
      "type": "event",
      "id": "release/RE_kwDOdemo0001/release@2026-08-20T10:30:00Z",
      "href": "https://github.com/octo/demo/releases/tag/v1.1.0",
      "title": "Demo 1.1.0",
      "updated_at": "2026-08-20T10:30:00Z",
      "actor": {
        "name": "maintainer",
        "login": "maintainer",
        "avatar_url": "https://avatars.githubusercontent.com/u/9919?s=40",
        "is_bot": false,
        "contributor_id": "gh:maintainer"
      },
      "kind": "release",
      "subject": {
        "type": "release",
        "id": "RE_kwDOdemo0001",
        "parent": null
      },
      "tier": 1,
      "verb": "published release",
      "detail": {
        "release_id": "RE_kwDOdemo0001",
        "tag_name": "v1.1.0",
        "is_prerelease": false,
        "has_notes": true,
        "url": "https://github.com/octo/demo/releases/tag/v1.1.0"
      },
      "associated_count": 0,
      "associated_truncated": false
    }
  ],
  "next_after": null,
  "complete": false,
  "truncated": false,
  "generation": "bbe35fec41616357",
  "is_repo": true,
  "window": "30d",
  "scope": "default",
  "grouped": true,
  "anchored_now": 1789689600,
  "sources": [
    {
      "id": "commits",
      "state": "ready",
      "covers_since": null,
      "reason": null
    },
    {
      "id": "refs",
      "state": "ready",
      "covers_since": null,
      "reason": null
    },
    {
      "id": "pull-requests",
      "state": "ready",
      "covers_since": null,
      "reason": null
    },
    {
      "id": "issues",
      "state": "pending",
      "covers_since": null,
      "reason": "not_cached"
    },
    {
      "id": "github-activity",
      "state": "ready",
      "covers_since": "2026-09-16T12:00:00Z",
      "reason": null
    }
  ],
  "counts_by_kind": {
    "comment": 1,
    "commit": 1,
    "issue-opened": 1,
    "merged": 1,
    "opened": 2,
    "push": 1,
    "release": 2
  },
  "raw_counts_by_kind": {
    "branch-created": 1,
    "comment": 1,
    "commit": 2,
    "issue-opened": 1,
    "merged": 1,
    "opened": 2,
    "push": 1,
    "release": 2,
    "tag-created": 1
  },
  "bucket": null
}
? 0
```

```console
$ metab api '/api/updates/item?type=event&id=pull-request/41/merged@2026-09-16T12:00:00Z&window=30d&scope=default&now=1789689600' -C checkout --cache-dir home --config-dir config
api: /api/updates/item?type=event&id=pull-request/41/merged@2026-09-16T12:00:00Z&window=30d&scope=default&now=1789689600
status: 200
{
  "is_repo": true,
  "generation": "1d7b73f81ecaaaa0",
  "item": {
    "type": "event",
    "id": "pull-request/41/merged@2026-09-16T12:00:00Z",
    "href": "/pull/41",
    "title": "Add search index",
    "updated_at": "2026-09-16T12:00:00Z",
    "actor": {
      "name": "The Octocat",
      "login": "octocat",
      "avatar_url": "https://avatars.githubusercontent.com/u/583231?s=40",
      "is_bot": false,
      "contributor_id": "gh:octocat"
    },
    "kind": "merged",
    "subject": {
      "type": "pull-request",
      "id": "41",
      "parent": null
    },
    "tier": 1,
    "verb": "merged",
    "detail": {
      "number": 41,
      "base_ref": "main",
      "head_ref": "feat/search",
      "comments_count": 0,
      "merge_commit": {
        "type": "commit",
        "id": "b34ca8dfb4eb2b615331dd9e4fac88775be67e5c"
      },
      "merge_commit_short": "b34ca8d"
    },
    "associated_count": 1,
    "associated": [
      {
        "type": "event",
        "id": "commit/b34ca8dfb4eb2b615331dd9e4fac88775be67e5c/commit@2026-09-16T12:00:00Z",
        "href": "/commit/b34ca8dfb4eb2b615331dd9e4fac88775be67e5c",
        "title": "Add search index (#41)",
        "updated_at": "2026-09-16T12:00:00Z",
        "actor": {
          "name": "The Octocat",
          "login": "octocat",
          "avatar_url": "https://avatars.githubusercontent.com/u/583231?s=40",
          "is_bot": false,
          "contributor_id": "gh:octocat"
        },
        "kind": "commit",
        "subject": {
          "type": "commit",
          "id": "b34ca8dfb4eb2b615331dd9e4fac88775be67e5c",
          "parent": null
        },
        "tier": 2,
        "verb": "committed",
        "detail": {
          "short_id": "b34ca8d",
          "authored_at": "2026-09-16T12:00:00Z",
          "is_merge": false
        },
        "associated_count": 0,
        "associated_truncated": false
      }
    ],
    "associated_truncated": false
  },
  "member_summaries": [],
  "associated_events": [
    {
      "type": "event",
      "id": "commit/b34ca8dfb4eb2b615331dd9e4fac88775be67e5c/commit@2026-09-16T12:00:00Z",
      "href": "/commit/b34ca8dfb4eb2b615331dd9e4fac88775be67e5c",
      "title": "Add search index (#41)",
      "updated_at": "2026-09-16T12:00:00Z",
      "actor": {
        "name": "The Octocat",
        "login": "octocat",
        "avatar_url": "https://avatars.githubusercontent.com/u/583231?s=40",
        "is_bot": false,
        "contributor_id": "gh:octocat"
      },
      "kind": "commit",
      "subject": {
        "type": "commit",
        "id": "b34ca8dfb4eb2b615331dd9e4fac88775be67e5c",
        "parent": null
      },
      "tier": 2,
      "verb": "committed",
      "detail": {
        "short_id": "b34ca8d",
        "authored_at": "2026-09-16T12:00:00Z",
        "is_merge": false
      },
      "associated_count": 0,
      "associated_truncated": false
    }
  ]
}
? 0
```

```console
$ metab api '/api/updates?window=30d&scope=default&grouped=0&sync=1&now=1789689600' -C checkout --cache-dir home --config-dir config
api: /api/updates?window=30d&scope=default&grouped=0&sync=1&now=1789689600
status: 200
{
  "rows": [
    {
      "type": "update",
      "id": "pull-request/42@2026-09-16T17:00:00Z",
      "href": "/pull/42",
      "title": "Add activity dashboard",
      "updated_at": "2026-09-16T17:00:00Z",
      "actor": {
        "name": "maintainer",
        "login": "maintainer",
        "avatar_url": "https://avatars.githubusercontent.com/u/9919?s=40",
        "is_bot": false,
        "contributor_id": "gh:maintainer"
      },
      "subject": {
        "type": "pull-request",
        "id": "42",
        "parent": null
      },
      "since": "2026-09-16T17:00:00Z",
      "until": "2026-09-16T17:00:00Z",
      "open": false,
      "counts": {
        "comments": 1
      },
      "members": [
        {
          "type": "event",
          "id": "comment/7001",
          "parent": null
        }
      ],
      "members_truncated": false
    },
    {
      "type": "update",
      "id": "ref/refs/heads/feat/activity@2026-09-16T16:30:00Z",
      "href": "/commit/b34ca8dfb4eb2b615331dd9e4fac88775be67e5c",
      "title": "feat/activity",
      "updated_at": "2026-09-16T16:30:00Z",
      "actor": {
        "name": "maintainer",
        "login": "maintainer",
        "avatar_url": "https://avatars.githubusercontent.com/u/9919?s=40",
        "is_bot": false,
        "contributor_id": "gh:maintainer"
      },
      "subject": {
        "type": "ref",
        "id": "refs/heads/feat/activity",
        "parent": null
      },
      "since": "2026-09-16T16:30:00Z",
      "until": "2026-09-16T16:30:00Z",
      "open": false,
      "counts": {
        "pushes": 1
      },
      "members": [
        {
          "type": "commit",
          "id": "b34ca8dfb4eb2b615331dd9e4fac88775be67e5c",
          "parent": null
        }
      ],
      "members_truncated": false,
      "detail": {
        "pull_number": 42,
        "pull_title": "Add activity dashboard"
      }
    },
    {
      "type": "event",
      "id": "release/RE_kwDOdemo0002/release@2026-09-16T15:00:00Z",
      "href": "https://github.com/octo/demo/releases/tag/v1.2.0",
      "title": "Demo 1.2.0",
      "updated_at": "2026-09-16T15:00:00Z",
      "actor": {
        "name": "maintainer",
        "login": "maintainer",
        "avatar_url": "https://avatars.githubusercontent.com/u/9919?s=40",
        "is_bot": false,
        "contributor_id": "gh:maintainer"
      },
      "kind": "release",
      "subject": {
        "type": "release",
        "id": "RE_kwDOdemo0002",
        "parent": null
      },
      "tier": 1,
      "verb": "published release",
      "detail": {
        "release_id": "RE_kwDOdemo0002",
        "tag_name": "v1.2.0",
        "is_prerelease": false,
        "has_notes": true,
        "url": "https://github.com/octo/demo/releases/tag/v1.2.0"
      },
      "associated_count": 0,
      "associated_truncated": false
    },
    {
      "type": "event",
      "id": "ref/refs/tags/v1.2.0/tag-created@2026-09-16T15:00:00Z",
      "href": "/view/",
      "title": "v1.2.0",
      "updated_at": "2026-09-16T15:00:00Z",
      "actor": {
        "name": "maintainer",
        "login": "maintainer",
        "avatar_url": "https://avatars.githubusercontent.com/u/9919?s=40",
        "is_bot": false,
        "contributor_id": "gh:maintainer"
      },
      "kind": "tag-created",
      "subject": {
        "type": "ref",
        "id": "refs/tags/v1.2.0",
        "parent": null
      },
      "tier": 2,
      "verb": "tagged",
      "detail": {
        "ref": "refs/tags/v1.2.0",
        "tag_name": "v1.2.0",
        "event_id": "ev-9101",
        "parent_event": {
          "type": "event",
          "id": "release/RE_kwDOdemo0002/release@2026-09-16T15:00:00Z",
          "kind": "release",
          "title": "Demo 1.2.0",
          "href": "https://github.com/octo/demo/releases/tag/v1.2.0"
        }
      },
      "associated_count": 0,
      "associated_truncated": false
    },
    {
      "type": "event",
      "id": "issue/101/issue-opened@2026-09-16T14:00:00Z",
      "href": "/issue/101",
      "title": "Investigate cache latency",
      "updated_at": "2026-09-16T14:00:00Z",
      "actor": {
        "name": "octocat",
        "login": "octocat",
        "avatar_url": "https://avatars.githubusercontent.com/u/583231?s=40",
        "is_bot": false,
        "contributor_id": "gh:octocat"
      },
      "kind": "issue-opened",
      "subject": {
        "type": "issue",
        "id": "101",
        "parent": null
      },
      "tier": 1,
      "verb": "opened issue",
      "detail": {
        "number": 101,
        "action": "opened",
        "url": "https://github.com/octo/demo/issues/101"
      },
      "associated_count": 0,
      "associated_truncated": false
    },
    {
      "type": "event",
      "id": "pull-request/41/merged@2026-09-16T12:00:00Z",
      "href": "/pull/41",
      "title": "Add search index",
      "updated_at": "2026-09-16T12:00:00Z",
      "actor": {
        "name": "The Octocat",
        "login": "octocat",
        "avatar_url": "https://avatars.githubusercontent.com/u/583231?s=40",
        "is_bot": false,
        "contributor_id": "gh:octocat"
      },
      "kind": "merged",
      "subject": {
        "type": "pull-request",
        "id": "41",
        "parent": null
      },
      "tier": 1,
      "verb": "merged",
      "detail": {
        "number": 41,
        "base_ref": "main",
        "head_ref": "feat/search",
        "comments_count": 0,
        "merge_commit": {
          "type": "commit",
          "id": "b34ca8dfb4eb2b615331dd9e4fac88775be67e5c"
        },
        "merge_commit_short": "b34ca8d"
      },
      "associated_count": 0,
      "associated_truncated": false
    },
    {
      "type": "event",
      "id": "commit/b34ca8dfb4eb2b615331dd9e4fac88775be67e5c/commit@2026-09-16T12:00:00Z",
      "href": "/commit/b34ca8dfb4eb2b615331dd9e4fac88775be67e5c",
      "title": "Add search index (#41)",
      "updated_at": "2026-09-16T12:00:00Z",
      "actor": {
        "name": "The Octocat",
        "login": "octocat",
        "avatar_url": "https://avatars.githubusercontent.com/u/583231?s=40",
        "is_bot": false,
        "contributor_id": "gh:octocat"
      },
      "kind": "commit",
      "subject": {
        "type": "commit",
        "id": "b34ca8dfb4eb2b615331dd9e4fac88775be67e5c",
        "parent": null
      },
      "tier": 2,
      "verb": "committed",
      "detail": {
        "short_id": "b34ca8d",
        "authored_at": "2026-09-16T12:00:00Z",
        "is_merge": false,
        "parent_event": {
          "type": "event",
          "id": "pull-request/41/merged@2026-09-16T12:00:00Z",
          "kind": "merged",
          "title": "Add search index",
          "href": "/pull/41"
        }
      },
      "associated_count": 0,
      "associated_truncated": false
    },
    {
      "type": "event",
      "id": "ref/refs/heads/feat/activity/branch-created@2026-09-15T10:00:00Z",
      "href": "/commit/b34ca8dfb4eb2b615331dd9e4fac88775be67e5c",
      "title": "feat/activity",
      "updated_at": "2026-09-15T10:00:00Z",
      "actor": {
        "name": "octocat",
        "login": "octocat",
        "avatar_url": "https://avatars.githubusercontent.com/u/583231?s=40",
        "is_bot": false,
        "contributor_id": "gh:octocat"
      },
      "kind": "branch-created",
      "subject": {
        "type": "ref",
        "id": "refs/heads/feat/activity",
        "parent": null
      },
      "tier": 3,
      "verb": "created branch",
      "detail": {
        "ref": "refs/heads/feat/activity",
        "branch": "feat/activity",
        "after": "b34ca8dfb4eb2b615331dd9e4fac88775be67e5c",
        "activity_id": 8101,
        "parent_event": {
          "type": "event",
          "id": "pull-request/42/opened@2026-09-15T10:00:00Z",
          "kind": "opened",
          "title": "Add activity dashboard",
          "href": "/pull/42"
        }
      },
      "associated_count": 0,
      "associated_truncated": false
    },
    {
      "type": "event",
      "id": "pull-request/42/opened@2026-09-15T10:00:00Z",
      "href": "/pull/42",
      "title": "Add activity dashboard",
      "updated_at": "2026-09-15T10:00:00Z",
      "actor": {
        "name": "The Octocat",
        "login": "octocat",
        "avatar_url": "https://avatars.githubusercontent.com/u/583231?s=40",
        "is_bot": false,
        "contributor_id": "gh:octocat"
      },
      "kind": "opened",
      "subject": {
        "type": "pull-request",
        "id": "42",
        "parent": null
      },
      "tier": 1,
      "verb": "opened",
      "detail": {
        "number": 42,
        "base_ref": "main",
        "head_ref": "feat/activity",
        "draft": false,
        "comments_count": 0
      },
      "associated_count": 0,
      "associated_truncated": false
    },
    {
      "type": "event",
      "id": "pull-request/41/opened@2026-09-15T08:00:00Z",
      "href": "/pull/41",
      "title": "Add search index",
      "updated_at": "2026-09-15T08:00:00Z",
      "actor": {
        "name": "The Octocat",
        "login": "octocat",
        "avatar_url": "https://avatars.githubusercontent.com/u/583231?s=40",
        "is_bot": false,
        "contributor_id": "gh:octocat"
      },
      "kind": "opened",
      "subject": {
        "type": "pull-request",
        "id": "41",
        "parent": null
      },
      "tier": 1,
      "verb": "opened",
      "detail": {
        "number": 41,
        "base_ref": "main",
        "head_ref": "feat/search",
        "draft": false,
        "comments_count": 0
      },
      "associated_count": 0,
      "associated_truncated": false
    },
    {
      "type": "event",
      "id": "commit/7e3456697e3357876af173958d5c85f140aef1e2/commit@2026-09-14T10:00:00Z",
      "href": "/commit/7e3456697e3357876af173958d5c85f140aef1e2",
      "title": "Initial import",
      "updated_at": "2026-09-14T10:00:00Z",
      "actor": {
        "name": "The Octocat",
        "login": "octocat",
        "avatar_url": "https://avatars.githubusercontent.com/u/583231?s=40",
        "is_bot": false,
        "contributor_id": "gh:octocat"
      },
      "kind": "commit",
      "subject": {
        "type": "commit",
        "id": "7e3456697e3357876af173958d5c85f140aef1e2",
        "parent": null
      },
      "tier": 2,
      "verb": "committed",
      "detail": {
        "short_id": "7e34566",
        "authored_at": "2026-09-14T10:00:00Z",
        "is_merge": false
      },
      "associated_count": 0,
      "associated_truncated": false
    },
    {
      "type": "event",
      "id": "release/RE_kwDOdemo0001/release@2026-08-20T10:30:00Z",
      "href": "https://github.com/octo/demo/releases/tag/v1.1.0",
      "title": "Demo 1.1.0",
      "updated_at": "2026-08-20T10:30:00Z",
      "actor": {
        "name": "maintainer",
        "login": "maintainer",
        "avatar_url": "https://avatars.githubusercontent.com/u/9919?s=40",
        "is_bot": false,
        "contributor_id": "gh:maintainer"
      },
      "kind": "release",
      "subject": {
        "type": "release",
        "id": "RE_kwDOdemo0001",
        "parent": null
      },
      "tier": 1,
      "verb": "published release",
      "detail": {
        "release_id": "RE_kwDOdemo0001",
        "tag_name": "v1.1.0",
        "is_prerelease": false,
        "has_notes": true,
        "url": "https://github.com/octo/demo/releases/tag/v1.1.0"
      },
      "associated_count": 0,
      "associated_truncated": false
    }
  ],
  "next_after": null,
  "complete": false,
  "truncated": false,
  "generation": "038e0434387f6dee",
  "is_repo": true,
  "window": "30d",
  "scope": "default",
  "grouped": false,
  "anchored_now": 1789689600,
  "sources": [
    {
      "id": "commits",
      "state": "ready",
      "covers_since": null,
      "reason": null
    },
    {
      "id": "refs",
      "state": "ready",
      "covers_since": null,
      "reason": null
    },
    {
      "id": "pull-requests",
      "state": "ready",
      "covers_since": null,
      "reason": null
    },
    {
      "id": "issues",
      "state": "pending",
      "covers_since": null,
      "reason": "not_cached"
    },
    {
      "id": "github-activity",
      "state": "ready",
      "covers_since": "2026-09-16T12:00:00Z",
      "reason": null
    }
  ],
  "counts_by_kind": {
    "branch-created": 1,
    "comment": 1,
    "commit": 2,
    "issue-opened": 1,
    "merged": 1,
    "opened": 2,
    "push": 1,
    "release": 2,
    "tag-created": 1
  },
  "raw_counts_by_kind": {
    "branch-created": 1,
    "comment": 1,
    "commit": 2,
    "issue-opened": 1,
    "merged": 1,
    "opened": 2,
    "push": 1,
    "release": 2,
    "tag-created": 1
  },
  "bucket": null
}
? 0
```

## Test: cache-clear removes cached activity rows and returns GET to `absent`

```console
$ metab api /api/plugin/github/cache-clear -C checkout --cache-dir home --config-dir config --data empty.json
api: /api/plugin/github/cache-clear
status: 200
{
  "cleared": 1,
  "source": "https://github.com/octo/demo"
}
? 0
```

```console
$ metab api /api/plugin/github/activity -C checkout --cache-dir home --config-dir config
api: /api/plugin/github/activity
status: 200
{
  "state": "absent",
  "reason": "not_cached",
  "freshness": "absent",
  "source": "https://github.com/octo/demo",
  "reader": null,
  "window": "30d",
  "fetched_at": null,
  "fresh_for_s": 0.0,
  "revision": null,
  "refreshing": false,
  "hold": null,
  "last_refresh": null,
  "covers_since": {
    "activity": null,
    "events": null
  },
  "activity_items": [],
  "event_items": [],
  "releases": [],
  "releases_total": null,
  "pull_velocity": {
    "available": false,
    "opened": 0,
    "merged": 0,
    "closed": 0,
    "open_total": 0,
    "open_ready": 0,
    "open_failing": 0,
    "limited": false
  },
  "issue_velocity": {
    "available": false,
    "has_issues_enabled": true,
    "open_total": null,
    "opened": 0,
    "closed": 0,
    "bounded": true,
    "covers_since": null
  },
  "branch_pulls": {},
  "commit_groups": {
    "available": false,
    "pulls": [],
    "stacks": [],
    "stacks_available": false,
    "truncated": false
  }
}
? 0
```
