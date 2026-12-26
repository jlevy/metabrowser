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
  git -C checkout tag v9.9.9-plain-tag &&
  git -C checkout remote add origin https://github.com/octo/demo.git &&
  printf '{}\n' > empty.json &&
  uv --config-file "$TRYSCRIPT_TEST_DIR/../../uv.toml" run --frozen --no-sync
  --project "$TRYSCRIPT_TEST_DIR/../.." python "$TRYSCRIPT_TEST_DIR/../github_pull_fixture.py" . --releases-fake-gh
---
# Golden tests: GitHub paginated releases and spilled release Markdown

`GET /api/plugin/github/releases` reads cached paginated GitHub releases from Tier 2
`ProviderBlobStore` and `repo_ops` (falling back cleanly to `repo_metadata`’s 10-release
preview when the full snapshot is absent, and never letting plain Git tags impersonate
GitHub releases) strictly offline with no `gh` calls.
`POST /api/plugin/github/releases-refresh` runs a single-flight conditional-ETag REST
pagination job and spills oversized release notes into the shared `release-notes` blob
store so `GET /api/plugin/github/release-markdown?id=<release_id>` renders notes for any
cached release, including releases beyond `RepoPulseMeta`’s 10-release preview.

`tests/fixtures/github-pull/no-gh` sits first on `PATH`, so every bare `metab` command
below fails immediately if it attempts to invoke `gh`. Only explicit refresh calls
prepend `$PWD/fake-gh-bin` (installed by `github_pull_fixture.py --releases-fake-gh`).

## Test: non-GitHub folder returns `not_github` on GET and 409 on POST

```console
$ metab api /api/plugin/github/releases -C plainroot --cache-dir home --config-dir config
api: /api/plugin/github/releases
status: 200
{
  "state": "not_github",
  "reason": "not_github",
  "freshness": "absent",
  "backing": "none",
  "source": null,
  "reader": null,
  "fetched_at": null,
  "fresh_for_s": 0.0,
  "revision": null,
  "generation": null,
  "refreshing": false,
  "hold": null,
  "last_refresh": null,
  "latest_release_id": null,
  "rows": [],
  "next_after": null,
  "complete": false,
  "truncated": false,
  "cached_count": 0,
  "total_count": null,
  "limit": 20
}
? 0
```

```console
$ metab api /api/plugin/github/releases-refresh -C plainroot --cache-dir home --config-dir config --data empty.json
api: /api/plugin/github/releases-refresh
status: 409
{
  "error": "this server serves no GitHub repository",
  "code": "not_github"
}
Error: /api/plugin/github/releases-refresh returned HTTP 409
? 1
```

## Test: offline GET before any refresh answers `absent` and never impersonates plain Git tags

```console
$ metab api /api/plugin/github/releases -C checkout --cache-dir home --config-dir config
api: /api/plugin/github/releases
status: 200
{
  "state": "absent",
  "reason": "not_cached",
  "freshness": "absent",
  "backing": "none",
  "source": "https://github.com/octo/demo",
  "reader": null,
  "fetched_at": null,
  "fresh_for_s": 0.0,
  "revision": null,
  "generation": null,
  "refreshing": false,
  "hold": null,
  "last_refresh": null,
  "latest_release_id": null,
  "rows": [],
  "next_after": null,
  "complete": false,
  "truncated": false,
  "cached_count": 0,
  "total_count": null,
  "limit": 20
}
? 0
```

## Test: offline GET falls back to `repo_metadata` 10-release preview with `complete: false`

```console
$ PATH=$PWD/fake-gh-bin:$PATH FAKE_GH_SCENARIO=$PWD/fake-gh-scenario.json FAKE_GH_STATE=$PWD/fake-gh-state.json FAKE_GH_LOG=$PWD/fake-gh-log.jsonl metab api /api/plugin/github/repo-metadata-refresh -C checkout --cache-dir home --config-dir config --data empty.json >/dev/null
? 0
```

```console
$ metab api '/api/plugin/github/releases?limit=2' -C checkout --cache-dir home --config-dir config
api: /api/plugin/github/releases?limit=2
status: 200
{
  "state": "stale",
  "reason": null,
  "freshness": "stale",
  "backing": "repo_metadata",
  "source": "https://github.com/octo/demo",
  "reader": "gh:octo-reader",
  "fetched_at": "[TIMESTAMP]",
  "fresh_for_s": 0.0,
  "revision": "8dbd26399ac38438691093fc7d8a73658b74a33dafe8d2d26a782de0d1822ec4",
  "generation": "8dbd26399ac38438",
  "refreshing": false,
  "hold": null,
  "last_refresh": null,
  "latest_release_id": "RE_kwDOrel0012",
  "rows": [
    {
      "type": "release",
      "id": "RE_kwDOrel0012",
      "href": "https://github.com/octo/demo/releases/tag/v1.12.0",
      "title": "Demo 1.12.0",
      "updated_at": "2026-09-16T12:00:00Z",
      "actor": {
        "name": "maintainer",
        "login": "maintainer",
        "avatar_url": "https://avatars.githubusercontent.com/u/9919?s=40",
        "is_bot": false,
        "contributor_id": "gh:maintainer"
      },
      "tag_name": "v1.12.0",
      "is_prerelease": false,
      "is_draft": false,
      "published_at": "2026-09-16T12:00:00Z",
      "url": "https://github.com/octo/demo/releases/tag/v1.12.0",
      "notes_excerpt": "## Highlights\n\n- Added paginated **releases** cache.",
      "notes_blob_key": null,
      "has_notes": true,
      "notes_spilled": false
    },
    {
      "type": "release",
      "id": "RE_kwDOrel0011",
      "href": "https://github.com/octo/demo/releases/tag/v1.11.0-rc.1",
      "title": "Demo 1.11.0-rc.1",
      "updated_at": "2026-09-15T12:00:00Z",
      "actor": {
        "name": "maintainer",
        "login": "maintainer",
        "avatar_url": "https://avatars.githubusercontent.com/u/9919?s=40",
        "is_bot": false,
        "contributor_id": "gh:maintainer"
      },
      "tag_name": "v1.11.0-rc.1",
      "is_prerelease": true,
      "is_draft": false,
      "published_at": "2026-09-15T12:00:00Z",
      "url": "https://github.com/octo/demo/releases/tag/v1.11.0-rc.1",
      "notes_excerpt": "Release notes for v1.11.0-rc.1.",
      "notes_blob_key": null,
      "has_notes": true,
      "notes_spilled": false
    }
  ],
  "next_after": "v1:8dbd26399ac38438:2",
  "complete": false,
  "truncated": true,
  "cached_count": 10,
  "total_count": 12,
  "limit": 2
}
? 0
```

## Test: POST releases-refresh populates all 12 releases and spills release #1 notes

