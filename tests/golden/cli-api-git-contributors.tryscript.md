---
sandbox: true
path:
  - ../../.venv/bin
env:
  TERM: "dumb"
  TZ: "UTC"
  METABROWSER_PLUGINS_DIRS: ""
  METABROWSER_LOG_LEVEL: "WARNING"
  GIT_CONFIG_GLOBAL: "/dev/null"
  GIT_CONFIG_SYSTEM: "/dev/null"
before: >-
  unset GIT_DIR GIT_WORK_TREE GIT_INDEX_FILE GIT_COMMON_DIR GIT_OBJECT_DIRECTORY GIT_ALTERNATE_OBJECT_DIRECTORIES GIT_PREFIX GIT_NAMESPACE GIT_CEILING_DIRECTORIES &&
  mkdir -p plainroot unbornroot gitroot &&
  printf 'plain folder\n' > plainroot/notes.txt &&
  git -C unbornroot init -q --initial-branch=main . &&
  cd gitroot &&
  git init -q --initial-branch=main . &&
  mkdir -p src tests docs &&
  printf '# Demo\n' > README.md &&
  printf 'CORE = 1\n' > src/core.py &&
  git add README.md src/core.py &&
  GIT_AUTHOR_NAME='Alice' GIT_AUTHOR_EMAIL='alice@example.com' GIT_COMMITTER_NAME='Alice' GIT_COMMITTER_EMAIL='alice@example.com' GIT_AUTHOR_DATE='2024-11-15T10:00:00Z' GIT_COMMITTER_DATE='2024-11-15T10:00:00Z' git commit -q -m 'initial commit' &&
  printf 'def app():\n    return 1\n' > src/app.py &&
  printf 'def test_app():\n    assert True\n' > tests/test_app.py &&
  git add src/app.py tests/test_app.py &&
  GIT_AUTHOR_NAME='Bob' GIT_AUTHOR_EMAIL='bob@example.com' GIT_COMMITTER_NAME='Bob' GIT_COMMITTER_EMAIL='bob@example.com' GIT_AUTHOR_DATE='2024-12-10T12:00:00Z' GIT_COMMITTER_DATE='2024-12-10T12:00:00Z' git commit -q -m 'add app' -m "$(printf 'Co-authored-by: Carol <carol@example.com>\nCo-Authored-By: Alice <alice@example.com>')" &&
  git checkout -q -b feature &&
  printf '# Guide\n' > docs/guide.md &&
  git add docs/guide.md &&
  GIT_AUTHOR_NAME='Alice' GIT_AUTHOR_EMAIL='alice@example.com' GIT_COMMITTER_NAME='Alice' GIT_COMMITTER_EMAIL='alice@example.com' GIT_AUTHOR_DATE='2024-12-20T15:00:00Z' GIT_COMMITTER_DATE='2024-12-20T15:00:00Z' git commit -q -m 'feature docs' &&
  git checkout -q main &&
  printf 'pkg==1.0\n' > deps.txt &&
  git add deps.txt &&
  GIT_AUTHOR_NAME='dependabot[bot]' GIT_AUTHOR_EMAIL='49699333+dependabot[bot]@users.noreply.github.com' GIT_COMMITTER_NAME='dependabot[bot]' GIT_COMMITTER_EMAIL='49699333+dependabot[bot]@users.noreply.github.com' GIT_AUTHOR_DATE='2024-12-28T09:00:00Z' GIT_COMMITTER_DATE='2024-12-28T09:00:00Z' git commit -q -m 'bump deps' &&
  git tag v1.0
---
# Golden Test: Git Contributors (`/api/git/contributors` and `/api/git/contributor`)

`/api/git/contributors` serves a paginated, searchable, bot- and co-author-aware
local-Git contributor directory with shared-axis sparklines and zero raw emails.
`/api/git/contributor` serves bounded recent commits, top touched top-level directories,
multi-ID merges, and explicit opt-in identity disclosure (`include_identities=1`). Every
identity, commit timestamp, and `now` query clock (`1735689600` =
`2025-01-01T00:00:00Z`) is pinned so hashes, generations, contributor IDs, cursors, and
sparklines are literal.

## Test: plain folder returns negative repository envelope

```console
$ metab api '/api/git/contributors?sync=1&now=1735689600' -C plainroot
api: /api/git/contributors?sync=1&now=1735689600
status: 200
{
  "is_repo": false,
  "reason": "not_a_repo"
}
? 0
```

