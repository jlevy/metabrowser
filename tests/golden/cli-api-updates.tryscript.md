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
  printf 'line1\nline2\n' > app.py &&
  git add app.py &&
  GIT_AUTHOR_NAME='Bob' GIT_AUTHOR_EMAIL='bob@example.com' GIT_COMMITTER_NAME='Bob' GIT_COMMITTER_EMAIL='bob@example.com' GIT_AUTHOR_DATE='2024-12-10T11:00:00Z' GIT_COMMITTER_DATE='2024-12-10T12:00:00Z' git commit -q -m 'add app' &&
  git checkout -q -b feature &&
  printf 'side branch\n' > feature.txt &&
  git add feature.txt &&
  GIT_AUTHOR_NAME='Alice' GIT_AUTHOR_EMAIL='alice@example.com' GIT_COMMITTER_NAME='Alice' GIT_COMMITTER_EMAIL='alice@example.com' GIT_AUTHOR_DATE='2024-12-20T15:00:00Z' GIT_COMMITTER_DATE='2024-12-20T15:00:00Z' git commit -q -m 'feature work' &&
  git checkout -q main &&
  printf 'pkg==1.0\n' > deps.txt &&
  git add deps.txt &&
  GIT_AUTHOR_NAME='dependabot[bot]' GIT_AUTHOR_EMAIL='49699333+dependabot[bot]@users.noreply.github.com' GIT_COMMITTER_NAME='dependabot[bot]' GIT_COMMITTER_EMAIL='49699333+dependabot[bot]@users.noreply.github.com' GIT_AUTHOR_DATE='2024-12-28T09:00:00Z' GIT_COMMITTER_DATE='2024-12-28T09:00:00Z' git commit -q -m 'bump deps' &&
  GIT_COMMITTER_NAME='Alice' GIT_COMMITTER_EMAIL='alice@example.com' GIT_COMMITTER_DATE='2024-12-28T09:30:00Z' git tag -a v1.0.0 -m 'Release v1.0.0'
---
# Golden Test: Unified Activity Composer (`/api/updates` and `/api/updates/item`)

`/api/updates` composes repository activity from core Git sources (`commits` and `refs`)
and lazily discovered provider sources into strictly ordered `Event/v1` and `Update/v1`
rows with pre-kind `counts_by_kind` and generation-pinned keyset cursors.
`/api/updates/item` resolves one event or clumped update by `(type, id)`. Every
identity, commit timestamp, tagger timestamp, and `now` query clock (`1735689600` =
`2025-01-01T00:00:00Z`) is pinned so hashes, generations, cursors, and contributor IDs
are literal.

## Test: plain folder returns empty unsupported envelope

```console
$ metab plainroot --api '/api/updates?window=30d&sync=1&now=1735689600'
api: /api/updates?window=30d&sync=1&now=1735689600
status: 200
{
  "rows": [],
  "next_after": null,
  "complete": true,
  "truncated": false,
  "generation": "525f08fc16f32b18",
  "is_repo": false,
  "window": "30d",
  "scope": "default",
  "sources": [
    {
      "id": "commits",
      "state": "unsupported",
      "covers_since": null,
      "reason": "not_a_repo"
    },
    {
      "id": "refs",
      "state": "unsupported",
      "covers_since": null,
      "reason": "not_a_repo"
    }
  ],
  "counts_by_kind": {},
  "bucket": null
}
? 0
```

## Test: unborn HEAD returns ready empty envelope

```console
$ metab unbornroot --api '/api/updates?window=30d&sync=1&now=1735689600'
api: /api/updates?window=30d&sync=1&now=1735689600
status: 200
{
  "rows": [],
  "next_after": null,
  "complete": true,
  "truncated": false,
  "generation": "9b1eb9c776780aab",
  "is_repo": true,
  "window": "30d",
  "scope": "default",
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
    }
  ],
  "counts_by_kind": {},
  "bucket": null
}
? 0
```

## Test: default 30d window feed on default branch

