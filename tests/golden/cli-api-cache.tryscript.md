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
  --project "$TRYSCRIPT_TEST_DIR/../.." python "$TRYSCRIPT_TEST_DIR/../cache_home_fixture.py" .
  > fixture.log 2>&1
---
# Golden tests: repository cache state through `--api`

The `/api/cache/` routes are how persisted cache state is asserted: layout and config
formats, source and store identity, alias generations, publication state, and abandoned
staging.
They report logical state only, never a cache path, a pack file, a Git internal,
or the application home itself.

`tests/cache_home_fixture.py` builds every home below the sandbox with the production
writers: `ensure_home` and `migrate_layout`, and staged publication under the owning
locks. Addresses, versions, and timestamps are fixed, so identities, slugs, and records
are asserted literally.

Each command names its home with `METABROWSER_CACHE_DIR`, because the routes resolve the
home per request.
`root` is an empty directory to serve; the cache routes do not read it.

## Test: a missing home is an answer, not an error

```console
$ METABROWSER_CONFIG_DIR=$PWD/config METABROWSER_CACHE_DIR=$PWD/missing metab api /api/cache/layout -C root
api: /api/cache/layout
status: 200
{
  "home": "absent",
  "supported_format": "f04",
  "state": "absent",
  "layout": null,
  "config": {
    "format": "f01",
    "written_by": "0.11.0",
    "upgrades": []
  },
  "reclamation": null
}
? 0
```

```console
$ METABROWSER_CONFIG_DIR=$PWD/config METABROWSER_CACHE_DIR=$PWD/missing metab api /api/cache/sources -C root
api: /api/cache/sources
status: 200
{
  "home": "absent",
  "layout_format": null,
  "sources": [],
  "unrecognized_entries": 0,
  "limit": 25,
  "next_after": null
}
? 0
```

## Test: an empty cache has a current layout and nothing in it

```console
$ METABROWSER_CONFIG_DIR=$PWD/config METABROWSER_CACHE_DIR=$PWD/empty metab api /api/cache/layout -C root
api: /api/cache/layout
status: 200
{
  "home": "present",
  "supported_format": "f04",
  "state": "current",
  "layout": {
    "format": "f04",
    "created_by": "0.11.0"
  },
  "config": {
    "format": "f01",
    "written_by": "0.11.0",
    "upgrades": []
  },
  "reclamation": {
    "staging_entries": 0
  }
}
? 0
```

```console
$ METABROWSER_CONFIG_DIR=$PWD/config METABROWSER_CACHE_DIR=$PWD/empty metab api /api/cache/stores -C root
api: /api/cache/stores
status: 200
{
  "home": "present",
  "layout_format": "f04",
  "stores": [],
  "unrecognized_entries": 0,
  "limit": 25,
  "next_after": null
}
? 0
```

## Test: abandoned staging on a populated cache

The populated home has two flask sources, one over HTTPS and one over SSH, aliasing one
store; the SSH alias was repointed once, so it is at generation 2. click’s acquisition
published its store and source but not its alias.
An interrupted acquisition left one staging entry for the next sweep.

```console
$ METABROWSER_CONFIG_DIR=$PWD/config METABROWSER_CACHE_DIR=$PWD/populated metab api /api/cache/layout -C root
api: /api/cache/layout
status: 200
{
  "home": "present",
  "supported_format": "f04",
  "state": "current",
  "layout": {
    "format": "f04",
    "created_by": "0.11.0"
  },
  "config": {
    "format": "f01",
    "written_by": "0.11.0",
    "upgrades": []
  },
  "reclamation": {
    "staging_entries": 1
  }
}
? 0
```

## Test: sources with their identity, alias generation, and publication