## Test: unborn HEAD returns ready empty contributors envelope

```console
$ metab api '/api/git/contributors?sync=1&now=1735689600' -C unbornroot
api: /api/git/contributors?sync=1&now=1735689600
status: 200
{
  "rows": [],
  "next_after": null,
  "complete": true,
  "truncated": false,
  "generation": "2e78d5cf99d61b81",
  "is_repo": true,
  "scope": "default",
  "window": "all",
  "default_branch": "main",
  "served_ref": "main",
  "shallow": false,
  "shallow_since": null,
  "progress": {
    "state": "ready",
    "commits_scanned": 0,
    "truncated": false,
    "covers_since": null,
    "reason": null
  },
  "totals": {
    "contributors_total": 0,
    "contributors_matching": 0,
    "contributors_active_30d": 0,
    "commits_default": 0,
    "commits_all": 0,
    "commits_window": 0
  },
  "axis": {
    "start": null,
    "end": null,
    "unit": "week",
    "bucket_step": 1,
    "bucket_count": 0
  },
  "timeline": []
}
? 0
```

## Test: default branch contributors directory with shared-axis sparklines

```console
$ metab api '/api/git/contributors?sync=1&now=1735689600' -C gitroot
api: /api/git/contributors?sync=1&now=1735689600
status: 200
{
  "rows": [
    {
      "type": "contributor",
      "id": "git:bd5a8d6c673b",
      "href": "/view/#contributor=git:bd5a8d6c673b",
      "title": "dependabot[bot]",
      "updated_at": "2024-12-28T09:00:00Z",
      "actor": {
        "name": "dependabot[bot]",
        "login": null,
        "avatar_url": null,
        "is_bot": true,
        "contributor_id": "git:bd5a8d6c673b"
      },
      "commits": 1,
      "coauthored_commits": 0,
      "share": 0.3333,
      "first_commit_at": "2024-12-28T09:00:00Z",
      "last_commit_at": "2024-12-28T09:00:00Z",
      "is_bot": true,
      "emails_count": 1,
      "sample_commit_oid": "2133a0359e465938376becc64edd0aa4920233e9",
      "sparkline": [
        0,
        0,
        0,
        0,
        0,
        0,
        1
      ]
    },
    {
      "type": "contributor",
      "id": "git:5ff860bf1190",
      "href": "/view/#contributor=git:5ff860bf1190",
      "title": "Bob",
      "updated_at": "2024-12-10T12:00:00Z",
      "actor": {
        "name": "Bob",
        "login": null,
        "avatar_url": null,
        "is_bot": false,
        "contributor_id": "git:5ff860bf1190"
      },
      "commits": 1,
      "coauthored_commits": 0,
      "share": 0.3333,
      "first_commit_at": "2024-12-10T12:00:00Z",
      "last_commit_at": "2024-12-10T12:00:00Z",
      "is_bot": false,
      "emails_count": 1,
      "sample_commit_oid": "814aea632179343dd656e646095d100d3f866712",
      "sparkline": [
        0,
        0,
        0,
        0,
        1,
        0,
        0
      ]
    },
    {
      "type": "contributor",
      "id": "git:ff8d9819fc0e",
      "href": "/view/#contributor=git:ff8d9819fc0e",
      "title": "Alice",
      "updated_at": "2024-11-15T10:00:00Z",
      "actor": {
        "name": "Alice",
        "login": null,
        "avatar_url": null,
        "is_bot": false,
        "contributor_id": "git:ff8d9819fc0e"
      },
      "commits": 1,
      "coauthored_commits": 0,
      "share": 0.3333,
      "first_commit_at": "2024-11-15T10:00:00Z",
      "last_commit_at": "2024-11-15T10:00:00Z",
      "is_bot": false,
      "emails_count": 1,
      "sample_commit_oid": "d16fc29dfb1c600a54f78083acd881271ffd6f68",
      "sparkline": [
        1,
        0,
        0,
        0,
        0,
        0,
        0
      ]
    }
  ],
  "next_after": null,
  "complete": true,
  "truncated": false,
  "generation": "8ccd7ce6ba8fe99f",
  "is_repo": true,
  "scope": "default",
  "window": "all",
  "default_branch": "main",
  "served_ref": "main",
  "shallow": false,
  "shallow_since": null,
  "progress": {
    "state": "ready",
    "commits_scanned": 3,
    "truncated": false,
    "covers_since": null,
    "reason": null
  },
  "totals": {
    "contributors_total": 3,
    "contributors_matching": 3,
    "contributors_active_30d": 2,
    "commits_default": 3,
    "commits_all": 4,
    "commits_window": 3
  },
  "axis": {
    "start": "2024-11-11T00:00:00Z",
    "end": "2024-12-30T00:00:00Z",
    "unit": "week",
    "bucket_step": 1,
    "bucket_count": 7
  },
  "timeline": [
    {
      "start": "2024-11-11T00:00:00Z",
      "end": "2024-11-18T00:00:00Z",
      "commits": 1,
      "authors": 1
    },
    {
      "start": "2024-11-18T00:00:00Z",
      "end": "2024-11-25T00:00:00Z",
      "commits": 0,
      "authors": 0
    },
    {
      "start": "2024-11-25T00:00:00Z",
      "end": "2024-12-02T00:00:00Z",
      "commits": 0,
      "authors": 0
    },
    {
      "start": "2024-12-02T00:00:00Z",
      "end": "2024-12-09T00:00:00Z",
      "commits": 0,
      "authors": 0
    },
    {
      "start": "2024-12-09T00:00:00Z",
      "end": "2024-12-16T00:00:00Z",
      "commits": 1,
      "authors": 1
    },
    {
      "start": "2024-12-16T00:00:00Z",
      "end": "2024-12-23T00:00:00Z",
      "commits": 0,
      "authors": 0
    },
    {
      "start": "2024-12-23T00:00:00Z",
      "end": "2024-12-30T00:00:00Z",
      "commits": 1,
      "authors": 1
    }
  ]
}
? 0
```

