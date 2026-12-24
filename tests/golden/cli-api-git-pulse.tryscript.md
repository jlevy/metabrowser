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
  printf '# Demo\n' > README.md &&
  git add README.md &&
  GIT_AUTHOR_NAME='Alice' GIT_AUTHOR_EMAIL='alice@example.com' GIT_COMMITTER_NAME='Alice' GIT_COMMITTER_EMAIL='alice@example.com' GIT_AUTHOR_DATE='2024-11-15T10:00:00Z' GIT_COMMITTER_DATE='2024-11-15T10:00:00Z' git commit -q -m 'initial commit' &&
  printf 'line1\nline2\nline3\n' > app.py &&
  git add app.py &&
  GIT_AUTHOR_NAME='Bob' GIT_AUTHOR_EMAIL='bob@example.com' GIT_COMMITTER_NAME='Bob' GIT_COMMITTER_EMAIL='bob@example.com' GIT_AUTHOR_DATE='2024-12-10T12:00:00Z' GIT_COMMITTER_DATE='2024-12-10T12:00:00Z' git commit -q -m 'add app' &&
  git checkout -q -b feature &&
  printf 'side branch\n' > feature.txt &&
  git add feature.txt &&
  GIT_AUTHOR_NAME='Alice' GIT_AUTHOR_EMAIL='alice@example.com' GIT_COMMITTER_NAME='Alice' GIT_COMMITTER_EMAIL='alice@example.com' GIT_AUTHOR_DATE='2024-12-20T15:00:00Z' GIT_COMMITTER_DATE='2024-12-20T15:00:00Z' git commit -q -m 'feature work' &&
  git checkout -q main &&
  printf 'pkg==1.0\n' > deps.txt &&
  git add deps.txt &&
  GIT_AUTHOR_NAME='dependabot[bot]' GIT_AUTHOR_EMAIL='49699333+dependabot[bot]@users.noreply.github.com' GIT_COMMITTER_NAME='dependabot[bot]' GIT_COMMITTER_EMAIL='49699333+dependabot[bot]@users.noreply.github.com' GIT_AUTHOR_DATE='2024-12-28T09:00:00Z' GIT_COMMITTER_DATE='2024-12-28T09:00:00Z' git commit -q -m 'bump deps' &&
  git tag v1.0
---
# Golden Test: Repository Pulse (`/api/git/pulse`)

`/api/git/pulse` computes single-pass repository pulse analytics (totals, timeframe,
cadence buckets, weekday counts, active branches, top local-Git contributors without
exposing raw emails, and bounded net default-branch code churn).
Every identity, commit timestamp, and `now` query clock (`1735689600` =
`2025-01-01T00:00:00Z`) is pinned so hashes, generations, contributor IDs, and bucket
counts are literal.

## Test: plain folder returns negative repository envelope

```console
$ metab api '/api/git/pulse?sync=1&now=1735689600' -C plainroot
api: /api/git/pulse?sync=1&now=1735689600
status: 200
{
  "is_repo": false,
  "reason": "not_a_repo"
}
? 0
```

## Test: unborn HEAD returns ready empty pulse

```console
$ metab api '/api/git/pulse?sync=1&now=1735689600' -C unbornroot
api: /api/git/pulse?sync=1&now=1735689600
status: 200
{
  "is_repo": true,
  "generation": "2e78d5cf99d61b81",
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
    "commits_default": 0,
    "commits_all": 0,
    "commits_window": 0,
    "non_merge_window": 0,
    "branches": 0,
    "tags": 0,
    "contributors_total": 0,
    "contributors_window": 0
  },
  "timeframe": {
    "first_commit_at": null,
    "last_commit_at": null
  },
  "latest_commit": null,
  "cadence": {
    "unit": "week",
    "bucket_step": 1,
    "buckets": []
  },
  "by_weekday": [
    0,
    0,
    0,
    0,
    0,
    0,
    0
  ],
  "active_branches": [],
  "top_contributors": [],
  "churn": {
    "state": "skipped",
    "files": null,
    "additions": null,
    "deletions": null,
    "exact": false,
    "reason": "not_requested"
  }
}
? 0
```

## Test: default branch all-time pulse