```console
$ METABROWSER_CONFIG_DIR=$PWD/config METABROWSER_CACHE_DIR=$PWD/populated metab api /api/cache/sources -C root
api: /api/cache/sources
status: 200
{
  "home": "present",
  "layout_format": "f04",
  "sources": [
    {
      "slug": "github-com-pallets-click-gpnozfvu34k",
      "publication": "unattached",
      "identity": {
        "id": "sha256:76d8973c8c6c75bf3de6ea688ad89b5990a44d85a3e0d203fd4c44e24b109c46",
        "display_url": "https://github.com/pallets/click",
        "clone_url": "https://github.com/pallets/click",
        "transport": "https",
        "created_at": "2026-09-17T12:00:00Z"
      },
      "alias": null,
      "state": null,
      "problems": []
    },
    {
      "slug": "github-com-pallets-flask-gga4r9z0oe0",
      "publication": "published",
      "identity": {
        "id": "sha256:74fe6e07e4b9e366cbfea79bdb0f6051ae58c0742e1a6748ba6c9dea86b1e231",
        "display_url": "git@github.com:pallets/flask.git",
        "clone_url": "git@github.com:pallets/flask.git",
        "transport": "ssh",
        "created_at": "2026-09-17T12:00:00Z"
      },
      "alias": {
        "store_id": "sha256:4c2d8559cb0179baca3afa2f633e1cfd7271b82e4fb7f0c451dfa9354aa70aff",
        "generation": 2,
        "updated_at": "2026-09-17T12:10:00Z"
      },
      "state": null,
      "problems": []
    },
    {
      "slug": "github-com-pallets-flask-wl2qiw4376x",
      "publication": "published",
      "identity": {
        "id": "sha256:e7b7fe0ffe8a446772b8a863f51222c90d256e511e1a4da3daec599735962fa9",
        "display_url": "https://github.com/pallets/flask",
        "clone_url": "https://github.com/pallets/flask",
        "transport": "https",
        "created_at": "2026-09-17T12:00:00Z"
      },
      "alias": {
        "store_id": "sha256:4c2d8559cb0179baca3afa2f633e1cfd7271b82e4fb7f0c451dfa9354aa70aff",
        "generation": 1,
        "updated_at": "2026-09-17T12:00:06Z"
      },
      "state": {
        "last_opened_at": "2026-09-17T12:30:00Z"
      },
      "problems": []
    }
  ],
  "unrecognized_entries": 0,
  "limit": 25,
  "next_after": null
}
? 0
```

## Test: stores with the aliases that name them

The flask store is referenced by both sources.
click’s store is unreferenced, which is what makes it reclaimable.

```console
$ METABROWSER_CONFIG_DIR=$PWD/config METABROWSER_CACHE_DIR=$PWD/populated metab api /api/cache/stores -C root
api: /api/cache/stores
status: 200
{
  "home": "present",
  "layout_format": "f04",
  "stores": [
    {
      "key": "github-com-pallets-click-rj1vthi8bez",
      "id": "sha256:c3c36fb283ea2c90a566bfb072d621839b3940b93ef33c8a53b8d4e120dc22bf",
      "publication": "published",
      "mode": "full",
      "lender": null,
      "identity": {
        "created_at": "2026-09-17T12:00:00Z",
        "acquisition": {
          "git_version": "2.50.1",
          "object_format": "sha1"
        }
      },
      "state": {
        "default_remote_ref": null,
        "default_revision": null,
        "last_fetch_at": "2026-09-17T12:00:05Z",
        "last_operation": {
          "kind": "acquire",
          "outcome": "succeeded",
          "at": "2026-09-17T12:00:05Z"
        }
      },
      "problems": [],
      "referenced_by": [],
      "reference_state": "unreferenced"
    },
    {
      "key": "github-com-pallets-flask-apnenfl1h0x",
      "id": "sha256:4c2d8559cb0179baca3afa2f633e1cfd7271b82e4fb7f0c451dfa9354aa70aff",
      "publication": "published",
      "mode": "full",
      "lender": null,
      "identity": {
        "created_at": "2026-09-17T12:00:00Z",
        "acquisition": {
          "git_version": "2.50.1",
          "object_format": "sha1"
        }
      },
      "state": {
        "default_remote_ref": "refs/remotes/origin/trunk",
        "default_revision": "5f4c1a2e8b0d9c7e6a5f4b3c2d1e0f9a8b7c6d5e",
        "last_fetch_at": "2026-09-17T12:00:05Z",
        "last_operation": {
          "kind": "acquire",
          "outcome": "succeeded",
          "at": "2026-09-17T12:00:05Z"
        }
      },
      "problems": [],
      "referenced_by": [
        {
          "slug": "github-com-pallets-flask-gga4r9z0oe0",
          "generation": 2
        },
        {
          "slug": "github-com-pallets-flask-wl2qiw4376x",
          "generation": 1
        }
      ],
      "reference_state": "referenced"
    }
  ],
  "unrecognized_entries": 0,
  "limit": 25,
  "next_after": null
}
? 0
```

## Test: one source with its recency and its store’s head