```console
$ PATH=$PWD/fake-gh-bin:$PATH FAKE_GH_SCENARIO=$PWD/fake-gh-scenario.json FAKE_GH_STATE=$PWD/fake-gh-state.json FAKE_GH_LOG=$PWD/fake-gh-log.jsonl metab api /api/plugin/github/releases-refresh -C checkout --cache-dir home --config-dir config --data empty.json
api: /api/plugin/github/releases-refresh
status: 202
{
  "refresh": "started",
  "releases": {
    "state": "stale",
    "reason": null,
    "freshness": "stale",
    "backing": "repo_metadata",
    "source": "https://github.com/octo/demo",
    "reader": "gh:octo-reader",
    "fetched_at": "[TIMESTAMP]",
    "fresh_for_s": 0.0,
    "revision": "8dbd26399ac38438691093fc7d8a73658b74a33dafe8d2d26a782de0d1822ec4",
    "generation": "8dbd26399ac38438",
    "refreshing": true,
    "hold": null,
    "last_refresh": null,
    "latest_release_id": "RE_kwDOrel0012",
    "rows": [
      {
        "type": "release",
        "id": "RE_kwDOrel0012",
        "href": "https://github.com/octo/demo/releases/tag/v1.12.0",
        "title": "Demo 1.12.0",
        "updated_at": "2026-09-16T12:00:00Z",
        "actor": {
          "name": "maintainer",
          "login": "maintainer",
          "avatar_url": "https://avatars.githubusercontent.com/u/9919?s=40",
          "is_bot": false,
          "contributor_id": "gh:maintainer"
        },
        "tag_name": "v1.12.0",
        "is_prerelease": false,
        "is_draft": false,
        "published_at": "2026-09-16T12:00:00Z",
        "url": "https://github.com/octo/demo/releases/tag/v1.12.0",
        "notes_excerpt": "## Highlights\n\n- Added paginated **releases** cache.",
        "notes_blob_key": null,
        "has_notes": true,
        "notes_spilled": false
      },
      {
        "type": "release",
        "id": "RE_kwDOrel0011",
        "href": "https://github.com/octo/demo/releases/tag/v1.11.0-rc.1",
        "title": "Demo 1.11.0-rc.1",
        "updated_at": "2026-09-15T12:00:00Z",
        "actor": {
          "name": "maintainer",
          "login": "maintainer",
          "avatar_url": "https://avatars.githubusercontent.com/u/9919?s=40",
          "is_bot": false,
          "contributor_id": "gh:maintainer"
        },
        "tag_name": "v1.11.0-rc.1",
        "is_prerelease": true,
        "is_draft": false,
        "published_at": "2026-09-15T12:00:00Z",
        "url": "https://github.com/octo/demo/releases/tag/v1.11.0-rc.1",
        "notes_excerpt": "Release notes for v1.11.0-rc.1.",
        "notes_blob_key": null,
        "has_notes": true,
        "notes_spilled": false
      },
      {
        "type": "release",
        "id": "RE_kwDOrel0010",
        "href": "https://github.com/octo/demo/releases/tag/v1.10.0",
        "title": "Demo 1.10.0",
        "updated_at": "2026-09-14T12:00:00Z",
        "actor": {
          "name": "maintainer",
          "login": "maintainer",
          "avatar_url": "https://avatars.githubusercontent.com/u/9919?s=40",
          "is_bot": false,
          "contributor_id": "gh:maintainer"
        },
        "tag_name": "v1.10.0",
        "is_prerelease": false,
        "is_draft": false,
        "published_at": "2026-09-14T12:00:00Z",
        "url": "https://github.com/octo/demo/releases/tag/v1.10.0",
        "notes_excerpt": "Release notes for v1.10.0.",
        "notes_blob_key": null,
        "has_notes": true,
        "notes_spilled": false
      },
      {
        "type": "release",
        "id": "RE_kwDOrel0009",
        "href": "https://github.com/octo/demo/releases/tag/v1.9.0",
        "title": "Demo 1.9.0",
        "updated_at": "2026-09-13T12:00:00Z",
        "actor": {
          "name": "maintainer",
          "login": "maintainer",
          "avatar_url": "https://avatars.githubusercontent.com/u/9919?s=40",
          "is_bot": false,
          "contributor_id": "gh:maintainer"
        },
        "tag_name": "v1.9.0",
        "is_prerelease": false,
        "is_draft": false,
        "published_at": "2026-09-13T12:00:00Z",
        "url": "https://github.com/octo/demo/releases/tag/v1.9.0",
        "notes_excerpt": "Release notes for v1.9.0.",
        "notes_blob_key": null,
        "has_notes": true,
        "notes_spilled": false
      },
      {
        "type": "release",
        "id": "RE_kwDOrel0008",
        "href": "https://github.com/octo/demo/releases/tag/v1.8.0",
        "title": "Demo 1.8.0",
        "updated_at": "2026-09-12T12:00:00Z",
        "actor": {
          "name": "maintainer",
          "login": "maintainer",
          "avatar_url": "https://avatars.githubusercontent.com/u/9919?s=40",
          "is_bot": false,
          "contributor_id": "gh:maintainer"
        },
        "tag_name": "v1.8.0",
        "is_prerelease": false,
        "is_draft": false,
        "published_at": "2026-09-12T12:00:00Z",
        "url": "https://github.com/octo/demo/releases/tag/v1.8.0",
        "notes_excerpt": "Release notes for v1.8.0.",
        "notes_blob_key": null,
        "has_notes": true,
        "notes_spilled": false
      },
      {
        "type": "release",
        "id": "RE_kwDOrel0007",
        "href": "https://github.com/octo/demo/releases/tag/v1.7.0",
        "title": "Demo 1.7.0",
        "updated_at": "2026-09-11T12:00:00Z",
        "actor": {
          "name": "maintainer",
          "login": "maintainer",
          "avatar_url": "https://avatars.githubusercontent.com/u/9919?s=40",
          "is_bot": false,
          "contributor_id": "gh:maintainer"
        },
        "tag_name": "v1.7.0",
        "is_prerelease": false,
        "is_draft": false,
        "published_at": "2026-09-11T12:00:00Z",
        "url": "https://github.com/octo/demo/releases/tag/v1.7.0",
        "notes_excerpt": "Release notes for v1.7.0.",
        "notes_blob_key": null,
        "has_notes": true,
        "notes_spilled": false
      },
      {
        "type": "release",
        "id": "RE_kwDOrel0006",
        "href": "https://github.com/octo/demo/releases/tag/v1.6.0",
        "title": "Demo 1.6.0",
        "updated_at": "2026-09-10T12:00:00Z",
        "actor": {
          "name": "maintainer",
          "login": "maintainer",
          "avatar_url": "https://avatars.githubusercontent.com/u/9919?s=40",
          "is_bot": false,
          "contributor_id": "gh:maintainer"
        },
        "tag_name": "v1.6.0",
        "is_prerelease": false,
        "is_draft": false,
        "published_at": "2026-09-10T12:00:00Z",
        "url": "https://github.com/octo/demo/releases/tag/v1.6.0",
        "notes_excerpt": "Release notes for v1.6.0.",
        "notes_blob_key": null,
        "has_notes": true,
        "notes_spilled": false
      },
      {
        "type": "release",
        "id": "RE_kwDOrel0005",
        "href": "https://github.com/octo/demo/releases/tag/v1.5.0",
        "title": "Demo 1.5.0",
        "updated_at": "2026-09-09T12:00:00Z",
        "actor": {
          "name": "maintainer",
          "login": "maintainer",
          "avatar_url": "https://avatars.githubusercontent.com/u/9919?s=40",
          "is_bot": false,
          "contributor_id": "gh:maintainer"
        },
        "tag_name": "v1.5.0",
        "is_prerelease": false,
        "is_draft": false,
        "published_at": "2026-09-09T12:00:00Z",
        "url": "https://github.com/octo/demo/releases/tag/v1.5.0",
        "notes_excerpt": "Release notes for v1.5.0.",
        "notes_blob_key": null,
        "has_notes": true,
        "notes_spilled": false
      },
      {
        "type": "release",
        "id": "RE_kwDOrel0004",
        "href": "https://github.com/octo/demo/releases/tag/v1.4.0",
        "title": "Demo 1.4.0",
        "updated_at": "2026-09-08T12:00:00Z",
        "actor": {
          "name": "maintainer",
          "login": "maintainer",
          "avatar_url": "https://avatars.githubusercontent.com/u/9919?s=40",
          "is_bot": false,
          "contributor_id": "gh:maintainer"
        },
        "tag_name": "v1.4.0",
        "is_prerelease": false,
        "is_draft": false,
        "published_at": "2026-09-08T12:00:00Z",
        "url": "https://github.com/octo/demo/releases/tag/v1.4.0",
        "notes_excerpt": "Release notes for v1.4.0.",
        "notes_blob_key": null,
        "has_notes": true,
        "notes_spilled": false
      },
      {
        "type": "release",
        "id": "RE_kwDOrel0003",
        "href": "https://github.com/octo/demo/releases/tag/v1.3.0",
        "title": "Demo 1.3.0",
        "updated_at": "2026-09-07T12:00:00Z",
        "actor": {
          "name": "maintainer",
          "login": "maintainer",
          "avatar_url": "https://avatars.githubusercontent.com/u/9919?s=40",
          "is_bot": false,
          "contributor_id": "gh:maintainer"
        },
        "tag_name": "v1.3.0",
        "is_prerelease": false,
        "is_draft": false,
        "published_at": "2026-09-07T12:00:00Z",
        "url": "https://github.com/octo/demo/releases/tag/v1.3.0",
        "notes_excerpt": "Release notes for v1.3.0.",
        "notes_blob_key": null,
        "has_notes": true,
        "notes_spilled": false
      }
    ],
    "next_after": null,
    "complete": false,
    "truncated": true,
    "cached_count": 10,
    "total_count": 12,
    "limit": 20
  },
  "status_route": "/api/plugin/github/releases"
}
after: /api/plugin/github/releases
status: 200
{
  "state": "current",
  "reason": null,
  "freshness": "current",
  "backing": "releases",
  "source": "https://github.com/octo/demo",
  "reader": "gh:octo-reader",
  "fetched_at": "[TIMESTAMP]",
  "fresh_for_s": [FRESH_FOR],
  "revision": "0bddc1a1fc0a32f7ec12a355bc02aced036526029e11491dd2aaeb75c24f91c1",
  "generation": "0bddc1a1fc0a32f7",
  "refreshing": false,
  "hold": null,
  "last_refresh": {
    "outcome": "succeeded",
    "message": null,
    "reset_at": null,
    "at": "[TIMESTAMP]"
  },
  "latest_release_id": "RE_kwDOrel0012",
  "rows": [
    {
      "type": "release",
      "id": "RE_kwDOrel0012",
      "href": "https://github.com/octo/demo/releases/tag/v1.12.0",
      "title": "Demo 1.12.0",
      "updated_at": "2026-09-16T12:00:00Z",
      "actor": {
        "name": "maintainer",
        "login": "maintainer",
        "avatar_url": "https://avatars.githubusercontent.com/u/9919?s=40",
        "is_bot": false,
        "contributor_id": "gh:maintainer"
      },
      "tag_name": "v1.12.0",
      "is_prerelease": false,
      "is_draft": false,
      "published_at": "2026-09-16T12:00:00Z",
      "url": "https://github.com/octo/demo/releases/tag/v1.12.0",
      "notes_excerpt": "## Highlights\n\n- Added paginated **releases** cache.",
      "notes_blob_key": null,
      "has_notes": true,
      "notes_spilled": false
    },
    {
      "type": "release",
      "id": "RE_kwDOrel0011",
      "href": "https://github.com/octo/demo/releases/tag/v1.11.0-rc.1",
      "title": "Demo 1.11.0-rc.1",
      "updated_at": "2026-09-15T12:00:00Z",
      "actor": {
        "name": "maintainer",
        "login": "maintainer",
        "avatar_url": "https://avatars.githubusercontent.com/u/9919?s=40",
        "is_bot": false,
        "contributor_id": "gh:maintainer"
      },
      "tag_name": "v1.11.0-rc.1",
      "is_prerelease": true,
      "is_draft": false,
      "published_at": "2026-09-15T12:00:00Z",
      "url": "https://github.com/octo/demo/releases/tag/v1.11.0-rc.1",
      "notes_excerpt": "Release notes for v1.11.0-rc.1.",
      "notes_blob_key": null,
      "has_notes": true,
      "notes_spilled": false
    },
    {
      "type": "release",
      "id": "RE_kwDOrel0010",
      "href": "https://github.com/octo/demo/releases/tag/v1.10.0",
      "title": "Demo 1.10.0",
      "updated_at": "2026-09-14T12:00:00Z",
      "actor": {
        "name": "maintainer",
        "login": "maintainer",
        "avatar_url": "https://avatars.githubusercontent.com/u/9919?s=40",
        "is_bot": false,
        "contributor_id": "gh:maintainer"
      },
      "tag_name": "v1.10.0",
      "is_prerelease": false,
      "is_draft": false,
      "published_at": "2026-09-14T12:00:00Z",
      "url": "https://github.com/octo/demo/releases/tag/v1.10.0",
      "notes_excerpt": "Release notes for v1.10.0.",
      "notes_blob_key": null,
      "has_notes": true,
      "notes_spilled": false
    },
    {
      "type": "release",
      "id": "RE_kwDOrel0009",
      "href": "https://github.com/octo/demo/releases/tag/v1.9.0",
      "title": "Demo 1.9.0",
      "updated_at": "2026-09-13T12:00:00Z",
      "actor": {
        "name": "maintainer",
        "login": "maintainer",
        "avatar_url": "https://avatars.githubusercontent.com/u/9919?s=40",
        "is_bot": false,
        "contributor_id": "gh:maintainer"
      },
      "tag_name": "v1.9.0",
      "is_prerelease": false,
      "is_draft": false,
      "published_at": "2026-09-13T12:00:00Z",
      "url": "https://github.com/octo/demo/releases/tag/v1.9.0",
      "notes_excerpt": "Release notes for v1.9.0.",
      "notes_blob_key": null,
      "has_notes": true,
      "notes_spilled": false
    },
    {
      "type": "release",
      "id": "RE_kwDOrel0008",
      "href": "https://github.com/octo/demo/releases/tag/v1.8.0",
      "title": "Demo 1.8.0",
      "updated_at": "2026-09-12T12:00:00Z",
      "actor": {
        "name": "maintainer",
        "login": "maintainer",
        "avatar_url": "https://avatars.githubusercontent.com/u/9919?s=40",
        "is_bot": false,
        "contributor_id": "gh:maintainer"
      },
      "tag_name": "v1.8.0",
      "is_prerelease": false,
      "is_draft": false,
      "published_at": "2026-09-12T12:00:00Z",
      "url": "https://github.com/octo/demo/releases/tag/v1.8.0",
      "notes_excerpt": "Release notes for v1.8.0.",
      "notes_blob_key": null,
      "has_notes": true,
      "notes_spilled": false
    },
    {
      "type": "release",
      "id": "RE_kwDOrel0007",
      "href": "https://github.com/octo/demo/releases/tag/v1.7.0",
      "title": "Demo 1.7.0",
      "updated_at": "2026-09-11T12:00:00Z",
      "actor": {
        "name": "maintainer",
        "login": "maintainer",
        "avatar_url": "https://avatars.githubusercontent.com/u/9919?s=40",
        "is_bot": false,
        "contributor_id": "gh:maintainer"
      },
      "tag_name": "v1.7.0",
      "is_prerelease": false,
      "is_draft": false,
      "published_at": "2026-09-11T12:00:00Z",
      "url": "https://github.com/octo/demo/releases/tag/v1.7.0",
      "notes_excerpt": "Release notes for v1.7.0.",
      "notes_blob_key": null,
      "has_notes": true,
      "notes_spilled": false
    },
    {
      "type": "release",
      "id": "RE_kwDOrel0006",
      "href": "https://github.com/octo/demo/releases/tag/v1.6.0",
      "title": "Demo 1.6.0",
      "updated_at": "2026-09-10T12:00:00Z",
      "actor": {
        "name": "maintainer",
        "login": "maintainer",
        "avatar_url": "https://avatars.githubusercontent.com/u/9919?s=40",
        "is_bot": false,
        "contributor_id": "gh:maintainer"
      },
      "tag_name": "v1.6.0",
      "is_prerelease": false,
      "is_draft": false,
      "published_at": "2026-09-10T12:00:00Z",
      "url": "https://github.com/octo/demo/releases/tag/v1.6.0",
      "notes_excerpt": "Release notes for v1.6.0.",
      "notes_blob_key": null,
      "has_notes": true,
      "notes_spilled": false
    },
    {
      "type": "release",
      "id": "RE_kwDOrel0005",
      "href": "https://github.com/octo/demo/releases/tag/v1.5.0",
      "title": "Demo 1.5.0",
      "updated_at": "2026-09-09T12:00:00Z",
      "actor": {
        "name": "maintainer",
        "login": "maintainer",
        "avatar_url": "https://avatars.githubusercontent.com/u/9919?s=40",
        "is_bot": false,
        "contributor_id": "gh:maintainer"
      },
      "tag_name": "v1.5.0",
      "is_prerelease": false,
      "is_draft": false,
      "published_at": "2026-09-09T12:00:00Z",
      "url": "https://github.com/octo/demo/releases/tag/v1.5.0",
      "notes_excerpt": "Release notes for v1.5.0.",
      "notes_blob_key": null,
      "has_notes": true,
      "notes_spilled": false
    },
    {
      "type": "release",
      "id": "RE_kwDOrel0004",
      "href": "https://github.com/octo/demo/releases/tag/v1.4.0",
      "title": "Demo 1.4.0",
      "updated_at": "2026-09-08T12:00:00Z",
      "actor": {
        "name": "maintainer",
        "login": "maintainer",
        "avatar_url": "https://avatars.githubusercontent.com/u/9919?s=40",
        "is_bot": false,
        "contributor_id": "gh:maintainer"
      },
      "tag_name": "v1.4.0",
      "is_prerelease": false,
      "is_draft": false,
      "published_at": "2026-09-08T12:00:00Z",
      "url": "https://github.com/octo/demo/releases/tag/v1.4.0",
      "notes_excerpt": "Release notes for v1.4.0.",
      "notes_blob_key": null,
      "has_notes": true,
      "notes_spilled": false
    },
    {
      "type": "release",
      "id": "RE_kwDOrel0003",
      "href": "https://github.com/octo/demo/releases/tag/v1.3.0",
      "title": "Demo 1.3.0",
      "updated_at": "2026-09-07T12:00:00Z",
      "actor": {
        "name": "maintainer",
        "login": "maintainer",
        "avatar_url": "https://avatars.githubusercontent.com/u/9919?s=40",
        "is_bot": false,
        "contributor_id": "gh:maintainer"
      },
      "tag_name": "v1.3.0",
      "is_prerelease": false,
      "is_draft": false,
      "published_at": "2026-09-07T12:00:00Z",
      "url": "https://github.com/octo/demo/releases/tag/v1.3.0",
      "notes_excerpt": "Release notes for v1.3.0.",
      "notes_blob_key": null,
      "has_notes": true,
      "notes_spilled": false
    },
    {
      "type": "release",
      "id": "RE_kwDOrel0002",
      "href": "https://github.com/octo/demo/releases/tag/v1.2.0",
      "title": "Demo 1.2.0",
      "updated_at": "2026-09-06T12:00:00Z",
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
      "published_at": "2026-09-06T12:00:00Z",
      "url": "https://github.com/octo/demo/releases/tag/v1.2.0",
      "notes_excerpt": "Release notes for v1.2.0.",
      "notes_blob_key": null,
      "has_notes": true,
      "notes_spilled": false
    },
    {
      "type": "release",
      "id": "RE_kwDOrel0001",
      "href": "https://github.com/octo/demo/releases/tag/v1.1.0",
      "title": "Demo 1.1.0",
      "updated_at": "2026-09-05T12:00:00Z",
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
      "published_at": "2026-09-05T12:00:00Z",
      "url": "https://github.com/octo/demo/releases/tag/v1.1.0",
      "notes_excerpt": "## Detailed Changelog\n\n- Hardened paginated release caching and offline notes rendering.\n- Hardened paginated release caching and offline notes rendering.\n- Hardened paginated release caching and offline notes rendering.\n- Hardened paginated release caching and offline notes rendering.\n- Hardened paginated release caching and offline notes rendering.\n- Hardened paginated release caching and offline notes rendering.\n- Hardened paginated release caching and offline notes rendering.\n- Hardened paginat",
      "notes_blob_key": "release-RE_kwDOrel0001",
      "has_notes": true,
      "notes_spilled": true
    }
  ],
  "next_after": null,
  "complete": true,
  "truncated": false,
  "cached_count": 12,
  "total_count": 12,
  "limit": 20
}
? 0
```