## Test: excluding bots and including co-authors

```console
$ metab api '/api/git/contributors?include_bots=0&include_coauthors=1&sync=1&now=1735689600' -C gitroot
api: /api/git/contributors?include_bots=0&include_coauthors=1&sync=1&now=1735689600
status: 200
{
  "rows": [
    {
      "type": "contributor",
      "id": "git:ff8d9819fc0e",
      "href": "/view/#contributor=git:ff8d9819fc0e",
      "title": "Alice",
      "updated_at": "2024-12-10T12:00:00Z",
      "actor": {
        "name": "Alice",
        "login": null,
        "avatar_url": null,
        "is_bot": false,
        "contributor_id": "git:ff8d9819fc0e"
      },
      "commits": 1,
      "coauthored_commits": 1,
      "share": 0.3333,
      "first_commit_at": "2024-11-15T10:00:00Z",
      "last_commit_at": "2024-12-10T12:00:00Z",
      "is_bot": false,
      "emails_count": 1,
      "sample_commit_oid": "d16fc29dfb1c600a54f78083acd881271ffd6f68",
      "sparkline": [
        1,
        0,
        0,
        0,
        1,
        0,
        0
      ]
    },
    {
      "type": "contributor",
      "id": "git:5ff860bf1190",
      "href": "/view/#contributor=git:5ff860bf1190",
      "title": "Bob",
      "updated_at": "2024-12-10T12:00:00Z",
      "actor": {
        "name": "Bob",
        "login": null,
        "avatar_url": null,
        "is_bot": false,
        "contributor_id": "git:5ff860bf1190"
      },
      "commits": 1,
      "coauthored_commits": 0,
      "share": 0.3333,
      "first_commit_at": "2024-12-10T12:00:00Z",
      "last_commit_at": "2024-12-10T12:00:00Z",
      "is_bot": false,
      "emails_count": 1,
      "sample_commit_oid": "814aea632179343dd656e646095d100d3f866712",
      "sparkline": [
        0,
        0,
        0,
        0,
        1,
        0,
        0
      ]
    },
    {
      "type": "contributor",
      "id": "git:e0d47ca1bc1e",
      "href": "/view/#contributor=git:e0d47ca1bc1e",
      "title": "Carol",
      "updated_at": "2024-12-10T12:00:00Z",
      "actor": {
        "name": "Carol",
        "login": null,
        "avatar_url": null,
        "is_bot": false,
        "contributor_id": "git:e0d47ca1bc1e"
      },
      "commits": 0,
      "coauthored_commits": 1,
      "share": 0.0,
      "first_commit_at": "2024-12-10T12:00:00Z",
      "last_commit_at": "2024-12-10T12:00:00Z",
      "is_bot": false,
      "emails_count": 1,
      "sample_commit_oid": "814aea632179343dd656e646095d100d3f866712",
      "sparkline": [
        0,
        0,
        0,
        0,
        1,
        0,
        0
      ]
    }
  ],
  "next_after": null,
  "complete": true,
  "truncated": false,
  "generation": "8ccd7ce6ba8fe99f",
  "is_repo": true,
  "scope": "default",
  "window": "all",
  "default_branch": "main",
  "served_ref": "main",
  "shallow": false,
  "shallow_since": null,
  "progress": {
    "state": "ready",
    "commits_scanned": 3,
    "truncated": false,
    "covers_since": null,
    "reason": null
  },
  "totals": {
    "contributors_total": 3,
    "contributors_matching": 3,
    "contributors_active_30d": 3,
    "commits_default": 3,
    "commits_all": 4,
    "commits_window": 3
  },
  "axis": {
    "start": "2024-11-11T00:00:00Z",
    "end": "2024-12-30T00:00:00Z",
    "unit": "week",
    "bucket_step": 1,
    "bucket_count": 7
  },
  "timeline": [
    {
      "start": "2024-11-11T00:00:00Z",
      "end": "2024-11-18T00:00:00Z",
      "commits": 1,
      "authors": 1
    },
    {
      "start": "2024-11-18T00:00:00Z",
      "end": "2024-11-25T00:00:00Z",
      "commits": 0,
      "authors": 0
    },
    {
      "start": "2024-11-25T00:00:00Z",
      "end": "2024-12-02T00:00:00Z",
      "commits": 0,
      "authors": 0
    },
    {
      "start": "2024-12-02T00:00:00Z",
      "end": "2024-12-09T00:00:00Z",
      "commits": 0,
      "authors": 0
    },
    {
      "start": "2024-12-09T00:00:00Z",
      "end": "2024-12-16T00:00:00Z",
      "commits": 1,
      "authors": 1
    },
    {
      "start": "2024-12-16T00:00:00Z",
      "end": "2024-12-23T00:00:00Z",
      "commits": 0,
      "authors": 0
    },
    {
      "start": "2024-12-23T00:00:00Z",
      "end": "2024-12-30T00:00:00Z",
      "commits": 1,
      "authors": 1
    }
  ]
}
? 0
```