```console
$ METABROWSER_CONFIG_DIR=$PWD/config METABROWSER_CACHE_DIR=$PWD/populated metab api /api/cache/source/github-com-pallets-flask-wl2qiw4376x -C root
api: /api/cache/source/github-com-pallets-flask-wl2qiw4376x
status: 200
{
  "home": "present",
  "layout_format": "f04",
  "source": {
    "slug": "github-com-pallets-flask-wl2qiw4376x",
    "publication": "published",
    "identity": {
      "id": "sha256:e7b7fe0ffe8a446772b8a863f51222c90d256e511e1a4da3daec599735962fa9",
      "display_url": "https://github.com/pallets/flask",
      "clone_url": "https://github.com/pallets/flask",
      "transport": "https",
      "created_at": "2026-09-17T12:00:00Z"
    },
    "alias": {
      "store_id": "sha256:4c2d8559cb0179baca3afa2f633e1cfd7271b82e4fb7f0c451dfa9354aa70aff",
      "generation": 1,
      "updated_at": "2026-09-17T12:00:06Z"
    },
    "state": {
      "last_opened_at": "2026-09-17T12:30:00Z"
    },
    "problems": [],
    "store": {
      "key": "github-com-pallets-flask-apnenfl1h0x",
      "id": "sha256:4c2d8559cb0179baca3afa2f633e1cfd7271b82e4fb7f0c451dfa9354aa70aff",
      "publication": "published",
      "mode": "full",
      "lender": null,
      "identity": {
        "created_at": "2026-09-17T12:00:00Z",
        "acquisition": {
          "git_version": "2.50.1",
          "object_format": "sha1"
        }
      },
      "state": {
        "default_remote_ref": "refs/remotes/origin/trunk",
        "default_revision": "5f4c1a2e8b0d9c7e6a5f4b3c2d1e0f9a8b7c6d5e",
        "last_fetch_at": "2026-09-17T12:00:05Z",
        "last_operation": {
          "kind": "acquire",
          "outcome": "succeeded",
          "at": "2026-09-17T12:00:05Z"
        }
      },
      "problems": []
    }
  }
}
? 0
```

## Test: pages follow slug order

```console
$ METABROWSER_CONFIG_DIR=$PWD/config METABROWSER_CACHE_DIR=$PWD/populated metab api '/api/cache/sources?limit=2' -C root
api: /api/cache/sources?limit=2
status: 200
{
  "home": "present",
  "layout_format": "f04",
  "sources": [
    {
      "slug": "github-com-pallets-click-gpnozfvu34k",
      "publication": "unattached",
      "identity": {
        "id": "sha256:76d8973c8c6c75bf3de6ea688ad89b5990a44d85a3e0d203fd4c44e24b109c46",
        "display_url": "https://github.com/pallets/click",
        "clone_url": "https://github.com/pallets/click",
        "transport": "https",
        "created_at": "2026-09-17T12:00:00Z"
      },
      "alias": null,
      "state": null,
      "problems": []
    },
    {
      "slug": "github-com-pallets-flask-gga4r9z0oe0",
      "publication": "published",
      "identity": {
        "id": "sha256:74fe6e07e4b9e366cbfea79bdb0f6051ae58c0742e1a6748ba6c9dea86b1e231",
        "display_url": "git@github.com:pallets/flask.git",
        "clone_url": "git@github.com:pallets/flask.git",
        "transport": "ssh",
        "created_at": "2026-09-17T12:00:00Z"
      },
      "alias": {
        "store_id": "sha256:4c2d8559cb0179baca3afa2f633e1cfd7271b82e4fb7f0c451dfa9354aa70aff",
        "generation": 2,
        "updated_at": "2026-09-17T12:10:00Z"
      },
      "state": null,
      "problems": []
    }
  ],
  "unrecognized_entries": 0,
  "limit": 2,
  "next_after": "github-com-pallets-flask-gga4r9z0oe0"
}
? 0
```

## Test: direct `?url=` lookups normalize inputs, respect `limit`, and refuse invalid filters

Repeatable `url` filters resolve normalized Git URLs directly without scanning
`sources/`. Uncached URLs are omitted, an omitted `limit` defaults to `MAX_URL_FILTERS`
(64), an explicit `limit` truncates in slug order, and non-Git URLs or combining `url`
with `after` return HTTP 400 `invalid_parameter`.