```console
$ metab gitroot --api '/api/updates?window=30d&scope=default&sync=1&now=1735689600'
api: /api/updates?window=30d&scope=default&sync=1&now=1735689600
status: 200
{
  "rows": [
    {
      "type": "event",
      "id": "ref/refs/tags/v1.0.0/tag-created@2024-12-28T09:30:00Z",
      "href": "/commit/0b9d9a0ad262d019c13f2fe86bbd59a9bc8f5787",
      "title": "Tag v1.0.0",
      "updated_at": "2024-12-28T09:30:00Z",
      "actor": {
        "name": "Alice",
        "login": null,
        "avatar_url": null,
        "is_bot": false,
        "contributor_id": "git:ff8d9819fc0e"
      },
      "kind": "tag-created",
      "subject": {
        "type": "ref",
        "id": "refs/tags/v1.0.0",
        "parent": null
      },
      "detail": {
        "ref": "refs/tags/v1.0.0",
        "tag_name": "v1.0.0",
        "oid": "0b9d9a0ad262d019c13f2fe86bbd59a9bc8f5787",
        "short_id": "0b9d9a0"
      }
    },
    {
      "type": "event",
      "id": "commit/0b9d9a0ad262d019c13f2fe86bbd59a9bc8f5787/commit@2024-12-28T09:00:00Z",
      "href": "/commit/0b9d9a0ad262d019c13f2fe86bbd59a9bc8f5787",
      "title": "bump deps",
      "updated_at": "2024-12-28T09:00:00Z",
      "actor": {
        "name": "dependabot[bot]",
        "login": null,
        "avatar_url": null,
        "is_bot": true,
        "contributor_id": "git:bd5a8d6c673b"
      },
      "kind": "commit",
      "subject": {
        "type": "commit",
        "id": "0b9d9a0ad262d019c13f2fe86bbd59a9bc8f5787",
        "parent": null
      },
      "detail": {
        "short_id": "0b9d9a0",
        "authored_at": "2024-12-28T09:00:00Z",
        "is_merge": false
      }
    },
    {
      "type": "event",
      "id": "ref/refs/heads/feature/ref-moved@2024-12-20T15:00:00Z",
      "href": "/commit/9c7d7117befc9bb9960dd0723019d6965d1db39c",
      "title": "Branch feature updated",
      "updated_at": "2024-12-20T15:00:00Z",
      "actor": {
        "name": "Alice",
        "login": null,
        "avatar_url": null,
        "is_bot": false,
        "contributor_id": "git:ff8d9819fc0e"
      },
      "kind": "ref-moved",
      "subject": {
        "type": "ref",
        "id": "refs/heads/feature",
        "parent": null
      },
      "detail": {
        "ref": "refs/heads/feature",
        "branch": "feature",
        "oid": "9c7d7117befc9bb9960dd0723019d6965d1db39c",
        "short_id": "9c7d711"
      }
    },
    {
      "type": "event",
      "id": "commit/a512bbc7c045afea6ad6aea00efdff6c1faeeb12/commit@2024-12-10T12:00:00Z",
      "href": "/commit/a512bbc7c045afea6ad6aea00efdff6c1faeeb12",
      "title": "add app",
      "updated_at": "2024-12-10T12:00:00Z",
      "actor": {
        "name": "Bob",
        "login": null,
        "avatar_url": null,
        "is_bot": false,
        "contributor_id": "git:5ff860bf1190"
      },
      "kind": "commit",
      "subject": {
        "type": "commit",
        "id": "a512bbc7c045afea6ad6aea00efdff6c1faeeb12",
        "parent": null
      },
      "detail": {
        "short_id": "a512bbc",
        "authored_at": "2024-12-10T11:00:00Z",
        "is_merge": false
      }
    }
  ],
  "next_after": null,
  "complete": true,
  "truncated": false,
  "generation": "35f6ae1a60102a57",
  "is_repo": true,
  "window": "30d",
  "scope": "default",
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
    }
  ],
  "counts_by_kind": {
    "commit": 2,
    "ref-moved": 1,
    "tag-created": 1
  },
  "bucket": null
}
? 0
```

## Test: kinds filter narrows rows while preserving pre-kind counts_by_kind

```console
$ metab gitroot --api '/api/updates?window=30d&scope=default&kinds=tag-created&sync=1&now=1735689600'
api: /api/updates?window=30d&scope=default&kinds=tag-created&sync=1&now=1735689600
status: 200
{
  "rows": [
    {
      "type": "event",
      "id": "ref/refs/tags/v1.0.0/tag-created@2024-12-28T09:30:00Z",
      "href": "/commit/0b9d9a0ad262d019c13f2fe86bbd59a9bc8f5787",
      "title": "Tag v1.0.0",
      "updated_at": "2024-12-28T09:30:00Z",
      "actor": {
        "name": "Alice",
        "login": null,
        "avatar_url": null,
        "is_bot": false,
        "contributor_id": "git:ff8d9819fc0e"
      },
      "kind": "tag-created",
      "subject": {
        "type": "ref",
        "id": "refs/tags/v1.0.0",
        "parent": null
      },
      "detail": {
        "ref": "refs/tags/v1.0.0",
        "tag_name": "v1.0.0",
        "oid": "0b9d9a0ad262d019c13f2fe86bbd59a9bc8f5787",
        "short_id": "0b9d9a0"
      }
    }
  ],
  "next_after": null,
  "complete": true,
  "truncated": false,
  "generation": "646242603b9e208d",
  "is_repo": true,
  "window": "30d",
  "scope": "default",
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
    }
  ],
  "counts_by_kind": {
    "commit": 2,
    "ref-moved": 1,
    "tag-created": 1
  },
  "bucket": null
}
? 0
```