## Test: all-branches 30d window with pagination cursor

```console
$ metab api '/api/git/contributors?scope=all&window=30d&limit=2&sync=1&now=1735689600' -C gitroot
api: /api/git/contributors?scope=all&window=30d&limit=2&sync=1&now=1735689600
status: 200
{
  "rows": [
    {
      "type": "contributor",
      "id": "git:bd5a8d6c673b",
      "href": "/view/#contributor=git:bd5a8d6c673b",
      "title": "dependabot[bot]",
      "updated_at": "2024-12-28T09:00:00Z",
      "actor": {
        "name": "dependabot[bot]",
        "login": null,
        "avatar_url": null,
        "is_bot": true,
        "contributor_id": "git:bd5a8d6c673b"
      },
      "commits": 1,
      "coauthored_commits": 0,
      "share": 0.3333,
      "first_commit_at": "2024-12-28T09:00:00Z",
      "last_commit_at": "2024-12-28T09:00:00Z",
      "is_bot": true,
      "emails_count": 1,
      "sample_commit_oid": "2133a0359e465938376becc64edd0aa4920233e9",
      "sparkline": [
        0,
        0,
        0,
        0,
        0,
        0,
        0,
        0,
        0,
        0,
        0,
        0,
        0,
        0,
        0,
        0,
        0,
        0,
        0,
        0,
        0,
        0,
        0,
        0,
        0,
        0,
        1,
        0,
        0,
        0
      ]
    },
    {
      "type": "contributor",
      "id": "git:ff8d9819fc0e",
      "href": "/view/#contributor=git:ff8d9819fc0e",
      "title": "Alice",
      "updated_at": "2024-12-20T15:00:00Z",
      "actor": {
        "name": "Alice",
        "login": null,
        "avatar_url": null,
        "is_bot": false,
        "contributor_id": "git:ff8d9819fc0e"
      },
      "commits": 1,
      "coauthored_commits": 0,
      "share": 0.3333,
      "first_commit_at": "2024-12-20T15:00:00Z",
      "last_commit_at": "2024-12-20T15:00:00Z",
      "is_bot": false,
      "emails_count": 1,
      "sample_commit_oid": "37b65a2aeacf597495d611ba0ae28002d00007e8",
      "sparkline": [
        0,
        0,
        0,
        0,
        0,
        0,
        0,
        0,
        0,
        0,
        0,
        0,
        0,
        0,
        0,
        0,
        0,
        0,
        1,
        0,
        0,
        0,
        0,
        0,
        0,
        0,
        0,
        0,
        0,
        0
      ]
    }
  ],
  "next_after": "v1:e31552e16862656a:2",
  "complete": true,
  "truncated": false,
  "generation": "e31552e16862656a",
  "is_repo": true,
  "scope": "all",
  "window": "30d",
  "default_branch": "main",
  "served_ref": "main",
  "shallow": false,
  "shallow_since": null,
  "progress": {
    "state": "ready",
    "commits_scanned": 4,
    "truncated": false,
    "covers_since": null,
    "reason": null
  },
  "totals": {
    "contributors_total": 3,
    "contributors_matching": 3,
    "contributors_active_30d": 3,
    "commits_default": 3,
    "commits_all": 4,
    "commits_window": 3
  },
  "axis": {
    "start": "2024-12-02T00:00:00Z",
    "end": "2025-01-01T00:00:00Z",
    "unit": "day",
    "bucket_step": 1,
    "bucket_count": 30
  },
  "timeline": [
    {
      "start": "2024-12-02T00:00:00Z",
      "end": "2024-12-03T00:00:00Z",
      "commits": 0,
      "authors": 0
    },
    {
      "start": "2024-12-03T00:00:00Z",
      "end": "2024-12-04T00:00:00Z",
      "commits": 0,
      "authors": 0
    },
    {
      "start": "2024-12-04T00:00:00Z",
      "end": "2024-12-05T00:00:00Z",
      "commits": 0,
      "authors": 0
    },
    {
      "start": "2024-12-05T00:00:00Z",
      "end": "2024-12-06T00:00:00Z",
      "commits": 0,
      "authors": 0
    },
    {
      "start": "2024-12-06T00:00:00Z",
      "end": "2024-12-07T00:00:00Z",
      "commits": 0,
      "authors": 0
    },
    {
      "start": "2024-12-07T00:00:00Z",
      "end": "2024-12-08T00:00:00Z",
      "commits": 0,
      "authors": 0
    },
    {
      "start": "2024-12-08T00:00:00Z",
      "end": "2024-12-09T00:00:00Z",
      "commits": 0,
      "authors": 0
    },
    {
      "start": "2024-12-09T00:00:00Z",
      "end": "2024-12-10T00:00:00Z",
      "commits": 0,
      "authors": 0
    },
    {
      "start": "2024-12-10T00:00:00Z",
      "end": "2024-12-11T00:00:00Z",
      "commits": 1,
      "authors": 1
    },
    {
      "start": "2024-12-11T00:00:00Z",
      "end": "2024-12-12T00:00:00Z",
      "commits": 0,
      "authors": 0
    },
    {
      "start": "2024-12-12T00:00:00Z",
      "end": "2024-12-13T00:00:00Z",
      "commits": 0,
      "authors": 0
    },
    {
      "start": "2024-12-13T00:00:00Z",
      "end": "2024-12-14T00:00:00Z",
      "commits": 0,
      "authors": 0
    },
    {
      "start": "2024-12-14T00:00:00Z",
      "end": "2024-12-15T00:00:00Z",
      "commits": 0,
      "authors": 0
    },
    {
      "start": "2024-12-15T00:00:00Z",
      "end": "2024-12-16T00:00:00Z",
      "commits": 0,
      "authors": 0
    },
    {
      "start": "2024-12-16T00:00:00Z",
      "end": "2024-12-17T00:00:00Z",
      "commits": 0,
      "authors": 0
    },
    {
      "start": "2024-12-17T00:00:00Z",
      "end": "2024-12-18T00:00:00Z",
      "commits": 0,
      "authors": 0
    },
    {
      "start": "2024-12-18T00:00:00Z",
      "end": "2024-12-19T00:00:00Z",
      "commits": 0,
      "authors": 0
    },
    {
      "start": "2024-12-19T00:00:00Z",
      "end": "2024-12-20T00:00:00Z",
      "commits": 0,
      "authors": 0
    },
    {
      "start": "2024-12-20T00:00:00Z",
      "end": "2024-12-21T00:00:00Z",
      "commits": 1,
      "authors": 1
    },
    {
      "start": "2024-12-21T00:00:00Z",
      "end": "2024-12-22T00:00:00Z",
      "commits": 0,
      "authors": 0
    },
    {
      "start": "2024-12-22T00:00:00Z",
      "end": "2024-12-23T00:00:00Z",
      "commits": 0,
      "authors": 0
    },
    {
      "start": "2024-12-23T00:00:00Z",
      "end": "2024-12-24T00:00:00Z",
      "commits": 0,
      "authors": 0
    },
    {
      "start": "2024-12-24T00:00:00Z",
      "end": "2024-12-25T00:00:00Z",
      "commits": 0,
      "authors": 0
    },
    {
      "start": "2024-12-25T00:00:00Z",
      "end": "2024-12-26T00:00:00Z",
      "commits": 0,
      "authors": 0
    },
    {
      "start": "2024-12-26T00:00:00Z",
      "end": "2024-12-27T00:00:00Z",
      "commits": 0,
      "authors": 0
    },
    {
      "start": "2024-12-27T00:00:00Z",
      "end": "2024-12-28T00:00:00Z",
      "commits": 0,
      "authors": 0
    },
    {
      "start": "2024-12-28T00:00:00Z",
      "end": "2024-12-29T00:00:00Z",
      "commits": 1,
      "authors": 1
    },
    {
      "start": "2024-12-29T00:00:00Z",
      "end": "2024-12-30T00:00:00Z",
      "commits": 0,
      "authors": 0
    },
    {
      "start": "2024-12-30T00:00:00Z",
      "end": "2024-12-31T00:00:00Z",
      "commits": 0,
      "authors": 0
    },
    {
      "start": "2024-12-31T00:00:00Z",
      "end": "2025-01-01T00:00:00Z",
      "commits": 0,
      "authors": 0
    }
  ]
}
? 0
```