```console
$ METABROWSER_CONFIG_DIR=$PWD/config METABROWSER_CACHE_DIR=$PWD/populated metab api '/api/cache/sources?url=https://github.com/Pallets/Flask.git&url=https://github.com/pallets/click&url=https://github.com/octo/absent' -C root
api: /api/cache/sources?url=https://github.com/Pallets/Flask.git&url=https://github.com/pallets/click&url=https://github.com/octo/absent
status: 200
{
  "home": "present",
  "layout_format": "f04",
  "sources": [
    {
      "slug": "github-com-pallets-click-gpnozfvu34k",
      "publication": "unattached",
      "identity": {
        "id": "sha256:76d8973c8c6c75bf3de6ea688ad89b5990a44d85a3e0d203fd4c44e24b109c46",
        "display_url": "https://github.com/pallets/click",
        "clone_url": "https://github.com/pallets/click",
        "transport": "https",
        "created_at": "2026-09-17T12:00:00Z"
      },
      "alias": null,
      "state": null,
      "problems": []
    },
    {
      "slug": "github-com-pallets-flask-wl2qiw4376x",
      "publication": "published",
      "identity": {
        "id": "sha256:e7b7fe0ffe8a446772b8a863f51222c90d256e511e1a4da3daec599735962fa9",
        "display_url": "https://github.com/pallets/flask",
        "clone_url": "https://github.com/pallets/flask",
        "transport": "https",
        "created_at": "2026-09-17T12:00:00Z"
      },
      "alias": {
        "store_id": "sha256:4c2d8559cb0179baca3afa2f633e1cfd7271b82e4fb7f0c451dfa9354aa70aff",
        "generation": 1,
        "updated_at": "2026-09-17T12:00:06Z"
      },
      "state": {
        "last_opened_at": "2026-09-17T12:30:00Z"
      },
      "problems": []
    }
  ],
  "unrecognized_entries": 0,
  "limit": 64,
  "next_after": null
}
? 0
```

```console
$ METABROWSER_CONFIG_DIR=$PWD/config METABROWSER_CACHE_DIR=$PWD/populated metab api '/api/cache/sources?url=https://github.com/pallets/flask&url=https://github.com/pallets/click&limit=1' -C root
api: /api/cache/sources?url=https://github.com/pallets/flask&url=https://github.com/pallets/click&limit=1
status: 200
{
  "home": "present",
  "layout_format": "f04",
  "sources": [
    {
      "slug": "github-com-pallets-click-gpnozfvu34k",
      "publication": "unattached",
      "identity": {
        "id": "sha256:76d8973c8c6c75bf3de6ea688ad89b5990a44d85a3e0d203fd4c44e24b109c46",
        "display_url": "https://github.com/pallets/click",
        "clone_url": "https://github.com/pallets/click",
        "transport": "https",
        "created_at": "2026-09-17T12:00:00Z"
      },
      "alias": null,
      "state": null,
      "problems": []
    }
  ],
  "unrecognized_entries": 0,
  "limit": 1,
  "next_after": null
}
? 0
```

```console
$ METABROWSER_CONFIG_DIR=$PWD/config METABROWSER_CACHE_DIR=$PWD/populated metab api '/api/cache/sources?url=not-a-repo-url' -C root
api: /api/cache/sources?url=not-a-repo-url
status: 400
{
  "error": "Each url filter must be a valid Git repository URL.",
  "code": "invalid_parameter"
}
Error: /api/cache/sources?url=not-a-repo-url returned HTTP 400
? 1
```

```console
$ METABROWSER_CONFIG_DIR=$PWD/config METABROWSER_CACHE_DIR=$PWD/populated metab api '/api/cache/sources?url=https://github.com/pallets/flask&after=github-com-pallets-click-gpnozfvu34k' -C root
api: /api/cache/sources?url=https://github.com/pallets/flask&after=github-com-pallets-click-gpnozfvu34k
status: 400
{
  "error": "after cannot be combined with url.",
  "code": "invalid_parameter"
}
Error: /api/cache/sources?url=https://github.com/pallets/flask&after=github-com-pallets-click-gpnozfvu34k returned HTTP 400
? 1
```

## Test: a newer home is refused before any entry is read

