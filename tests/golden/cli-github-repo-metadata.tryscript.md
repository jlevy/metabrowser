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
  GIT_AUTHOR_NAME='Alice' GIT_AUTHOR_EMAIL='alice@example.com' GIT_COMMITTER_NAME='Alice' GIT_COMMITTER_EMAIL='alice@example.com' GIT_AUTHOR_DATE='2026-09-16T18:00:00Z' GIT_COMMITTER_DATE='2026-09-16T18:00:00Z' git -C checkout commit -q -m 'initial commit' &&
  git -C checkout remote add origin https://github.com/octo/demo.git &&
  printf '{}\n' > empty.json &&
  uv --config-file "$TRYSCRIPT_TEST_DIR/../../uv.toml" run --frozen --no-sync
  --project "$TRYSCRIPT_TEST_DIR/../.." python "$TRYSCRIPT_TEST_DIR/../github_pull_fixture.py" . --repo-metadata-fake-gh &&
  uv --config-file "$TRYSCRIPT_TEST_DIR/../../uv.toml" run --frozen --no-sync
  --project "$TRYSCRIPT_TEST_DIR/../.." python "$TRYSCRIPT_TEST_DIR/../github_pull_fixture.py" . --repo-metadata-rate-limited-gh
---
# Golden tests: GitHub repository standing and releases

`GET /api/plugin/github/repo-metadata` answers repository standing and recent releases
from disk alone with no network or `gh` calls.
`POST /api/plugin/github/repo-metadata-refresh` starts a single-flight 1-point GraphQL
(`RepoPulseMeta`) job and settles the cache row in `catalog.sqlite3` (`repo_metadata`).

`tests/fixtures/github-pull/no-gh` sits first on `PATH`, so every bare `metab` command
below fails immediately if it attempts to invoke `gh`. Only the explicit refresh call
prepends `$PWD/fake-gh-bin` (installed by
`github_pull_fixture.py --repo-metadata-fake-gh`) to replay the synthetic `octo/demo`
GraphQL response.
The last refresh prepends `$PWD/limited/fake-gh-bin` instead (installed
by `--repo-metadata-rate-limited-gh`), whose GraphQL answer is GitHub’s rate limit with
a reset pinned far ahead.

## Test: non-GitHub folder returns `not_github` on GET and 409 on POST

```console
$ metab api /api/plugin/github/repo-metadata -C plainroot --cache-dir home --config-dir config
api: /api/plugin/github/repo-metadata
status: 200
{
  "state": "not_github",
  "reason": "not_github",
  "freshness": "absent",
  "source": null,
  "reader": null,
  "fetched_at": null,
  "fresh_for_s": 0.0,
  "revision": null,
  "refreshing": false,
  "hold": null,
  "last_refresh": null,
  "repository": null,
  "releases": [],
  "releases_total": null
}
? 0
```

```console
$ metab api /api/plugin/github/repo-metadata-refresh -C plainroot --cache-dir home --config-dir config --data empty.json
api: /api/plugin/github/repo-metadata-refresh
status: 409
{
  "error": "this server serves no GitHub repository",
  "code": "not_github"
}
Error: /api/plugin/github/repo-metadata-refresh returned HTTP 409
? 1
```

## Test: offline GET before any refresh answers `absent` without calling `gh`

```console
$ metab api /api/plugin/github/repo-metadata -C checkout --cache-dir home --config-dir config
api: /api/plugin/github/repo-metadata
status: 200
{
  "state": "absent",
  "reason": "not_cached",
  "freshness": "absent",
  "source": "https://github.com/octo/demo",
  "reader": null,
  "fetched_at": null,
  "fresh_for_s": 0.0,
  "revision": null,
  "refreshing": false,
  "hold": null,
  "last_refresh": null,
  "repository": null,
  "releases": [],
  "releases_total": null
}
? 0
```

## Test: POST refresh fetches 1-point GraphQL standing and recent releases