## Test: contributor detail with recent commits, touched areas, and default email privacy

```console
$ metab api '/api/git/contributor?id=git:ff8d9819fc0e&scope=all&sync=1' -C gitroot
api: /api/git/contributor?id=git:ff8d9819fc0e&scope=all&sync=1
status: 200
{
  "is_repo": true,
  "generation": "e31552e16862656a",
  "scope": "all",
  "default_branch": "main",
  "served_ref": "main",
  "shallow": false,
  "shallow_since": null,
  "progress": {
    "state": "ready",
    "commits_scanned": 4,
    "truncated": false,
    "covers_since": null,
    "reason": null
  },
  "contributor": {
    "type": "contributor",
    "id": "git:ff8d9819fc0e",
    "href": "/view/#contributor=git:ff8d9819fc0e",
    "title": "Alice",
    "updated_at": "2024-12-20T15:00:00Z",
    "actor": {
      "name": "Alice",
      "login": null,
      "avatar_url": null,
      "is_bot": false,
      "contributor_id": "git:ff8d9819fc0e"
    },
    "commits": 2,
    "coauthored_commits": 1,
    "commits_default": null,
    "commits_all": 2,
    "share": 0.5,
    "first_commit_at": "2024-11-15T10:00:00Z",
    "last_commit_at": "2024-12-20T15:00:00Z",
    "is_bot": false,
    "emails_count": 1,
    "sample_commit_oid": "37b65a2aeacf597495d611ba0ae28002d00007e8",
    "identities": []
  },
  "recent_commits": [
    {
      "type": "commit",
      "id": "37b65a2aeacf597495d611ba0ae28002d00007e8",
      "href": "/commit/37b65a2aeacf597495d611ba0ae28002d00007e8",
      "title": "feature docs",
      "updated_at": "2024-12-20T15:00:00Z",
      "actor": {
        "name": "Alice",
        "login": null,
        "avatar_url": null,
        "is_bot": false,
        "contributor_id": "git:ff8d9819fc0e"
      }
    },
    {
      "type": "commit",
      "id": "d16fc29dfb1c600a54f78083acd881271ffd6f68",
      "href": "/commit/d16fc29dfb1c600a54f78083acd881271ffd6f68",
      "title": "initial commit",
      "updated_at": "2024-11-15T10:00:00Z",
      "actor": {
        "name": "Alice",
        "login": null,
        "avatar_url": null,
        "is_bot": false,
        "contributor_id": "git:ff8d9819fc0e"
      }
    }
  ],
  "areas": [
    {
      "path": "(root)",
      "commits": 1,
      "share": 0.5
    },
    {
      "path": "docs",
      "commits": 1,
      "share": 0.5
    },
    {
      "path": "src",
      "commits": 1,
      "share": 0.5
    }
  ],
  "areas_commits_scanned": 2,
  "areas_truncated": false,
  "areas_unavailable_reason": null
}
? 0
```