```console
$ METABROWSER_CONFIG_DIR=$PWD/config METABROWSER_CACHE_DIR=$PWD/future metab api /api/cache/sources -C root
api: /api/cache/sources
status: 409
{
  "error": "This Metabrowser cache directory uses format f05, and this release reads formats up to f04. Upgrade Metabrowser. For an unpinned PyPI install managed by uv, run 'uv tool upgrade metabrowser'. For a pinned install, repeat the install command with a compatible version. If only a development build supports the newer format, use that build. To keep this CLI, set METABROWSER_CACHE_DIR to a separate directory.",
  "code": "future_format",
  "found": "f05",
  "supported": "f04"
}
Error: /api/cache/sources returned HTTP 409
? 1
```

## Test: a home other users can read is refused without naming it

```console
$ METABROWSER_CONFIG_DIR=$PWD/config METABROWSER_CACHE_DIR=$PWD/shared metab api /api/cache/layout -C root
api: /api/cache/layout
status: 409
{
  "error": "The Metabrowser storage directory is accessible to other users (mode 0755). Run chmod 700 on it, or set the applicable override (METABROWSER_CACHE_DIR or METABROWSER_CONFIG_DIR) to a private directory you own.",
  "code": "home_not_private",
  "location": "home",
  "violation": "permissive"
}
Error: /api/cache/layout returned HTTP 409
? 1
```

## Test: damaged entries are reported beside the readable ones

The damaged home is the populated one with four more sources, each entry damaged a
different way after the production writers published it:

- click: `source.yml` fails validation, and holds a credential the report must not
  quote;
- flask over SSH: `store-alias.yml` is not an alias record;
- flask over HTTPS: `state.yml` is not a state record;
- itsdangerous: the entry’s directory is readable by its group;
- jinja: the alias carries another source’s identity;
- markupsafe: `source.yml` is readable by its group;
- werkzeug: the alias names a store that is not there.

A record other users can reach is `not_private`, which the user fixes with `chmod`, and
is not `damaged`. No message names a path, a slug, or a value from the record.
`sources/` also holds a directory whose name is not a slug, which is counted and never
named.