## Test: offline pagination walks all 12 releases with `limit=5` and `after` cursor

```console
$ metab api '/api/plugin/github/releases?limit=5' -C checkout --cache-dir home --config-dir config
api: /api/plugin/github/releases?limit=5
status: 200
{
  "state": "current",
  "reason": null,
  "freshness": "current",
  "backing": "releases",
  "source": "https://github.com/octo/demo",
  "reader": "gh:octo-reader",
  "fetched_at": "[TIMESTAMP]",
  "fresh_for_s": [FRESH_FOR],
  "revision": "0bddc1a1fc0a32f7ec12a355bc02aced036526029e11491dd2aaeb75c24f91c1",
  "generation": "0bddc1a1fc0a32f7",
  "refreshing": false,
  "hold": null,
  "last_refresh": {
    "outcome": "succeeded",
    "message": null,
    "reset_at": null,
    "at": "[TIMESTAMP]"
  },
  "latest_release_id": "RE_kwDOrel0012",
  "rows": [
    {
      "type": "release",
      "id": "RE_kwDOrel0012",
      "href": "https://github.com/octo/demo/releases/tag/v1.12.0",
      "title": "Demo 1.12.0",
      "updated_at": "2026-09-16T12:00:00Z",
      "actor": {
        "name": "maintainer",
        "login": "maintainer",
        "avatar_url": "https://avatars.githubusercontent.com/u/9919?s=40",
        "is_bot": false,
        "contributor_id": "gh:maintainer"
      },
      "tag_name": "v1.12.0",
      "is_prerelease": false,
      "is_draft": false,
      "published_at": "2026-09-16T12:00:00Z",
      "url": "https://github.com/octo/demo/releases/tag/v1.12.0",
      "notes_excerpt": "## Highlights\n\n- Added paginated **releases** cache.",
      "notes_blob_key": null,
      "has_notes": true,
      "notes_spilled": false
    },
    {
      "type": "release",
      "id": "RE_kwDOrel0011",
      "href": "https://github.com/octo/demo/releases/tag/v1.11.0-rc.1",
      "title": "Demo 1.11.0-rc.1",
      "updated_at": "2026-09-15T12:00:00Z",
      "actor": {
        "name": "maintainer",
        "login": "maintainer",
        "avatar_url": "https://avatars.githubusercontent.com/u/9919?s=40",
        "is_bot": false,
        "contributor_id": "gh:maintainer"
      },
      "tag_name": "v1.11.0-rc.1",
      "is_prerelease": true,
      "is_draft": false,
      "published_at": "2026-09-15T12:00:00Z",
      "url": "https://github.com/octo/demo/releases/tag/v1.11.0-rc.1",
      "notes_excerpt": "Release notes for v1.11.0-rc.1.",
      "notes_blob_key": null,
      "has_notes": true,
      "notes_spilled": false
    },
    {
      "type": "release",
      "id": "RE_kwDOrel0010",
      "href": "https://github.com/octo/demo/releases/tag/v1.10.0",
      "title": "Demo 1.10.0",
      "updated_at": "2026-09-14T12:00:00Z",
      "actor": {
        "name": "maintainer",
        "login": "maintainer",
        "avatar_url": "https://avatars.githubusercontent.com/u/9919?s=40",
        "is_bot": false,
        "contributor_id": "gh:maintainer"
      },
      "tag_name": "v1.10.0",
      "is_prerelease": false,
      "is_draft": false,
      "published_at": "2026-09-14T12:00:00Z",
      "url": "https://github.com/octo/demo/releases/tag/v1.10.0",
      "notes_excerpt": "Release notes for v1.10.0.",
      "notes_blob_key": null,
      "has_notes": true,
      "notes_spilled": false
    },
    {
      "type": "release",
      "id": "RE_kwDOrel0009",
      "href": "https://github.com/octo/demo/releases/tag/v1.9.0",
      "title": "Demo 1.9.0",
      "updated_at": "2026-09-13T12:00:00Z",
      "actor": {
        "name": "maintainer",
        "login": "maintainer",
        "avatar_url": "https://avatars.githubusercontent.com/u/9919?s=40",
        "is_bot": false,
        "contributor_id": "gh:maintainer"
      },
      "tag_name": "v1.9.0",
      "is_prerelease": false,
      "is_draft": false,
      "published_at": "2026-09-13T12:00:00Z",
      "url": "https://github.com/octo/demo/releases/tag/v1.9.0",
      "notes_excerpt": "Release notes for v1.9.0.",
      "notes_blob_key": null,
      "has_notes": true,
      "notes_spilled": false
    },
    {
      "type": "release",
      "id": "RE_kwDOrel0008",
      "href": "https://github.com/octo/demo/releases/tag/v1.8.0",
      "title": "Demo 1.8.0",
      "updated_at": "2026-09-12T12:00:00Z",
      "actor": {
        "name": "maintainer",
        "login": "maintainer",
        "avatar_url": "https://avatars.githubusercontent.com/u/9919?s=40",
        "is_bot": false,
        "contributor_id": "gh:maintainer"
      },
      "tag_name": "v1.8.0",
      "is_prerelease": false,
      "is_draft": false,
      "published_at": "2026-09-12T12:00:00Z",
      "url": "https://github.com/octo/demo/releases/tag/v1.8.0",
      "notes_excerpt": "Release notes for v1.8.0.",
      "notes_blob_key": null,
      "has_notes": true,
      "notes_spilled": false
    }
  ],
  "next_after": "v1:0bddc1a1fc0a32f7:5",
  "complete": true,
  "truncated": false,
  "cached_count": 12,
  "total_count": 12,
  "limit": 5
}
? 0
```