## Test: multi-ID merged contributor detail with explicit include_identities=1

```console
$ metab api '/api/git/contributor?id=git:ff8d9819fc0e,git:5ff860bf1190&include_identities=1&sync=1' -C gitroot
api: /api/git/contributor?id=git:ff8d9819fc0e,git:5ff860bf1190&include_identities=1&sync=1
status: 200
{
  "is_repo": true,
  "generation": "8ccd7ce6ba8fe99f",
  "scope": "default",
  "default_branch": "main",
  "served_ref": "main",
  "shallow": false,
  "shallow_since": null,
  "progress": {
    "state": "ready",
    "commits_scanned": 3,
    "truncated": false,
    "covers_since": null,
    "reason": null
  },
  "contributor": {
    "type": "contributor",
    "id": "git:ff8d9819fc0e",
    "href": "/view/#contributor=git:ff8d9819fc0e",
    "title": "Bob",
    "updated_at": "2024-12-10T12:00:00Z",
    "actor": {
      "name": "Bob",
      "login": null,
      "avatar_url": null,
      "is_bot": false,
      "contributor_id": "git:ff8d9819fc0e"
    },
    "commits": 2,
    "coauthored_commits": 0,
    "commits_default": 2,
    "commits_all": null,
    "share": 0.6667,
    "first_commit_at": "2024-11-15T10:00:00Z",
    "last_commit_at": "2024-12-10T12:00:00Z",
    "is_bot": false,
    "emails_count": 2,
    "sample_commit_oid": "814aea632179343dd656e646095d100d3f866712",
    "identities": [
      {
        "contributor_id": "git:ff8d9819fc0e",
        "name": "Alice",
        "email": "alice@example.com",
        "commits": 1
      },
      {
        "contributor_id": "git:5ff860bf1190",
        "name": "Bob",
        "email": "bob@example.com",
        "commits": 1
      }
    ]
  },
  "recent_commits": [
    {
      "type": "commit",
      "id": "814aea632179343dd656e646095d100d3f866712",
      "href": "/commit/814aea632179343dd656e646095d100d3f866712",
      "title": "add app",
      "updated_at": "2024-12-10T12:00:00Z",
      "actor": {
        "name": "Bob",
        "login": null,
        "avatar_url": null,
        "is_bot": false,
        "contributor_id": "git:5ff860bf1190"
      }
    },
    {
      "type": "commit",
      "id": "d16fc29dfb1c600a54f78083acd881271ffd6f68",
      "href": "/commit/d16fc29dfb1c600a54f78083acd881271ffd6f68",
      "title": "initial commit",
      "updated_at": "2024-11-15T10:00:00Z",
      "actor": {
        "name": "Alice",
        "login": null,
        "avatar_url": null,
        "is_bot": false,
        "contributor_id": "git:ff8d9819fc0e"
      }
    }
  ],
  "areas": [
    {
      "path": "src",
      "commits": 2,
      "share": 1.0
    },
    {
      "path": "(root)",
      "commits": 1,
      "share": 0.5
    },
    {
      "path": "tests",
      "commits": 1,
      "share": 0.5
    }
  ],
  "areas_commits_scanned": 2,
  "areas_truncated": false,
  "areas_unavailable_reason": null
}
? 0
```

## Test: unknown contributor returns HTTP 404

```console
$ metab api '/api/git/contributor?id=git:000000000000&sync=1' -C gitroot
api: /api/git/contributor?id=git:000000000000&sync=1
status: 404
{
  "error": "unknown contributor",
  "code": "contributor_not_found"
}
Error: /api/git/contributor?id=git:000000000000&sync=1 returned HTTP 404
? 1
```

## Test: malformed cursor returns HTTP 400

```console
$ metab api '/api/git/contributors?after=not-a-cursor' -C gitroot
api: /api/git/contributors?after=not-a-cursor
status: 400
{
  "error": "invalid cursor",
  "code": "invalid_param",
  "param": "after"
}
Error: /api/git/contributors?after=not-a-cursor returned HTTP 400
? 1
```