## Test: all-time all-branches scope with actor filter

```console
$ metab gitroot --api '/api/updates?window=all&scope=all&actor=git:5ff860bf1190&sync=1&now=1735689600'
api: /api/updates?window=all&scope=all&actor=git:5ff860bf1190&sync=1&now=1735689600
status: 200
{
  "rows": [
    {
      "type": "event",
      "id": "commit/a512bbc7c045afea6ad6aea00efdff6c1faeeb12/commit@2024-12-10T12:00:00Z",
      "href": "/commit/a512bbc7c045afea6ad6aea00efdff6c1faeeb12",
      "title": "add app",
      "updated_at": "2024-12-10T12:00:00Z",
      "actor": {
        "name": "Bob",
        "login": null,
        "avatar_url": null,
        "is_bot": false,
        "contributor_id": "git:5ff860bf1190"
      },
      "kind": "commit",
      "subject": {
        "type": "commit",
        "id": "a512bbc7c045afea6ad6aea00efdff6c1faeeb12",
        "parent": null
      },
      "detail": {
        "short_id": "a512bbc",
        "authored_at": "2024-12-10T11:00:00Z",
        "is_merge": false
      }
    }
  ],
  "next_after": null,
  "complete": true,
  "truncated": false,
  "generation": "41551eaf6ce2a577",
  "is_repo": true,
  "window": "all",
  "scope": "all",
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
    }
  ],
  "counts_by_kind": {
    "commit": 1
  },
  "bucket": null
}
? 0
```

## Test: half-open bucket narrowing

```console
$ metab gitroot --api '/api/updates?bucket_start=2024-12-10T12:00:00Z&bucket_end=2024-12-11T00:00:00Z&sync=1&now=1735689600'
api: /api/updates?bucket_start=2024-12-10T12:00:00Z&bucket_end=2024-12-11T00:00:00Z&sync=1&now=1735689600
status: 200
{
  "rows": [
    {
      "type": "event",
      "id": "commit/a512bbc7c045afea6ad6aea00efdff6c1faeeb12/commit@2024-12-10T12:00:00Z",
      "href": "/commit/a512bbc7c045afea6ad6aea00efdff6c1faeeb12",
      "title": "add app",
      "updated_at": "2024-12-10T12:00:00Z",
      "actor": {
        "name": "Bob",
        "login": null,
        "avatar_url": null,
        "is_bot": false,
        "contributor_id": "git:5ff860bf1190"
      },
      "kind": "commit",
      "subject": {
        "type": "commit",
        "id": "a512bbc7c045afea6ad6aea00efdff6c1faeeb12",
        "parent": null
      },
      "detail": {
        "short_id": "a512bbc",
        "authored_at": "2024-12-10T11:00:00Z",
        "is_merge": false
      }
    }
  ],
  "next_after": null,
  "complete": true,
  "truncated": false,
  "generation": "192da472565d227d",
  "is_repo": true,
  "window": "30d",
  "scope": "default",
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
    }
  ],
  "counts_by_kind": {
    "commit": 1
  },
  "bucket": {
    "start": "2024-12-10T12:00:00Z",
    "end": "2024-12-11T00:00:00Z"
  }
}
? 0
```

## Test: keyset pagination with limit=2