```console
$ metab api '/api/plugin/github/releases?limit=5&after=v1:0bddc1a1fc0a32f7:5' -C checkout --cache-dir home --config-dir config
api: /api/plugin/github/releases?limit=5&after=v1:0bddc1a1fc0a32f7:5
status: 200
{
  "state": "current",
  "reason": null,
  "freshness": "current",
  "backing": "releases",
  "source": "https://github.com/octo/demo",
  "reader": "gh:octo-reader",
  "fetched_at": "[TIMESTAMP]",
  "fresh_for_s": [FRESH_FOR],
  "revision": "0bddc1a1fc0a32f7ec12a355bc02aced036526029e11491dd2aaeb75c24f91c1",
  "generation": "0bddc1a1fc0a32f7",
  "refreshing": false,
  "hold": null,
  "last_refresh": {
    "outcome": "succeeded",
    "message": null,
    "reset_at": null,
    "at": "[TIMESTAMP]"
  },
  "latest_release_id": "RE_kwDOrel0012",
  "rows": [
    {
      "type": "release",
      "id": "RE_kwDOrel0007",
      "href": "https://github.com/octo/demo/releases/tag/v1.7.0",
      "title": "Demo 1.7.0",
      "updated_at": "2026-09-11T12:00:00Z",
      "actor": {
        "name": "maintainer",
        "login": "maintainer",
        "avatar_url": "https://avatars.githubusercontent.com/u/9919?s=40",
        "is_bot": false,
        "contributor_id": "gh:maintainer"
      },
      "tag_name": "v1.7.0",
      "is_prerelease": false,
      "is_draft": false,
      "published_at": "2026-09-11T12:00:00Z",
      "url": "https://github.com/octo/demo/releases/tag/v1.7.0",
      "notes_excerpt": "Release notes for v1.7.0.",
      "notes_blob_key": null,
      "has_notes": true,
      "notes_spilled": false
    },
    {
      "type": "release",
      "id": "RE_kwDOrel0006",
      "href": "https://github.com/octo/demo/releases/tag/v1.6.0",
      "title": "Demo 1.6.0",
      "updated_at": "2026-09-10T12:00:00Z",
      "actor": {
        "name": "maintainer",
        "login": "maintainer",
        "avatar_url": "https://avatars.githubusercontent.com/u/9919?s=40",
        "is_bot": false,
        "contributor_id": "gh:maintainer"
      },
      "tag_name": "v1.6.0",
      "is_prerelease": false,
      "is_draft": false,
      "published_at": "2026-09-10T12:00:00Z",
      "url": "https://github.com/octo/demo/releases/tag/v1.6.0",
      "notes_excerpt": "Release notes for v1.6.0.",
      "notes_blob_key": null,
      "has_notes": true,
      "notes_spilled": false
    },
    {
      "type": "release",
      "id": "RE_kwDOrel0005",
      "href": "https://github.com/octo/demo/releases/tag/v1.5.0",
      "title": "Demo 1.5.0",
      "updated_at": "2026-09-09T12:00:00Z",
      "actor": {
        "name": "maintainer",
        "login": "maintainer",
        "avatar_url": "https://avatars.githubusercontent.com/u/9919?s=40",
        "is_bot": false,
        "contributor_id": "gh:maintainer"
      },
      "tag_name": "v1.5.0",
      "is_prerelease": false,
      "is_draft": false,
      "published_at": "2026-09-09T12:00:00Z",
      "url": "https://github.com/octo/demo/releases/tag/v1.5.0",
      "notes_excerpt": "Release notes for v1.5.0.",
      "notes_blob_key": null,
      "has_notes": true,
      "notes_spilled": false
    },
    {
      "type": "release",
      "id": "RE_kwDOrel0004",
      "href": "https://github.com/octo/demo/releases/tag/v1.4.0",
      "title": "Demo 1.4.0",
      "updated_at": "2026-09-08T12:00:00Z",
      "actor": {
        "name": "maintainer",
        "login": "maintainer",
        "avatar_url": "https://avatars.githubusercontent.com/u/9919?s=40",
        "is_bot": false,
        "contributor_id": "gh:maintainer"
      },
      "tag_name": "v1.4.0",
      "is_prerelease": false,
      "is_draft": false,
      "published_at": "2026-09-08T12:00:00Z",
      "url": "https://github.com/octo/demo/releases/tag/v1.4.0",
      "notes_excerpt": "Release notes for v1.4.0.",
      "notes_blob_key": null,
      "has_notes": true,
      "notes_spilled": false
    },
    {
      "type": "release",
      "id": "RE_kwDOrel0003",
      "href": "https://github.com/octo/demo/releases/tag/v1.3.0",
      "title": "Demo 1.3.0",
      "updated_at": "2026-09-07T12:00:00Z",
      "actor": {
        "name": "maintainer",
        "login": "maintainer",
        "avatar_url": "https://avatars.githubusercontent.com/u/9919?s=40",
        "is_bot": false,
        "contributor_id": "gh:maintainer"
      },
      "tag_name": "v1.3.0",
      "is_prerelease": false,
      "is_draft": false,
      "published_at": "2026-09-07T12:00:00Z",
      "url": "https://github.com/octo/demo/releases/tag/v1.3.0",
      "notes_excerpt": "Release notes for v1.3.0.",
      "notes_blob_key": null,
      "has_notes": true,
      "notes_spilled": false
    }
  ],
  "next_after": "v1:0bddc1a1fc0a32f7:10",
  "complete": true,
  "truncated": false,
  "cached_count": 12,
  "total_count": 12,
  "limit": 5
}
? 0
```