```console
$ METABROWSER_CONFIG_DIR=$PWD/config METABROWSER_CACHE_DIR=$PWD/damaged metab api /api/cache/sources -C root
api: /api/cache/sources
status: 200
{
  "home": "present",
  "layout_format": "f04",
  "sources": [
    {
      "slug": "github-com-pallets-click-gpnozfvu34k",
      "publication": "damaged",
      "identity": null,
      "alias": null,
      "state": null,
      "problems": [
        {
          "record": "source.yml",
          "code": "invalid",
          "message": "the record does not satisfy metabrowser.cache:RepositorySource/v2: record: Value error, source id does not match its transport and clone URL"
        }
      ]
    },
    {
      "slug": "github-com-pallets-flask-gga4r9z0oe0",
      "publication": "damaged",
      "identity": {
        "id": "sha256:74fe6e07e4b9e366cbfea79bdb0f6051ae58c0742e1a6748ba6c9dea86b1e231",
        "display_url": "git@github.com:pallets/flask.git",
        "clone_url": "git@github.com:pallets/flask.git",
        "transport": "ssh",
        "created_at": "2026-09-17T12:00:00Z"
      },
      "alias": null,
      "state": null,
      "problems": [
        {
          "record": "store-alias.yml",
          "code": "invalid",
          "message": "the record does not satisfy metabrowser.cache:RepositoryStoreAlias/v1: softschema metadata must contain contract, envelope, and status"
        }
      ]
    },
    {
      "slug": "github-com-pallets-flask-wl2qiw4376x",
      "publication": "damaged",
      "identity": {
        "id": "sha256:e7b7fe0ffe8a446772b8a863f51222c90d256e511e1a4da3daec599735962fa9",
        "display_url": "https://github.com/pallets/flask",
        "clone_url": "https://github.com/pallets/flask",
        "transport": "https",
        "created_at": "2026-09-17T12:00:00Z"
      },
      "alias": {
        "store_id": "sha256:4c2d8559cb0179baca3afa2f633e1cfd7271b82e4fb7f0c451dfa9354aa70aff",
        "generation": 1,
        "updated_at": "2026-09-17T12:00:06Z"
      },
      "state": null,
      "problems": [
        {
          "record": "state.yml",
          "code": "invalid",
          "message": "the record does not satisfy metabrowser.cache:RepositorySourceState/v1: softschema metadata must contain contract, envelope, and status"
        }
      ]
    },
    {
      "slug": "github-com-pallets-itsdangerous-9cu4q0dq8jx",
      "publication": "not_private",
      "identity": null,
      "alias": null,
      "state": null,
      "problems": [
        {
          "record": "source.yml",
          "code": "not_private",
          "message": "An entry in the Metabrowser storage directory is accessible to other users (mode 0750), and Metabrowser does not change your entries to answer a request. Run chmod 700 on it, or set the applicable override (METABROWSER_CACHE_DIR or METABROWSER_CONFIG_DIR) to a private directory you own."
        },
        {
          "record": "store-alias.yml",
          "code": "not_private",
          "message": "An entry in the Metabrowser storage directory is accessible to other users (mode 0750), and Metabrowser does not change your entries to answer a request. Run chmod 700 on it, or set the applicable override (METABROWSER_CACHE_DIR or METABROWSER_CONFIG_DIR) to a private directory you own."
        },
        {
          "record": "state.yml",
          "code": "not_private",
          "message": "An entry in the Metabrowser storage directory is accessible to other users (mode 0750), and Metabrowser does not change your entries to answer a request. Run chmod 700 on it, or set the applicable override (METABROWSER_CACHE_DIR or METABROWSER_CONFIG_DIR) to a private directory you own."
        }
      ]
    },
    {
      "slug": "github-com-pallets-jinja-3v76fb6qr7r",
      "publication": "damaged",
      "identity": {
        "id": "sha256:1b7f05892a34c8a9a2c373e617a7522e692cd1e5ef1557b385eba62e5ade5209",
        "display_url": "https://github.com/pallets/jinja",
        "clone_url": "https://github.com/pallets/jinja",
        "transport": "https",
        "created_at": "2026-09-17T12:00:00Z"
      },
      "alias": {
        "store_id": "sha256:4c2d8559cb0179baca3afa2f633e1cfd7271b82e4fb7f0c451dfa9354aa70aff",
        "generation": 1,
        "updated_at": "2026-09-17T12:00:06Z"
      },
      "state": null,
      "problems": [
        {
          "record": "store-alias.yml",
          "code": "mismatch",
          "message": "store-alias.yml names a different source than source.yml."
        }
      ]
    },
    {
      "slug": "github-com-pallets-markupsafe-secoo45saxc",
      "publication": "not_private",
      "identity": null,
      "alias": null,
      "state": null,
      "problems": [
        {
          "record": "source.yml",
          "code": "not_private",
          "message": "An entry in the Metabrowser storage directory is accessible to other users (mode 0640), and Metabrowser does not change your entries to answer a request. Run chmod 600 on it, or set the applicable override (METABROWSER_CACHE_DIR or METABROWSER_CONFIG_DIR) to a private directory you own."
        }
      ]
    },
    {
      "slug": "github-com-pallets-werkzeug-g6snsgxla1o",
      "publication": "dangling",
      "identity": {
        "id": "sha256:731ec703084622f28033594c20370bc971a33e97349937be3527397e90dfe671",
        "display_url": "https://github.com/pallets/werkzeug",
        "clone_url": "https://github.com/pallets/werkzeug",
        "transport": "https",
        "created_at": "2026-09-17T12:00:00Z"
      },
      "alias": {
        "store_id": "sha256:d00f8d877a72131596d9fb6afcb2445a1936ec8496a0c534777e14208df24e99",
        "generation": 1,
        "updated_at": "2026-09-17T12:00:06Z"
      },
      "state": null,
      "problems": []
    }
  ],
  "unrecognized_entries": 1,
  "limit": 25,
  "next_after": null
}
? 0
```

## Test: a damaged store, and references nothing can rule out

click’s store has lost its `state.yml`. No alias that can be read names it, but an
unreadable alias or an unrecognized entry might, so its references are `unknown` and not
`unreferenced`. An alias that carries the wrong source still counts as a reference to
the store it names.