```console
$ PATH=$PWD/fake-gh-bin:$PATH FAKE_GH_SCENARIO=$PWD/fake-gh-scenario.json FAKE_GH_STATE=$PWD/fake-gh-state.json FAKE_GH_LOG=$PWD/fake-gh-log.jsonl metab api /api/plugin/github/repo-metadata-refresh -C checkout --cache-dir home --config-dir config --data empty.json
api: /api/plugin/github/repo-metadata-refresh
status: 202
{
  "refresh": "started",
  "repo_metadata": {
    "state": "absent",
    "reason": "not_cached",
    "freshness": "absent",
    "source": "https://github.com/octo/demo",
    "reader": null,
    "fetched_at": null,
    "fresh_for_s": 0.0,
    "revision": null,
    "refreshing": true,
    "hold": null,
    "last_refresh": null,
    "repository": null,
    "releases": [],
    "releases_total": null
  },
  "status_route": "/api/plugin/github/repo-metadata"
}
after: /api/plugin/github/repo-metadata
status: 200
{
  "state": "current",
  "reason": null,
  "freshness": "current",
  "source": "https://github.com/octo/demo",
  "reader": "gh:octo-reader",
  "fetched_at": "[TIMESTAMP]",
  "fresh_for_s": [FRESH_FOR],
  "revision": "5865e201ef851160386f9d803a55ade2cd0d69e419c461181871ac2598f52cbc",
  "refreshing": false,
  "hold": null,
  "last_refresh": {
    "outcome": "succeeded",
    "message": null,
    "reset_at": null,
    "at": "[TIMESTAMP]"
  },
  "repository": {
    "type": "repository",
    "id": "root",
    "href": "/view/",
    "title": "octo/demo",
    "updated_at": "2026-09-16T18:00:00Z",
    "actor": null,
    "url": "https://github.com/octo/demo",
    "standing": {
      "stars": 42,
      "forks": 7,
      "watchers": 12,
      "visibility": "public",
      "is_private": false,
      "is_archived": false,
      "is_template": false,
      "is_fork": false,
      "has_issues_enabled": true,
      "parent": null,
      "description": "A small demonstration repository.",
      "homepage_url": "https://example.com/demo",
      "license": {
        "spdx_id": "MIT",
        "name": "MIT License"
      },
      "topics": [
        "git",
        "python"
      ],
      "issue_types": [
        {
          "name": "Bug",
          "color": "red",
          "description": "A reported defect"
        },
        {
          "name": "Feature",
          "color": "blue",
          "description": "A new capability"
        },
        {
          "name": "Task",
          "color": "yellow",
          "description": "A scoped work item"
        }
      ],
      "milestones": [
        {
          "number": 1,
          "title": "v1.3",
          "state": "open",
          "due_on": "2026-11-01T00:00:00Z",
          "open_issues": 3,
          "closed_issues": 7
        }
      ],
      "milestones_total": 1,
      "open_issues": 5,
      "open_pull_requests": 2,
      "default_branch": "topic",
      "default_branch_head_oid": "c691256511d05858850bc7684ae062fea0d41132",
      "default_branch_ci_state": "success",
      "latest_release": {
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
        "notes_excerpt": "Bug fixes and polish.",
        "notes_blob_key": null
      },
      "releases_total": 2
    }
  },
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
      "notes_excerpt": "Bug fixes and polish.",
      "notes_blob_key": null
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
      "notes_blob_key": null
    }
  ],
  "releases_total": 2
}
? 0
```

## Test: offline GET reads cached standing and releases from disk