```console
$ metab gitroot --api '/api/updates?window=30d&scope=default&limit=2&sync=1&now=1735689600'
api: /api/updates?window=30d&scope=default&limit=2&sync=1&now=1735689600
status: 200
{
  "rows": [
    {
      "type": "event",
      "id": "ref/refs/tags/v1.0.0/tag-created@2024-12-28T09:30:00Z",
      "href": "/commit/0b9d9a0ad262d019c13f2fe86bbd59a9bc8f5787",
      "title": "Tag v1.0.0",
      "updated_at": "2024-12-28T09:30:00Z",
      "actor": {
        "name": "Alice",
        "login": null,
        "avatar_url": null,
        "is_bot": false,
        "contributor_id": "git:ff8d9819fc0e"
      },
      "kind": "tag-created",
      "subject": {
        "type": "ref",
        "id": "refs/tags/v1.0.0",
        "parent": null
      },
      "detail": {
        "ref": "refs/tags/v1.0.0",
        "tag_name": "v1.0.0",
        "oid": "0b9d9a0ad262d019c13f2fe86bbd59a9bc8f5787",
        "short_id": "0b9d9a0"
      }
    },
    {
      "type": "event",
      "id": "commit/0b9d9a0ad262d019c13f2fe86bbd59a9bc8f5787/commit@2024-12-28T09:00:00Z",
      "href": "/commit/0b9d9a0ad262d019c13f2fe86bbd59a9bc8f5787",
      "title": "bump deps",
      "updated_at": "2024-12-28T09:00:00Z",
      "actor": {
        "name": "dependabot[bot]",
        "login": null,
        "avatar_url": null,
        "is_bot": true,
        "contributor_id": "git:bd5a8d6c673b"
      },
      "kind": "commit",
      "subject": {
        "type": "commit",
        "id": "0b9d9a0ad262d019c13f2fe86bbd59a9bc8f5787",
        "parent": null
      },
      "detail": {
        "short_id": "0b9d9a0",
        "authored_at": "2024-12-28T09:00:00Z",
        "is_merge": false
      }
    }
  ],
  "next_after": "v1:35f6ae1a60102a57:WyIyMDI0LTEyLTI4VDA5OjAwOjAwWiIsImV2ZW50IiwiY29tbWl0LzBiOWQ5YTBhZDI2MmQwMTljMTNmMmZlODZiYmQ1OWE5YmM4ZjU3ODcvY29tbWl0QDIwMjQtMTItMjhUMDk6MDA6MDBaIl0",
  "complete": true,
  "truncated": false,
  "generation": "35f6ae1a60102a57",
  "is_repo": true,
  "window": "30d",
  "scope": "default",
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
    }
  ],
  "counts_by_kind": {
    "commit": 2,
    "ref-moved": 1,
    "tag-created": 1
  },
  "bucket": null
}
? 0
```

```console
$ metab gitroot --api '/api/updates?window=30d&scope=default&limit=2&after=v1:35f6ae1a60102a57:WyIyMDI0LTEyLTI4VDA5OjAwOjAwWiIsImV2ZW50IiwiY29tbWl0LzBiOWQ5YTBhZDI2MmQwMTljMTNmMmZlODZiYmQ1OWE5YmM4ZjU3ODcvY29tbWl0QDIwMjQtMTItMjhUMDk6MDA6MDBaIl0&sync=1&now=1735689600'
api: /api/updates?window=30d&scope=default&limit=2&after=v1:35f6ae1a60102a57:WyIyMDI0LTEyLTI4VDA5OjAwOjAwWiIsImV2ZW50IiwiY29tbWl0LzBiOWQ5YTBhZDI2MmQwMTljMTNmMmZlODZiYmQ1OWE5YmM4ZjU3ODcvY29tbWl0QDIwMjQtMTItMjhUMDk6MDA6MDBaIl0&sync=1&now=1735689600
status: 200
{
  "rows": [
    {
      "type": "event",
      "id": "ref/refs/heads/feature/ref-moved@2024-12-20T15:00:00Z",
      "href": "/commit/9c7d7117befc9bb9960dd0723019d6965d1db39c",
      "title": "Branch feature updated",
      "updated_at": "2024-12-20T15:00:00Z",
      "actor": {
        "name": "Alice",
        "login": null,
        "avatar_url": null,
        "is_bot": false,
        "contributor_id": "git:ff8d9819fc0e"
      },
      "kind": "ref-moved",
      "subject": {
        "type": "ref",
        "id": "refs/heads/feature",
        "parent": null
      },
      "detail": {
        "ref": "refs/heads/feature",
        "branch": "feature",
        "oid": "9c7d7117befc9bb9960dd0723019d6965d1db39c",
        "short_id": "9c7d711"
      }
    },
    {
      "type": "event",
      "id": "commit/a512bbc7c045afea6ad6aea00efdff6c1faeeb12/commit@2024-12-10T12:00:00Z",
      "href": "/commit/a512bbc7c045afea6ad6aea00efdff6c1faeeb12",
      "title": "add app",
      "updated_at": "2024-12-10T12:00:00Z",
      "actor": {
        "name": "Bob",
        "login": null,
        "avatar_url": null,
        "is_bot": false,
        "contributor_id": "git:5ff860bf1190"
      },
      "kind": "commit",
      "subject": {
        "type": "commit",
        "id": "a512bbc7c045afea6ad6aea00efdff6c1faeeb12",
        "parent": null
      },
      "detail": {
        "short_id": "a512bbc",
        "authored_at": "2024-12-10T11:00:00Z",
        "is_merge": false
      }
    }
  ],
  "next_after": null,
  "complete": true,
  "truncated": false,
  "generation": "35f6ae1a60102a57",
  "is_repo": true,
  "window": "30d",
  "scope": "default",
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
    }
  ],
  "counts_by_kind": {
    "commit": 2,
    "ref-moved": 1,
    "tag-created": 1
  },
  "bucket": null
}
? 0
```