```console
$ metab api '/api/plugin/github/releases?limit=5&after=v1:0bddc1a1fc0a32f7:10' -C checkout --cache-dir home --config-dir config
api: /api/plugin/github/releases?limit=5&after=v1:0bddc1a1fc0a32f7:10
status: 200
{
  "state": "current",
  "reason": null,
  "freshness": "current",
  "backing": "releases",
  "source": "https://github.com/octo/demo",
  "reader": "gh:octo-reader",
  "fetched_at": "[TIMESTAMP]",
  "fresh_for_s": [FRESH_FOR],
  "revision": "0bddc1a1fc0a32f7ec12a355bc02aced036526029e11491dd2aaeb75c24f91c1",
  "generation": "0bddc1a1fc0a32f7",
  "refreshing": false,
  "hold": null,
  "last_refresh": {
    "outcome": "succeeded",
    "message": null,
    "reset_at": null,
    "at": "[TIMESTAMP]"
  },
  "latest_release_id": "RE_kwDOrel0012",
  "rows": [
    {
      "type": "release",
      "id": "RE_kwDOrel0002",
      "href": "https://github.com/octo/demo/releases/tag/v1.2.0",
      "title": "Demo 1.2.0",
      "updated_at": "2026-09-06T12:00:00Z",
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
      "published_at": "2026-09-06T12:00:00Z",
      "url": "https://github.com/octo/demo/releases/tag/v1.2.0",
      "notes_excerpt": "Release notes for v1.2.0.",
      "notes_blob_key": null,
      "has_notes": true,
      "notes_spilled": false
    },
    {
      "type": "release",
      "id": "RE_kwDOrel0001",
      "href": "https://github.com/octo/demo/releases/tag/v1.1.0",
      "title": "Demo 1.1.0",
      "updated_at": "2026-09-05T12:00:00Z",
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
      "published_at": "2026-09-05T12:00:00Z",
      "url": "https://github.com/octo/demo/releases/tag/v1.1.0",
      "notes_excerpt": "## Detailed Changelog\n\n- Hardened paginated release caching and offline notes rendering.\n- Hardened paginated release caching and offline notes rendering.\n- Hardened paginated release caching and offline notes rendering.\n- Hardened paginated release caching and offline notes rendering.\n- Hardened paginated release caching and offline notes rendering.\n- Hardened paginated release caching and offline notes rendering.\n- Hardened paginated release caching and offline notes rendering.\n- Hardened paginat",
      "notes_blob_key": "release-RE_kwDOrel0001",
      "has_notes": true,
      "notes_spilled": true
    }
  ],
  "next_after": null,
  "complete": true,
  "truncated": false,
  "cached_count": 12,
  "total_count": 12,
  "limit": 5
}
? 0
```