```console
$ metab api /api/plugin/github/repo-metadata -C checkout --cache-dir home --config-dir config
api: /api/plugin/github/repo-metadata
status: 200
{
  "state": "current",
  "reason": null,
  "freshness": "current",
  "source": "https://github.com/octo/demo",
  "reader": "gh:octo-reader",
  "fetched_at": "[TIMESTAMP]",
  "fresh_for_s": [FRESH_FOR],
  "revision": "5865e201ef851160386f9d803a55ade2cd0d69e419c461181871ac2598f52cbc",
  "refreshing": false,
  "hold": null,
  "last_refresh": {
    "outcome": "succeeded",
    "message": null,
    "reset_at": null,
    "at": "[TIMESTAMP]"
  },
  "repository": {
    "type": "repository",
    "id": "root",
    "href": "/view/",
    "title": "octo/demo",
    "updated_at": "2026-09-16T18:00:00Z",
    "actor": null,
    "url": "https://github.com/octo/demo",
    "standing": {
      "stars": 42,
      "forks": 7,
      "watchers": 12,
      "visibility": "public",
      "is_private": false,
      "is_archived": false,
      "is_template": false,
      "is_fork": false,
      "has_issues_enabled": true,
      "parent": null,
      "description": "A small demonstration repository.",
      "homepage_url": "https://example.com/demo",
      "license": {
        "spdx_id": "MIT",
        "name": "MIT License"
      },
      "topics": [
        "git",
        "python"
      ],
      "issue_types": [
        {
          "name": "Bug",
          "color": "red",
          "description": "A reported defect"
        },
        {
          "name": "Feature",
          "color": "blue",
          "description": "A new capability"
        },
        {
          "name": "Task",
          "color": "yellow",
          "description": "A scoped work item"
        }
      ],
      "milestones": [
        {
          "number": 1,
          "title": "v1.3",
          "state": "open",
          "due_on": "2026-11-01T00:00:00Z",
          "open_issues": 3,
          "closed_issues": 7
        }
      ],
      "milestones_total": 1,
      "open_issues": 5,
      "open_pull_requests": 2,
      "default_branch": "topic",
      "default_branch_head_oid": "c691256511d05858850bc7684ae062fea0d41132",
      "default_branch_ci_state": "success",
      "latest_release": {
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
        "notes_excerpt": "Bug fixes and polish.",
        "notes_blob_key": null
      },
      "releases_total": 2
    }
  },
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
      "notes_excerpt": "Bug fixes and polish.",
      "notes_blob_key": null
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
      "notes_blob_key": null
    }
  ],
  "releases_total": 2
}
? 0
```

## Test: POST refresh while fresh returns 200 `not_due` without calling `gh`

```console
$ metab api /api/plugin/github/repo-metadata-refresh -C checkout --cache-dir home --config-dir config --data empty.json
api: /api/plugin/github/repo-metadata-refresh
status: 200
{
  "refresh": "not_due",
  "repo_metadata": {
    "state": "current",
    "reason": null,
    "freshness": "current",
    "source": "https://github.com/octo/demo",
    "reader": "gh:octo-reader",
    "fetched_at": "[TIMESTAMP]",
    "fresh_for_s": [FRESH_FOR],
    "revision": "5865e201ef851160386f9d803a55ade2cd0d69e419c461181871ac2598f52cbc",
    "refreshing": false,
    "hold": null,
    "last_refresh": {
      "outcome": "succeeded",
      "message": null,
      "reset_at": null,
      "at": "[TIMESTAMP]"
    },
    "repository": {
      "type": "repository",
      "id": "root",
      "href": "/view/",
      "title": "octo/demo",
      "updated_at": "2026-09-16T18:00:00Z",
      "actor": null,
      "url": "https://github.com/octo/demo",
      "standing": {
        "stars": 42,
        "forks": 7,
        "watchers": 12,
        "visibility": "public",
        "is_private": false,
        "is_archived": false,
        "is_template": false,
        "is_fork": false,
        "has_issues_enabled": true,
        "parent": null,
        "description": "A small demonstration repository.",
        "homepage_url": "https://example.com/demo",
        "license": {
          "spdx_id": "MIT",
          "name": "MIT License"
        },
        "topics": [
          "git",
          "python"
        ],
        "issue_types": [
          {
            "name": "Bug",
            "color": "red",
            "description": "A reported defect"
          },
          {
            "name": "Feature",
            "color": "blue",
            "description": "A new capability"
          },
          {
            "name": "Task",
            "color": "yellow",
            "description": "A scoped work item"
          }
        ],
        "milestones": [
          {
            "number": 1,
            "title": "v1.3",
            "state": "open",
            "due_on": "2026-11-01T00:00:00Z",
            "open_issues": 3,
            "closed_issues": 7
          }
        ],
        "milestones_total": 1,
        "open_issues": 5,
        "open_pull_requests": 2,
        "default_branch": "topic",
        "default_branch_head_oid": "c691256511d05858850bc7684ae062fea0d41132",
        "default_branch_ci_state": "success",
        "latest_release": {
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
          "notes_excerpt": "Bug fixes and polish.",
          "notes_blob_key": null
        },
        "releases_total": 2
      }
    },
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
        "notes_excerpt": "Bug fixes and polish.",
        "notes_blob_key": null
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
        "notes_blob_key": null
      }
    ],
    "releases_total": 2
  },
  "status_route": "/api/plugin/github/repo-metadata"
}
? 0
```