```console
$ metab api '/api/git/pulse?sync=1&now=1735689600' -C gitroot
api: /api/git/pulse?sync=1&now=1735689600
status: 200
{
  "is_repo": true,
  "generation": "0348ba2311d89228",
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
    "commits_default": 3,
    "commits_all": 4,
    "commits_window": 3,
    "non_merge_window": 3,
    "branches": 2,
    "tags": 1,
    "contributors_total": 3,
    "contributors_window": 3
  },
  "timeframe": {
    "first_commit_at": "2024-11-15T10:00:00Z",
    "last_commit_at": "2024-12-28T09:00:00Z"
  },
  "latest_commit": {
    "type": "commit",
    "id": "894761a479fd7eae57b417d29f7c1cd472b350fb",
    "href": "/commit/894761a479fd7eae57b417d29f7c1cd472b350fb",
    "title": "bump deps",
    "updated_at": "2024-12-28T09:00:00Z",
    "actor": {
      "name": "dependabot[bot]",
      "login": null,
      "avatar_url": null,
      "is_bot": true,
      "contributor_id": "git:bd5a8d6c673b"
    }
  },
  "cadence": {
    "unit": "week",
    "bucket_step": 1,
    "buckets": [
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
  },
  "by_weekday": [
    0,
    1,
    0,
    0,
    1,
    1,
    0
  ],
  "active_branches": [
    {
      "name": "main",
      "oid": "894761a479fd7eae57b417d29f7c1cd472b350fb",
      "updated_at": "2024-12-28T09:00:00Z",
      "is_default": true
    },
    {
      "name": "feature",
      "oid": "73a03aaa60cb5266a2edff18e2932d456302bbc7",
      "updated_at": "2024-12-20T15:00:00Z",
      "is_default": false
    }
  ],
  "top_contributors": [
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
      "share": 0.3333,
      "first_commit_at": "2024-12-28T09:00:00Z",
      "last_commit_at": "2024-12-28T09:00:00Z",
      "is_bot": true,
      "emails_count": 1,
      "sample_commit_oid": "894761a479fd7eae57b417d29f7c1cd472b350fb"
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
      "share": 0.3333,
      "first_commit_at": "2024-12-10T12:00:00Z",
      "last_commit_at": "2024-12-10T12:00:00Z",
      "is_bot": false,
      "emails_count": 1,
      "sample_commit_oid": "c4cfaf7603b2b57666eff57f0e6a7e621b006107"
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
      "share": 0.3333,
      "first_commit_at": "2024-11-15T10:00:00Z",
      "last_commit_at": "2024-11-15T10:00:00Z",
      "is_bot": false,
      "emails_count": 1,
      "sample_commit_oid": "ee77372894787655567416ab23ec3da440015787"
    }
  ],
  "churn": {
    "state": "skipped",
    "files": null,
    "additions": null,
    "deletions": null,
    "exact": false,
    "reason": "not_requested"
  }
}
? 0
```

## Test: bounded 30d window with net churn

```console
$ metab api '/api/git/pulse?window=30d&include_churn=1&sync=1&now=1735689600' -C gitroot
api: /api/git/pulse?window=30d&include_churn=1&sync=1&now=1735689600
status: 200
{
  "is_repo": true,
  "generation": "0348ba2311d89228",
  "scope": "default",
  "window": "30d",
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
    "commits_default": 3,
    "commits_all": 4,
    "commits_window": 2,
    "non_merge_window": 2,
    "branches": 2,
    "tags": 1,
    "contributors_total": 3,
    "contributors_window": 2
  },
  "timeframe": {
    "first_commit_at": "2024-11-15T10:00:00Z",
    "last_commit_at": "2024-12-28T09:00:00Z"
  },
  "latest_commit": {
    "type": "commit",
    "id": "894761a479fd7eae57b417d29f7c1cd472b350fb",
    "href": "/commit/894761a479fd7eae57b417d29f7c1cd472b350fb",
    "title": "bump deps",
    "updated_at": "2024-12-28T09:00:00Z",
    "actor": {
      "name": "dependabot[bot]",
      "login": null,
      "avatar_url": null,
      "is_bot": true,
      "contributor_id": "git:bd5a8d6c673b"
    }
  },
  "cadence": {
    "unit": "day",
    "bucket_step": 1,
    "buckets": [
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
        "commits": 0,
        "authors": 0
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
  },
  "by_weekday": [
    0,
    1,
    0,
    0,
    0,
    1,
    0
  ],
  "active_branches": [
    {
      "name": "main",
      "oid": "894761a479fd7eae57b417d29f7c1cd472b350fb",
      "updated_at": "2024-12-28T09:00:00Z",
      "is_default": true
    },
    {
      "name": "feature",
      "oid": "73a03aaa60cb5266a2edff18e2932d456302bbc7",
      "updated_at": "2024-12-20T15:00:00Z",
      "is_default": false
    }
  ],
  "top_contributors": [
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
      "share": 0.5,
      "first_commit_at": "2024-12-28T09:00:00Z",
      "last_commit_at": "2024-12-28T09:00:00Z",
      "is_bot": true,
      "emails_count": 1,
      "sample_commit_oid": "894761a479fd7eae57b417d29f7c1cd472b350fb"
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
      "share": 0.5,
      "first_commit_at": "2024-12-10T12:00:00Z",
      "last_commit_at": "2024-12-10T12:00:00Z",
      "is_bot": false,
      "emails_count": 1,
      "sample_commit_oid": "c4cfaf7603b2b57666eff57f0e6a7e621b006107"
    }
  ],
  "churn": {
    "state": "ready",
    "files": 2,
    "additions": 4,
    "deletions": 0,
    "exact": true,
    "reason": null
  }
}
? 0
```