## Test: POST releases-refresh while fresh returns 200 `not_due` without calling `gh`

```console
$ metab api /api/plugin/github/releases-refresh -C checkout --cache-dir home --config-dir config --data empty.json
api: /api/plugin/github/releases-refresh
status: 200
{
  "refresh": "not_due",
  "releases": {
    "state": "current",
    "reason": null,
    "freshness": "current",
    "backing": "releases",
    "source": "https://github.com/octo/demo",
    "reader": "gh:octo-reader",
    "fetched_at": "[TIMESTAMP]",
    "fresh_for_s": [FRESH_FOR],
    "revision": "0bddc1a1fc0a32f7ec12a355bc02aced036526029e11491dd2aaeb75c24f91c1",
    "generation": "0bddc1a1fc0a32f7",
    "refreshing": false,
    "hold": null,
    "last_refresh": {
      "outcome": "succeeded",
      "message": null,
      "reset_at": null,
      "at": "[TIMESTAMP]"
    },
    "latest_release_id": "RE_kwDOrel0012",
    "rows": [
      {
        "type": "release",
        "id": "RE_kwDOrel0012",
        "href": "https://github.com/octo/demo/releases/tag/v1.12.0",
        "title": "Demo 1.12.0",
        "updated_at": "2026-09-16T12:00:00Z",
        "actor": {
          "name": "maintainer",
          "login": "maintainer",
          "avatar_url": "https://avatars.githubusercontent.com/u/9919?s=40",
          "is_bot": false,
          "contributor_id": "gh:maintainer"
        },
        "tag_name": "v1.12.0",
        "is_prerelease": false,
        "is_draft": false,
        "published_at": "2026-09-16T12:00:00Z",
        "url": "https://github.com/octo/demo/releases/tag/v1.12.0",
        "notes_excerpt": "## Highlights\n\n- Added paginated **releases** cache.",
        "notes_blob_key": null,
        "has_notes": true,
        "notes_spilled": false
      },
      {
        "type": "release",
        "id": "RE_kwDOrel0011",
        "href": "https://github.com/octo/demo/releases/tag/v1.11.0-rc.1",
        "title": "Demo 1.11.0-rc.1",
        "updated_at": "2026-09-15T12:00:00Z",
        "actor": {
          "name": "maintainer",
          "login": "maintainer",
          "avatar_url": "https://avatars.githubusercontent.com/u/9919?s=40",
          "is_bot": false,
          "contributor_id": "gh:maintainer"
        },
        "tag_name": "v1.11.0-rc.1",
        "is_prerelease": true,
        "is_draft": false,
        "published_at": "2026-09-15T12:00:00Z",
        "url": "https://github.com/octo/demo/releases/tag/v1.11.0-rc.1",
        "notes_excerpt": "Release notes for v1.11.0-rc.1.",
        "notes_blob_key": null,
        "has_notes": true,
        "notes_spilled": false
      },
      {
        "type": "release",
        "id": "RE_kwDOrel0010",
        "href": "https://github.com/octo/demo/releases/tag/v1.10.0",
        "title": "Demo 1.10.0",
        "updated_at": "2026-09-14T12:00:00Z",
        "actor": {
          "name": "maintainer",
          "login": "maintainer",
          "avatar_url": "https://avatars.githubusercontent.com/u/9919?s=40",
          "is_bot": false,
          "contributor_id": "gh:maintainer"
        },
        "tag_name": "v1.10.0",
        "is_prerelease": false,
        "is_draft": false,
        "published_at": "2026-09-14T12:00:00Z",
        "url": "https://github.com/octo/demo/releases/tag/v1.10.0",
        "notes_excerpt": "Release notes for v1.10.0.",
        "notes_blob_key": null,
        "has_notes": true,
        "notes_spilled": false
      },
      {
        "type": "release",
        "id": "RE_kwDOrel0009",
        "href": "https://github.com/octo/demo/releases/tag/v1.9.0",
        "title": "Demo 1.9.0",
        "updated_at": "2026-09-13T12:00:00Z",
        "actor": {
          "name": "maintainer",
          "login": "maintainer",
          "avatar_url": "https://avatars.githubusercontent.com/u/9919?s=40",
          "is_bot": false,
          "contributor_id": "gh:maintainer"
        },
        "tag_name": "v1.9.0",
        "is_prerelease": false,
        "is_draft": false,
        "published_at": "2026-09-13T12:00:00Z",
        "url": "https://github.com/octo/demo/releases/tag/v1.9.0",
        "notes_excerpt": "Release notes for v1.9.0.",
        "notes_blob_key": null,
        "has_notes": true,
        "notes_spilled": false
      },
      {
        "type": "release",
        "id": "RE_kwDOrel0008",
        "href": "https://github.com/octo/demo/releases/tag/v1.8.0",
        "title": "Demo 1.8.0",
        "updated_at": "2026-09-12T12:00:00Z",
        "actor": {
          "name": "maintainer",
          "login": "maintainer",
          "avatar_url": "https://avatars.githubusercontent.com/u/9919?s=40",
          "is_bot": false,
          "contributor_id": "gh:maintainer"
        },
        "tag_name": "v1.8.0",
        "is_prerelease": false,
        "is_draft": false,
        "published_at": "2026-09-12T12:00:00Z",
        "url": "https://github.com/octo/demo/releases/tag/v1.8.0",
        "notes_excerpt": "Release notes for v1.8.0.",
        "notes_blob_key": null,
        "has_notes": true,
        "notes_spilled": false
      },
      {
        "type": "release",
        "id": "RE_kwDOrel0007",
        "href": "https://github.com/octo/demo/releases/tag/v1.7.0",
        "title": "Demo 1.7.0",
        "updated_at": "2026-09-11T12:00:00Z",
        "actor": {
          "name": "maintainer",
          "login": "maintainer",
          "avatar_url": "https://avatars.githubusercontent.com/u/9919?s=40",
          "is_bot": false,
          "contributor_id": "gh:maintainer"
        },
        "tag_name": "v1.7.0",
        "is_prerelease": false,
        "is_draft": false,
        "published_at": "2026-09-11T12:00:00Z",
        "url": "https://github.com/octo/demo/releases/tag/v1.7.0",
        "notes_excerpt": "Release notes for v1.7.0.",
        "notes_blob_key": null,
        "has_notes": true,
        "notes_spilled": false
      },
      {
        "type": "release",
        "id": "RE_kwDOrel0006",
        "href": "https://github.com/octo/demo/releases/tag/v1.6.0",
        "title": "Demo 1.6.0",
        "updated_at": "2026-09-10T12:00:00Z",
        "actor": {
          "name": "maintainer",
          "login": "maintainer",
          "avatar_url": "https://avatars.githubusercontent.com/u/9919?s=40",
          "is_bot": false,
          "contributor_id": "gh:maintainer"
        },
        "tag_name": "v1.6.0",
        "is_prerelease": false,
        "is_draft": false,
        "published_at": "2026-09-10T12:00:00Z",
        "url": "https://github.com/octo/demo/releases/tag/v1.6.0",
        "notes_excerpt": "Release notes for v1.6.0.",
        "notes_blob_key": null,
        "has_notes": true,
        "notes_spilled": false
      },
      {
        "type": "release",
        "id": "RE_kwDOrel0005",
        "href": "https://github.com/octo/demo/releases/tag/v1.5.0",
        "title": "Demo 1.5.0",
        "updated_at": "2026-09-09T12:00:00Z",
        "actor": {
          "name": "maintainer",
          "login": "maintainer",
          "avatar_url": "https://avatars.githubusercontent.com/u/9919?s=40",
          "is_bot": false,
          "contributor_id": "gh:maintainer"
        },
        "tag_name": "v1.5.0",
        "is_prerelease": false,
        "is_draft": false,
        "published_at": "2026-09-09T12:00:00Z",
        "url": "https://github.com/octo/demo/releases/tag/v1.5.0",
        "notes_excerpt": "Release notes for v1.5.0.",
        "notes_blob_key": null,
        "has_notes": true,
        "notes_spilled": false
      },
      {
        "type": "release",
        "id": "RE_kwDOrel0004",
        "href": "https://github.com/octo/demo/releases/tag/v1.4.0",
        "title": "Demo 1.4.0",
        "updated_at": "2026-09-08T12:00:00Z",
        "actor": {
          "name": "maintainer",
          "login": "maintainer",
          "avatar_url": "https://avatars.githubusercontent.com/u/9919?s=40",
          "is_bot": false,
          "contributor_id": "gh:maintainer"
        },
        "tag_name": "v1.4.0",
        "is_prerelease": false,
        "is_draft": false,
        "published_at": "2026-09-08T12:00:00Z",
        "url": "https://github.com/octo/demo/releases/tag/v1.4.0",
        "notes_excerpt": "Release notes for v1.4.0.",
        "notes_blob_key": null,
        "has_notes": true,
        "notes_spilled": false
      },
      {
        "type": "release",
        "id": "RE_kwDOrel0003",
        "href": "https://github.com/octo/demo/releases/tag/v1.3.0",
        "title": "Demo 1.3.0",
        "updated_at": "2026-09-07T12:00:00Z",
        "actor": {
          "name": "maintainer",
          "login": "maintainer",
          "avatar_url": "https://avatars.githubusercontent.com/u/9919?s=40",
          "is_bot": false,
          "contributor_id": "gh:maintainer"
        },
        "tag_name": "v1.3.0",
        "is_prerelease": false,
        "is_draft": false,
        "published_at": "2026-09-07T12:00:00Z",
        "url": "https://github.com/octo/demo/releases/tag/v1.3.0",
        "notes_excerpt": "Release notes for v1.3.0.",
        "notes_blob_key": null,
        "has_notes": true,
        "notes_spilled": false
      },
      {
        "type": "release",
        "id": "RE_kwDOrel0002",
        "href": "https://github.com/octo/demo/releases/tag/v1.2.0",
        "title": "Demo 1.2.0",
        "updated_at": "2026-09-06T12:00:00Z",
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
        "published_at": "2026-09-06T12:00:00Z",
        "url": "https://github.com/octo/demo/releases/tag/v1.2.0",
        "notes_excerpt": "Release notes for v1.2.0.",
        "notes_blob_key": null,
        "has_notes": true,
        "notes_spilled": false
      },
      {
        "type": "release",
        "id": "RE_kwDOrel0001",
        "href": "https://github.com/octo/demo/releases/tag/v1.1.0",
        "title": "Demo 1.1.0",
        "updated_at": "2026-09-05T12:00:00Z",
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
        "published_at": "2026-09-05T12:00:00Z",
        "url": "https://github.com/octo/demo/releases/tag/v1.1.0",
        "notes_excerpt": "## Detailed Changelog\n\n- Hardened paginated release caching and offline notes rendering.\n- Hardened paginated release caching and offline notes rendering.\n- Hardened paginated release caching and offline notes rendering.\n- Hardened paginated release caching and offline notes rendering.\n- Hardened paginated release caching and offline notes rendering.\n- Hardened paginated release caching and offline notes rendering.\n- Hardened paginated release caching and offline notes rendering.\n- Hardened paginat",
        "notes_blob_key": "release-RE_kwDOrel0001",
        "has_notes": true,
        "notes_spilled": true
      }
    ],
    "next_after": null,
    "complete": true,
    "truncated": false,
    "cached_count": 12,
    "total_count": 12,
    "limit": 20
  },
  "status_route": "/api/plugin/github/releases"
}
? 0
```