## Test: cache-clear removes cached standing and returns GET to `absent`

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
$ metab api /api/plugin/github/repo-metadata -C checkout --cache-dir home --config-dir config
api: /api/plugin/github/repo-metadata
status: 200
{
  "state": "absent",
  "reason": "not_cached",
  "freshness": "absent",
  "source": "https://github.com/octo/demo",
  "reader": null,
  "fetched_at": null,
  "fresh_for_s": 0.0,
  "revision": null,
  "refreshing": false,
  "hold": null,
  "last_refresh": null,
  "repository": null,
  "releases": [],
  "releases_total": null
}
? 0
```

## Test: a rate limit holds the next automatic ask, and GET names the hold

GitHub answers the refresh job with its rate limit, so the job fails and nothing is
cached.
The envelope then names the hold that refuses the next automatic ask, rather than
leaving a reader to infer pending work from `absent`: the reason is `rate_limit` and
`retry_at` is the reset GitHub named.
The offline GET that follows calls no `gh` and names the same hold.

```console
$ PATH=$PWD/limited/fake-gh-bin:$PATH FAKE_GH_SCENARIO=$PWD/limited/fake-gh-scenario.json FAKE_GH_STATE=$PWD/limited/fake-gh-state.json metab api /api/plugin/github/repo-metadata-refresh -C checkout --cache-dir home --config-dir config --data empty.json
api: /api/plugin/github/repo-metadata-refresh
status: 202
{
  "refresh": "started",
  "repo_metadata": {
    "state": "absent",
    "reason": "not_cached",
    "freshness": "absent",
    "source": "https://github.com/octo/demo",
    "reader": null,
    "fetched_at": null,
    "fresh_for_s": 0.0,
    "revision": null,
    "refreshing": true,
    "hold": null,
    "last_refresh": null,
    "repository": null,
    "releases": [],
    "releases_total": null
  },
  "status_route": "/api/plugin/github/repo-metadata"
}
after: /api/plugin/github/repo-metadata
status: 200
{
  "state": "absent",
  "reason": "rate_limited",
  "freshness": "absent",
  "source": "https://github.com/octo/demo",
  "reader": null,
  "fetched_at": null,
  "fresh_for_s": [FRESH_FOR],
  "revision": null,
  "refreshing": false,
  "hold": {
    "reason": "rate_limit",
    "retry_at": "2100-01-01T00:00:00Z"
  },
  "last_refresh": {
    "outcome": "rate_limited",
    "message": "GitHub's API rate limit is exhausted until 2100-01-01T00:00:00Z",
    "reset_at": "2100-01-01T00:00:00Z",
    "at": "[TIMESTAMP]"
  },
  "repository": null,
  "releases": [],
  "releases_total": null
}
Error: the refresh ended with rate_limited
? 1
```

```console
$ metab api /api/plugin/github/repo-metadata -C checkout --cache-dir home --config-dir config
api: /api/plugin/github/repo-metadata
status: 200
{
  "state": "absent",
  "reason": "rate_limited",
  "freshness": "absent",
  "source": "https://github.com/octo/demo",
  "reader": null,
  "fetched_at": null,
  "fresh_for_s": [FRESH_FOR],
  "revision": null,
  "refreshing": false,
  "hold": {
    "reason": "rate_limit",
    "retry_at": "2100-01-01T00:00:00Z"
  },
  "last_refresh": {
    "outcome": "rate_limited",
    "message": "GitHub's API rate limit is exhausted until 2100-01-01T00:00:00Z",
    "reset_at": "2100-01-01T00:00:00Z",
    "at": "[TIMESTAMP]"
  },
  "repository": null,
  "releases": [],
  "releases_total": null
}
? 0
```