## Test: all-branches scope includes side branch commits

```console
$ metab api '/api/git/pulse?scope=all&sync=1&now=1735689600' -C gitroot
api: /api/git/pulse?scope=all&sync=1&now=1735689600
status: 200
{
  "is_repo": true,
  "generation": "74845b3611fe5c68",
  "scope": "all",
  "window": "all",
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
    "commits_default": 3,
    "commits_all": 4,
    "commits_window": 4,
    "non_merge_window": 4,
    "branches": 2,
    "tags": 1,
    "contributors_total": 3,
    "contributors_window": 3
  },
  "timeframe": {
    "first_commit_at": "2024-11-15T10:00:00Z",
    "last_commit_at": "2024-12-28T09:00:00Z"
  },
  "latest_commit": {
    "type": "commit",
    "id": "894761a479fd7eae57b417d29f7c1cd472b350fb",
    "href": "/commit/894761a479fd7eae57b417d29f7c1cd472b350fb",
    "title": "bump deps",
    "updated_at": "2024-12-28T09:00:00Z",
    "actor": {
      "name": "dependabot[bot]",
      "login": null,
      "avatar_url": null,
      "is_bot": true,
      "contributor_id": "git:bd5a8d6c673b"
    }
  },
  "cadence": {
    "unit": "week",
    "bucket_step": 1,
    "buckets": [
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
        "commits": 1,
        "authors": 1
      },
      {
        "start": "2024-12-23T00:00:00Z",
        "end": "2024-12-30T00:00:00Z",
        "commits": 1,
        "authors": 1
      }
    ]
  },
  "by_weekday": [
    0,
    1,
    0,
    0,
    2,
    1,
    0
  ],
  "active_branches": [
    {
      "name": "main",
      "oid": "894761a479fd7eae57b417d29f7c1cd472b350fb",
      "updated_at": "2024-12-28T09:00:00Z",
      "is_default": true
    },
    {
      "name": "feature",
      "oid": "73a03aaa60cb5266a2edff18e2932d456302bbc7",
      "updated_at": "2024-12-20T15:00:00Z",
      "is_default": false
    }
  ],
  "top_contributors": [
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
      "commits": 2,
      "share": 0.5,
      "first_commit_at": "2024-11-15T10:00:00Z",
      "last_commit_at": "2024-12-20T15:00:00Z",
      "is_bot": false,
      "emails_count": 1,
      "sample_commit_oid": "73a03aaa60cb5266a2edff18e2932d456302bbc7"
    },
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
      "share": 0.25,
      "first_commit_at": "2024-12-28T09:00:00Z",
      "last_commit_at": "2024-12-28T09:00:00Z",
      "is_bot": true,
      "emails_count": 1,
      "sample_commit_oid": "894761a479fd7eae57b417d29f7c1cd472b350fb"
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
      "share": 0.25,
      "first_commit_at": "2024-12-10T12:00:00Z",
      "last_commit_at": "2024-12-10T12:00:00Z",
      "is_bot": false,
      "emails_count": 1,
      "sample_commit_oid": "c4cfaf7603b2b57666eff57f0e6a7e621b006107"
    }
  ],
  "churn": {
    "state": "skipped",
    "files": null,
    "additions": null,
    "deletions": null,
    "exact": false,
    "reason": "not_requested"
  }
}
? 0
```

## Test: invalid window parameter returns HTTP 400

```console
$ metab api '/api/git/pulse?window=invalid' -C gitroot
api: /api/git/pulse?window=invalid
status: 400
{
  "error": "window must be one of: 24h, 7d, 30d, 90d, 1y, all",
  "code": "invalid_param",
  "param": "window"
}
Error: /api/git/pulse?window=invalid returned HTTP 400
? 1
```

## Test: per-commit `--numstat` bars (`/api/git/pulse/commits`)

```console
$ metab api '/api/git/pulse/commits?sync=1&now=1735689600' -C plainroot
api: /api/git/pulse/commits?sync=1&now=1735689600
status: 200
{
  "is_repo": false,
  "reason": "not_a_repo"
}
? 0
```