## Test: offline GET release-markdown renders spilled notes for release #1 (beyond top-10 preview)

```console
$ metab api '/api/plugin/github/release-markdown?id=RE_kwDOrel0001' -C checkout --cache-dir home --config-dir config
api: /api/plugin/github/release-markdown?id=RE_kwDOrel0001
status: 200
{
  "release_id": "RE_kwDOrel0001",
  "tag_name": "v1.1.0",
  "revision": "0bddc1a1fc0a32f7ec12a355bc02aced036526029e11491dd2aaeb75c24f91c1",
  "truncated": false,
  "html": "\n<div><div><h2>Detailed Changelog</h2>\n<ul>\n<li>Hardened paginated release caching and offline notes rendering.</li>\n<li>Hardened paginated release caching and offline notes rendering.</li>\n<li>Hardened paginated release caching and offline notes rendering.</li>\n<li>Hardened paginated release caching and offline notes rendering.</li>\n<li>Hardened paginated release caching and offline notes rendering.</li>\n<li>Hardened paginated release caching and offline notes rendering.</li>\n<li>Hardened paginated release caching and offline notes rendering.</li>\n<li>Hardened paginated release caching and offline notes rendering.</li>\n<li>Hardened paginated release caching and offline notes rendering.</li>\n<li>Hardened paginated release caching and offline notes rendering.</li>\n<li>Hardened paginated release caching and offline notes rendering.</li>\n<li>Hardened paginated release caching and offline notes rendering.</li>\n<li>Hardened paginated release caching and offline notes rendering.</li>\n<li>Hardened paginated release caching and offline notes rendering.</li>\n<li>Hardened paginated release caching and offline notes rendering.</li>\n<li>Hardened paginated release caching and offline notes rendering.</li>\n<li>Hardened paginated release caching and offline notes rendering.</li>\n<li>Hardened paginated release caching and offline notes rendering.</li>\n<li>Hardened paginated release caching and offline notes rendering.</li>\n<li>Hardened paginated release caching and offline notes rendering.</li>\n<li>Hardened paginated release caching and offline notes rendering.</li>\n<li>Hardened paginated release caching and offline notes rendering.</li>\n<li>Hardened paginated release caching and offline notes rendering.</li>\n<li>Hardened paginated release caching and offline notes rendering.</li>\n<li>Hardened paginated release caching and offline notes rendering.</li>\n<li>Hardened paginated release caching and offline notes rendering.</li>\n<li>Hardened paginated release caching and offline notes rendering.</li>\n<li>Hardened paginated release caching and offline notes rendering.</li>\n<li>Hardened paginated release caching and offline notes rendering.</li>\n<li>Hardened paginated release caching and offline notes rendering.</li>\n<li>Hardened paginated release caching and offline notes rendering.</li>\n<li>Hardened paginated release caching and offline notes rendering.</li>\n<li>Hardened paginated release caching and offline notes rendering.</li>\n<li>Hardened paginated release caching and offline notes rendering.</li>\n<li>Hardened paginated release caching and offline notes rendering.</li>\n<li>Hardened paginated release caching and offline notes rendering.</li>\n<li>Hardened paginated release caching and offline notes rendering.</li>\n<li>Hardened paginated release caching and offline notes rendering.</li>\n<li>Hardened paginated release caching and offline notes rendering.</li>\n<li>Hardened paginated release caching and offline notes rendering.</li>\n<li>Hardened paginated release caching and offline notes rendering.</li>\n<li>Hardened paginated release caching and offline notes rendering.</li>\n<li>Hardened paginated release caching and offline notes rendering.</li>\n<li>Hardened paginated release caching and offline notes rendering.</li>\n<li>Hardened paginated release caching and offline notes rendering.</li>\n<li>Hardened paginated release caching and offline notes rendering.</li>\n<li>Hardened paginated release caching and offline notes rendering.</li>\n<li>Hardened paginated release caching and offline notes rendering.</li>\n<li>Hardened paginated release caching and offline notes rendering.</li>\n<li>Hardened paginated release caching and offline notes rendering.</li>\n<li>Hardened paginated release caching and offline notes rendering.</li>\n<li>Hardened paginated release caching and offline notes rendering.</li>\n<li>Hardened paginated release caching and offline notes rendering.</li>\n<li>Hardened paginated release caching and offline notes rendering.</li>\n<li>Hardened paginated release caching and offline notes rendering.</li>\n<li>Hardened paginated release caching and offline notes rendering.</li>\n<li>Hardened paginated release caching and offline notes rendering.</li>\n<li>Hardened paginated release caching and offline notes rendering.</li>\n<li>Hardened paginated release caching and offline notes rendering.</li>\n<li>Hardened paginated release caching and offline notes rendering.</li>\n<li>Hardened paginated release caching and offline notes rendering.</li>\n<li>Hardened paginated release caching and offline notes rendering.</li>\n<li>Hardened paginated release caching and offline notes rendering.</li>\n<li>Hardened paginated release caching and offline notes rendering.</li>\n<li>Hardened paginated release caching and offline notes rendering.</li>\n<li>Hardened paginated release caching and offline notes rendering.</li>\n<li>Hardened paginated release caching and offline notes rendering.</li>\n<li>Hardened paginated release caching and offline notes rendering.</li>\n<li>Hardened paginated release caching and offline notes rendering.</li>\n<li>Hardened paginated release caching and offline notes rendering.</li>\n<li>Hardened paginated release caching and offline notes rendering.</li>\n<li>Hardened paginated release caching and offline notes rendering.</li>\n<li>Hardened paginated release caching and offline notes rendering.</li>\n<li>Hardened paginated release caching and offline notes rendering.</li>\n<li>Hardened paginated release caching and offline notes rendering.</li>\n<li>Hardened paginated release caching and offline notes rendering.</li>\n<li>Hardened paginated release caching and offline notes rendering.</li>\n<li>Hardened paginated release caching and offline notes rendering.</li>\n<li>Hardened paginated release caching and offline notes rendering.</li>\n<li>Hardened paginated release caching and offline notes rendering.</li>\n</ul></div></div>",
  "assets": {
...
  }
}
? 0
```