```console
$ METABROWSER_CONFIG_DIR=$PWD/config METABROWSER_CACHE_DIR=$PWD/damaged metab api /api/cache/stores -C root
api: /api/cache/stores
status: 200
{
  "home": "present",
  "layout_format": "f04",
  "stores": [
    {
      "key": "github-com-pallets-click-rj1vthi8bez",
      "id": "sha256:c3c36fb283ea2c90a566bfb072d621839b3940b93ef33c8a53b8d4e120dc22bf",
      "publication": "damaged",
      "mode": "full",
      "lender": null,
      "identity": {
        "created_at": "2026-09-17T12:00:00Z",
        "acquisition": {
          "git_version": "2.50.1",
          "object_format": "sha1"
        }
      },
      "state": null,
      "problems": [
        {
          "record": "state.yml",
          "code": "missing",
          "message": "The record is missing."
        }
      ],
      "referenced_by": [],
      "reference_state": "unknown"
    },
    {
      "key": "github-com-pallets-flask-apnenfl1h0x",
      "id": "sha256:4c2d8559cb0179baca3afa2f633e1cfd7271b82e4fb7f0c451dfa9354aa70aff",
      "publication": "published",
      "mode": "full",
      "lender": null,
      "identity": {
        "created_at": "2026-09-17T12:00:00Z",
        "acquisition": {
          "git_version": "2.50.1",
          "object_format": "sha1"
        }
      },
      "state": {
        "default_remote_ref": "refs/remotes/origin/trunk",
        "default_revision": "5f4c1a2e8b0d9c7e6a5f4b3c2d1e0f9a8b7c6d5e",
        "last_fetch_at": "2026-09-17T12:00:05Z",
        "last_operation": {
          "kind": "acquire",
          "outcome": "succeeded",
          "at": "2026-09-17T12:00:05Z"
        }
      },
      "problems": [],
      "referenced_by": [
        {
          "slug": "github-com-pallets-flask-wl2qiw4376x",
          "generation": 1
        },
        {
          "slug": "github-com-pallets-jinja-3v76fb6qr7r",
          "generation": 1
        }
      ],
      "reference_state": "referenced"
    }
  ],
  "unrecognized_entries": 0,
  "limit": 25,
  "next_after": null
}
? 0
```

## Test: a damaged source reads the same on its own route

The list and the detail build one row, so an entry cannot look healthy on one of them.
A source that is not published carries no store.

```console
$ METABROWSER_CONFIG_DIR=$PWD/config METABROWSER_CACHE_DIR=$PWD/damaged metab api /api/cache/source/github-com-pallets-flask-wl2qiw4376x -C root
api: /api/cache/source/github-com-pallets-flask-wl2qiw4376x
status: 200
{
  "home": "present",
  "layout_format": "f04",
  "source": {
    "slug": "github-com-pallets-flask-wl2qiw4376x",
    "publication": "damaged",
    "identity": {
      "id": "sha256:e7b7fe0ffe8a446772b8a863f51222c90d256e511e1a4da3daec599735962fa9",
      "display_url": "https://github.com/pallets/flask",
      "clone_url": "https://github.com/pallets/flask",
      "transport": "https",
      "created_at": "2026-09-17T12:00:00Z"
    },
    "alias": {
      "store_id": "sha256:4c2d8559cb0179baca3afa2f633e1cfd7271b82e4fb7f0c451dfa9354aa70aff",
      "generation": 1,
      "updated_at": "2026-09-17T12:00:06Z"
    },
    "state": null,
    "problems": [
      {
        "record": "state.yml",
        "code": "invalid",
        "message": "the record does not satisfy metabrowser.cache:RepositorySourceState/v1: softschema metadata must contain contract, envelope, and status"
      }
    ],
    "store": null
  }
}
? 0
```

## Test: stores that borrow from a checkout

`mode` says whether a store holds all its objects (`full`) or borrows from a checkout
the reader named (`overlay`), and `lender` whether that checkout’s objects are still
there. The checkout’s path is not here: these routes name no path.
Itsdangerous’s alternates file names something other than its record says, which is
damage. Markupsafe’s checkout has gone, which is not damage: the records are as they
were, and naming where the checkout is now repairs it.