```console
$ metab api '/api/git/pulse/commits?window=30d&sync=1&now=1735689600' -C unbornroot
api: /api/git/pulse/commits?window=30d&sync=1&now=1735689600
status: 200
{
  "is_repo": true,
  "generation": "2e78d5cf99d61b81",
  "scope": "default",
  "window": "30d",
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
  "available": true,
  "reason": null,
  "total_commits": 0,
  "cap": 200,
  "commits": []
}
? 0
```

```console
$ metab api '/api/git/pulse/commits?window=30d&sync=1&now=1735689600' -C gitroot
api: /api/git/pulse/commits?window=30d&sync=1&now=1735689600
status: 200
{
  "is_repo": true,
  "generation": "0348ba2311d89228",
  "scope": "default",
  "window": "30d",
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
  "available": true,
  "reason": null,
  "total_commits": 2,
  "cap": 200,
  "commits": [
    {
      "oid": "c4cfaf7603b2b57666eff57f0e6a7e621b006107",
      "short_oid": "c4cfaf7",
      "authored_at": 1733832000,
      "committed_at": 1733832000,
      "subject": "add app",
      "author_name": "Bob",
      "contributor_id": "git:5ff860bf1190",
      "is_bot": false,
      "additions": 3,
      "deletions": 0,
      "files_changed": 1,
      "is_merge": false,
      "parent_count": 1,
      "merge_parent_oid": null,
      "pr_number": null
    },
    {
      "oid": "894761a479fd7eae57b417d29f7c1cd472b350fb",
      "short_oid": "894761a",
      "authored_at": 1735376400,
      "committed_at": 1735376400,
      "subject": "bump deps",
      "author_name": "dependabot[bot]",
      "contributor_id": "git:bd5a8d6c673b",
      "is_bot": true,
      "additions": 1,
      "deletions": 0,
      "files_changed": 1,
      "is_merge": false,
      "parent_count": 1,
      "merge_parent_oid": null,
      "pr_number": null
    }
  ]
}
? 0
```

```console
$ metab api '/api/git/pulse/commits?scope=all&sync=1&now=1735689600' -C gitroot
api: /api/git/pulse/commits?scope=all&sync=1&now=1735689600
status: 200
{
  "is_repo": true,
  "generation": "74845b3611fe5c68",
  "scope": "all",
  "window": "all",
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
  "available": true,
  "reason": null,
  "total_commits": 4,
  "cap": 200,
  "commits": [
    {
      "oid": "ee77372894787655567416ab23ec3da440015787",
      "short_oid": "ee77372",
      "authored_at": 1731664800,
      "committed_at": 1731664800,
      "subject": "initial commit",
      "author_name": "Alice",
      "contributor_id": "git:ff8d9819fc0e",
      "is_bot": false,
      "additions": 1,
      "deletions": 0,
      "files_changed": 1,
      "is_merge": false,
      "parent_count": 0,
      "merge_parent_oid": null,
      "pr_number": null
    },
    {
      "oid": "c4cfaf7603b2b57666eff57f0e6a7e621b006107",
      "short_oid": "c4cfaf7",
      "authored_at": 1733832000,
      "committed_at": 1733832000,
      "subject": "add app",
      "author_name": "Bob",
      "contributor_id": "git:5ff860bf1190",
      "is_bot": false,
      "additions": 3,
      "deletions": 0,
      "files_changed": 1,
      "is_merge": false,
      "parent_count": 1,
      "merge_parent_oid": null,
      "pr_number": null
    },
    {
      "oid": "73a03aaa60cb5266a2edff18e2932d456302bbc7",
      "short_oid": "73a03aa",
      "authored_at": 1734706800,
      "committed_at": 1734706800,
      "subject": "feature work",
      "author_name": "Alice",
      "contributor_id": "git:ff8d9819fc0e",
      "is_bot": false,
      "additions": 1,
      "deletions": 0,
      "files_changed": 1,
      "is_merge": false,
      "parent_count": 1,
      "merge_parent_oid": null,
      "pr_number": null
    },
    {
      "oid": "894761a479fd7eae57b417d29f7c1cd472b350fb",
      "short_oid": "894761a",
      "authored_at": 1735376400,
      "committed_at": 1735376400,
      "subject": "bump deps",
      "author_name": "dependabot[bot]",
      "contributor_id": "git:bd5a8d6c673b",
      "is_bot": true,
      "additions": 1,
      "deletions": 0,
      "files_changed": 1,
      "is_merge": false,
      "parent_count": 1,
      "merge_parent_oid": null,
      "pr_number": null
    }
  ]
}
? 0
```