## Test: strict query validation returns 400 and stale cursor returns 409

```console
$ metab api '/api/plugin/github/releases?limit=0' -C checkout --cache-dir home --config-dir config
api: /api/plugin/github/releases?limit=0
status: 400
{
  "error": "\"limit\" must be an integer between 1 and 100",
  "code": "invalid_request"
}
Error: /api/plugin/github/releases?limit=0 returned HTTP 400
? 1
```

```console
$ metab api '/api/plugin/github/releases?after=v1:0000000000000000:5' -C checkout --cache-dir home --config-dir config
api: /api/plugin/github/releases?after=v1:0000000000000000:5
status: 409
{
  "error": "releases changed; refresh required",
  "code": "releases_stale"
}
Error: /api/plugin/github/releases?after=v1:0000000000000000:5 returned HTTP 409
? 1
```

## Test: a reader’s Refresh asks GitHub again though nothing is due

`{"retry": true}` is what the page’s Refresh, a notice’s Retry, and Reset saved data
send. The job takes its provider slot again for each page it reads, so a job that cannot
would start and then ask GitHub nothing.

```console
$ printf '{"retry": true}\n' > retry.json; grep -c '/releases?' fake-gh-log.jsonl > reads-before.txt; PATH=$PWD/fake-gh-bin:$PATH FAKE_GH_SCENARIO=$PWD/fake-gh-scenario.json FAKE_GH_STATE=$PWD/fake-gh-state.json FAKE_GH_LOG=$PWD/fake-gh-log.jsonl metab api /api/plugin/github/releases-refresh -C checkout --cache-dir home --config-dir config --data retry.json > retry.txt
```

```console
$ grep -m1 '"refresh"' retry.txt; echo "releases reads added: $(( $(grep -c '/releases?' fake-gh-log.jsonl) - $(cat reads-before.txt) ))"
  "refresh": "started",
releases reads added: 1
? 0
```

<!-- This document follows common-doc-guidelines.md.
See github.com/jlevy/practical-prose and review guidelines before editing.
-->