```console
$ METABROWSER_CONFIG_DIR=$PWD/config METABROWSER_CACHE_DIR=$PWD/overlay metab api /api/cache/stores -C root
api: /api/cache/stores
status: 200
{
  "home": "present",
  "layout_format": "f04",
  "stores": [
    {
      "key": "github-com-pallets-itsdangerous-intq4qekuvi",
      "id": "sha256:84b4d10c2cb4434a734326ce37e519802d313c88b83783304b3fdb8b8646a080",
      "publication": "damaged",
      "mode": "overlay",
      "lender": "present",
      "identity": {
        "created_at": "2026-09-17T12:00:00Z",
        "acquisition": {
          "git_version": "2.50.1",
          "object_format": "sha1"
        }
      },
      "state": {
        "default_remote_ref": "refs/remotes/origin/trunk",
        "default_revision": "5f4c1a2e8b0d9c7e6a5f4b3c2d1e0f9a8b7c6d5e",
        "last_fetch_at": "2026-09-17T12:00:05Z",
        "last_operation": {
          "kind": "acquire",
          "outcome": "succeeded",
          "at": "2026-09-17T12:00:05Z"
        }
      },
      "problems": [
        {
          "record": "store.yml",
          "code": "mismatch",
          "message": "store.yml disagrees with the store's alternates file about what it borrows."
        }
      ],
      "referenced_by": [
        {
          "slug": "github-com-pallets-itsdangerous-9cu4q0dq8jx",
          "generation": 1
        }
      ],
      "reference_state": "referenced"
    },
    {
      "key": "github-com-pallets-jinja-yo6ea1up7it",
      "id": "sha256:f68db9d30e59b33c3db7869b2f860dda22207fddaf4ce29f8782c44710f1c142",
      "publication": "published",
      "mode": "overlay",
      "lender": "present",
      "identity": {
        "created_at": "2026-09-17T12:00:00Z",
        "acquisition": {
          "git_version": "2.50.1",
          "object_format": "sha1"
        }
      },
      "state": {
        "default_remote_ref": "refs/remotes/origin/trunk",
        "default_revision": "5f4c1a2e8b0d9c7e6a5f4b3c2d1e0f9a8b7c6d5e",
        "last_fetch_at": "2026-09-17T12:00:05Z",
        "last_operation": {
          "kind": "acquire",
          "outcome": "succeeded",
          "at": "2026-09-17T12:00:05Z"
        }
      },
      "problems": [],
      "referenced_by": [
        {
          "slug": "github-com-pallets-jinja-3v76fb6qr7r",
          "generation": 1
        }
      ],
      "reference_state": "referenced"
    },
    {
      "key": "github-com-pallets-markupsafe-s0cqb115yzx",
      "id": "sha256:c72e53ac1334507aefa51f16c87f73fdd076eb774f12b348b44f0baf40b6a530",
      "publication": "published",
      "mode": "overlay",
      "lender": "lender_missing",
      "identity": {
        "created_at": "2026-09-17T12:00:00Z",
        "acquisition": {
          "git_version": "2.50.1",
          "object_format": "sha1"
        }
      },
      "state": {
        "default_remote_ref": "refs/remotes/origin/trunk",
        "default_revision": "5f4c1a2e8b0d9c7e6a5f4b3c2d1e0f9a8b7c6d5e",
        "last_fetch_at": "2026-09-17T12:00:05Z",
        "last_operation": {
          "kind": "acquire",
          "outcome": "succeeded",
          "at": "2026-09-17T12:00:05Z"
        }
      },
      "problems": [],
      "referenced_by": [
        {
          "slug": "github-com-pallets-markupsafe-secoo45saxc",
          "generation": 1
        }
      ],
      "reference_state": "referenced"
    }
  ],
  "unrecognized_entries": 0,
  "limit": 25,
  "next_after": null
}
? 0
```

## Test: a shared cache directory is refused by the name the user must fix

A fixed layout name is not a secret, and without it the remedy is a guess.

```console
$ METABROWSER_CONFIG_DIR=$PWD/config METABROWSER_CACHE_DIR=$PWD/shared-directories metab api /api/cache/sources -C root
api: /api/cache/sources
status: 409
{
  "error": "An entry in the Metabrowser storage directory is accessible to other users (mode 0755), and Metabrowser does not change your entries to answer a request. Run chmod 700 on it, or set the applicable override (METABROWSER_CACHE_DIR or METABROWSER_CONFIG_DIR) to a private directory you own.",
  "code": "home_not_private",
  "location": "entry",
  "violation": "permissive",
  "path": "sources"
}
Error: /api/cache/sources returned HTTP 409
? 1
```

```console
$ METABROWSER_CONFIG_DIR=$PWD/config METABROWSER_CACHE_DIR=$PWD/shared-directories metab api /api/cache/layout -C root
api: /api/cache/layout
status: 409
{
  "error": "An entry in the Metabrowser storage directory is accessible to other users (mode 0755), and Metabrowser does not change your entries to answer a request. Run chmod 700 on it, or set the applicable override (METABROWSER_CACHE_DIR or METABROWSER_CONFIG_DIR) to a private directory you own.",
  "code": "home_not_private",
  "location": "entry",
  "violation": "permissive",
  "path": "staging"
}
Error: /api/cache/layout returned HTTP 409
? 1
```