## Test: single item lookup returns 200 for existing event and 404 for absent id

```console
$ metab gitroot --api '/api/updates/item?type=event&id=ref/refs/tags/v1.0.0/tag-created@2024-12-28T09:30:00Z&now=1735689600'
api: /api/updates/item?type=event&id=ref/refs/tags/v1.0.0/tag-created@2024-12-28T09:30:00Z&now=1735689600
status: 200
{
  "is_repo": true,
  "generation": "44d8609489422d04",
  "item": {
    "type": "event",
    "id": "ref/refs/tags/v1.0.0/tag-created@2024-12-28T09:30:00Z",
    "href": "/commit/0b9d9a0ad262d019c13f2fe86bbd59a9bc8f5787",
    "title": "Tag v1.0.0",
    "updated_at": "2024-12-28T09:30:00Z",
    "actor": {
      "name": "Alice",
      "login": null,
      "avatar_url": null,
      "is_bot": false,
      "contributor_id": "git:ff8d9819fc0e"
    },
    "kind": "tag-created",
    "subject": {
      "type": "ref",
      "id": "refs/tags/v1.0.0",
      "parent": null
    },
    "detail": {
      "ref": "refs/tags/v1.0.0",
      "tag_name": "v1.0.0",
      "oid": "0b9d9a0ad262d019c13f2fe86bbd59a9bc8f5787",
      "short_id": "0b9d9a0"
    }
  },
  "member_summaries": []
}
? 0
```

```console
$ metab gitroot --api '/api/updates/item?type=event&id=ref/refs/tags/missing/tag-created@2024-12-28T09:30:00Z&now=1735689600'
api: /api/updates/item?type=event&id=ref/refs/tags/missing/tag-created@2024-12-28T09:30:00Z&now=1735689600
status: 404
{
  "error": "update item not found",
  "code": "update_item_not_found"
}
Error: /api/updates/item?type=event&id=ref/refs/tags/missing/tag-created@2024-12-28T09:30:00Z&now=1735689600 returned HTTP 404
? 1
```

## Test: malformed cursor returns 400 invalid_param

```console
$ metab gitroot --api '/api/updates?after=not-a-valid-cursor&now=1735689600'
api: /api/updates?after=not-a-valid-cursor&now=1735689600
status: 400
{
  "error": "invalid cursor",
  "code": "invalid_param",
  "param": "after"
}
Error: /api/updates?after=not-a-valid-cursor&now=1735689600 returned HTTP 400
? 1
```

## Test: stale generation cursor returns 409 updates_stale

```console
$ metab gitroot --api '/api/updates?window=30d&scope=default&after=v1:0000000000000000:WyIyMDI0LTEyLTI4VDA5OjAwOjAwWiIsImV2ZW50IiwiY29tbWl0LzBiOWQ5YTBhZDI2MmQwMTljMTNmMmZlODZiYmQ1OWE5YmM4ZjU3ODcvY29tbWl0QDIwMjQtMTItMjhUMDk6MDA6MDBaIl0&now=1735689600'
api: /api/updates?window=30d&scope=default&after=v1:0000000000000000:WyIyMDI0LTEyLTI4VDA5OjAwOjAwWiIsImV2ZW50IiwiY29tbWl0LzBiOWQ5YTBhZDI2MmQwMTljMTNmMmZlODZiYmQ1OWE5YmM4ZjU3ODcvY29tbWl0QDIwMjQtMTItMjhUMDk6MDA6MDBaIl0&now=1735689600
status: 409
{
  "error": "updates changed; refresh required",
  "code": "updates_stale"
}
Error: /api/updates?window=30d&scope=default&after=v1:0000000000000000:WyIyMDI0LTEyLTI4VDA5OjAwOjAwWiIsImV2ZW50IiwiY29tbWl0LzBiOWQ5YTBhZDI2MmQwMTljMTNmMmZlODZiYmQ1OWE5YmM4ZjU3ODcvY29tbWl0QDIwMjQtMTItMjhUMDk6MDA6MDBaIl0&now=1735689600 returned HTTP 409
? 1
```
