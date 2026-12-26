---
sandbox: true
path:
  - ../../.venv/bin
env:
  TERM: "dumb"
  TZ: "UTC"
  METABROWSER_PLUGINS_DIRS: ""
  METABROWSER_LOG_LEVEL: "WARNING"
patterns:
  CLOCK: '\d{2}:\d{2}:\d{2}'
  COUNT: '\d+'
before: >-
  mkdir -p shellroot &&
  mkdir -p gitroot/.git/refs/heads gitroot/docs &&
  printf 'ref: refs/heads/main\n' > gitroot/.git/HEAD &&
  printf '1111111111111111111111111111111111111111\n' > gitroot/.git/refs/heads/main &&
  printf '[remote "origin"]\n\turl = git@github.com:Octo/Demo.git\n' > gitroot/.git/config &&
  mkdir "$(printf 'odd\342\200\256name')" &&
  printf '# Sample\n\nHello.\n' > shellroot/README.md &&
  printf '{"path": "README.md", "view": "document", "source_text": "# Overridden\\n\\nBody.\\n"}\n'
  > shellroot/render.json &&
  printf '{"path": "README.md", "view": "rendered", "destination": "out.html"}\n'
  > shellroot/export.json &&
  printf '{"reason": "golden", "pending": []}\n' > shellroot/diag.json &&
  printf '{}\n' > refresh.json &&
  printf '{"ref": "topic"}\n' > pin.json &&
  touch -t 202311142213.20 shellroot/README.md shellroot/render.json
  shellroot/export.json shellroot/diag.json shellroot
---
# Golden tests: the shell’s own routes

`/api/catalog` backs the quick file finder, `/api/capabilities` tells the shell what
this build supports, and the two index routes report crawl state.
`/api/kpress/render` produces the Document view.

## Test: the file catalog

```console
$ metab api /api/catalog -C shellroot
api: /api/catalog
status: 200
{
  "complete": true,
  "truncated": false,
  "revision": 1,
  "files": [
    {
      "p": "README.md",
      "e": ".md"
    },
    {
      "p": "diag.json",
      "e": ".json"
    },
    {
      "p": "export.json",
      "e": ".json"
    },
    {
      "p": "render.json",
      "e": ".json"
    }
  ]
}
? 0
```

## Test: build capabilities

The watcher values are host facts and startup transients: the filesystem type the served
root sits on, the backend that made available, and how far selection had got when the
request landed. Each `metab` invocation is its own process with its own startup race, so
they are elided here and driven properly in `tests/test_browser_watch_backends.py`.
Everything around them is pinned.

```console
$ metab api /api/capabilities -C shellroot
api: /api/capabilities
status: 200
{
  "backends": [
    {
      "prefix": ".",
      "mode": "[..]",
      "reason": "[..]",
      "state": "[..]"
    }
  ],
  "index": {
    "complete": true,
    "indexed_files": 4,
    "max_files": 1000000,
    "truncated": false,
    "provider": "python",
    "contract": "inventory-provider-v1"
  },
  "events": {
    "stream": "live",
    "reason": "[..]"
  },
  "capabilities": {
    "active_content": true,
    "mutations": false
  }
}
? 0
```

## Test: what the server serves

A served folder has no pin, so the commit and ref fields are null, and it is no mirror,
so nothing about it is `refreshable`. A `file://` source is served pinned to a commit of
a mirror; its envelope, refresh, and pin switching are in `cli-api-source.tryscript.md`
and, where a fetch runs, `cli-git-refresh.txt`.

```console
$ metab api /api/source/status -C shellroot
api: /api/source/status
status: 200
{
  "subject": "attached_filesystem",
  "generation": 1,
  "pin": null,
  "ref": null,
  "ref_name": null,
  "name": null,
  "origin": null,
  "location": null,
  "borrows": null,
  "shallow": false,
  "refreshable": false,
  "follows": false,
  "latest": null,
  "ref_on_origin": null,
  "last_fetch_at": null,
  "last_outcome": null,
  "refreshing": false,
  "refresh_quiet": false,
  "stale": false,
  "probe_every_s": null,
  "pull_request": null,
  "selection_state": null,
  "selection_href": null
}
? 0
```

## Test: what a window of the server is called

`/api/identity` names the served subject: the folder’s own name, its path, and that it
is a local folder rather than a cached mirror.
The shell’s `<title>` is its `title`, so a browser tab and a window of the native app
read `shellroot • Metabrowser`. The sandbox is outside the home directory, so the path
is absolute, and `--api` prints the served root as `<ROOT>`.

```console
$ metab api /api/identity -C shellroot
api: /api/identity
status: 200
{
  "short_name": "shellroot",
  "full_name": "<ROOT>",
  "kind": "folder",
  "kind_label": "Local folder",
  "title": "shellroot • Metabrowser",
  "kind_tip": "Local folder",
  "repository": null
}
? 0
```

Under the home directory the path has it as `~`, and the home directory itself is `~`.

```console
$ HOME=$PWD metab api /api/identity -C shellroot
api: /api/identity
status: 200
{
  "short_name": "shellroot",
  "full_name": "~/shellroot",
  "kind": "folder",
  "kind_label": "Local folder",
  "title": "shellroot • Metabrowser",
  "kind_tip": "Local folder",
  "repository": null
}
? 0
```

```console
$ HOME=$PWD/shellroot metab api /api/identity -C shellroot
api: /api/identity
status: 200
{
  "short_name": "~",
  "full_name": "~",
  "kind": "folder",
  "kind_label": "Local folder",
  "title": "~ • Metabrowser",
  "kind_tip": "Local folder",
  "repository": null
}
? 0
```

A name is display text.
This folder’s name holds U+202E RIGHT-TO-LEFT OVERRIDE, which would reverse what a title
shows after it, so the name and the path show U+FFFD in its place.

```console
$ HOME=$PWD metab api /api/identity -C "$(printf 'odd\342\200\256name')"
api: /api/identity
status: 200
{
  "short_name": "odd�name",
  "full_name": "~/odd�name",
  "kind": "folder",
  "kind_label": "Local folder",
  "title": "odd�name • Metabrowser",
  "kind_tip": "Local folder",
  "repository": null
}
? 0
```

## Test: a window says which of three kinds of root it shows

`kind` is `folder` for a plain folder, `git` for a folder that holds a `.git` entry, and
`mirror` for a cached repository, and `kind_label` is the words for it.
`kind_tip` is the one sentence the mark beside the root’s name carries as its tooltip
and its accessible name, which also names the repository a checkout’s `origin` has on
github.com, as the owner spells it.
The page writes the same sentence into its first paint, so the mark and this route
cannot disagree (`tests/test_root_identity.py`). `metab shellroot --api /api/identity`
above is the plain folder, and a mirror’s is in `cli-api-source.tryscript.md`.

```console
$ metab api /api/identity -C gitroot
api: /api/identity
status: 200
{
  "short_name": "gitroot",
  "full_name": "<ROOT>",
  "kind": "git",
  "kind_label": "Local Git checkout",
  "title": "gitroot • Metabrowser",
  "kind_tip": "Local Git checkout (GitHub: Octo/Demo)",
  "repository": "https://github.com/octo/demo"
}
? 0
```

A folder served exactly below the checkout’s root is a plain folder: the checkout is its
repository’s root, and the folder has no Git features of its own.
It still belongs to the repository its checkout’s `origin` names.

```console
$ metab api /api/identity -C gitroot/docs
api: /api/identity
status: 200
{
  "short_name": "docs",
  "full_name": "<ROOT>",
  "kind": "folder",
  "kind_label": "Local folder",
  "title": "docs • Metabrowser",
  "kind_tip": "Local folder",
  "repository": "https://github.com/octo/demo"
}
? 0
```

## Test: a folder has no mirror to refresh, pin, or list refs from

Each route answers a typed `unsupported_for_subject` naming what the folder lacks.

```console
$ metab api /api/source/refresh -C shellroot --data refresh.json
api: /api/source/refresh
status: 409
{
  "error": "This is not available here.",
  "detail": "source does not support refresh",
  "code": "unsupported_for_subject",
  "capability": "refresh"
}
Error: /api/source/refresh returned HTTP 409
? 1
```

```console
$ metab api /api/source/pin -C shellroot --data pin.json
api: /api/source/pin
status: 409
{
  "error": "This is not available here.",
  "detail": "source does not support pin",
  "code": "unsupported_for_subject",
  "capability": "pin"
}
Error: /api/source/pin returned HTTP 409
? 1
```

```console
$ metab api /api/source/refs -C shellroot
api: /api/source/refs
status: 409
{
  "error": "This is not available here.",
  "detail": "source does not support refs",
  "code": "unsupported_for_subject",
  "capability": "refs"
}
Error: /api/source/refs returned HTTP 409
? 1
```

## Test: a GET cannot start a refresh or switch the pin

Starting network work and changing the pin are POST routes with a JSON body, so a link
or an image inside untrusted content cannot reach them.

```console
$ metab api /api/source/refresh -C shellroot
api: /api/source/refresh
status: 405
Method Not Allowed
Error: /api/source/refresh returned HTTP 405
? 1
```

```console
$ metab api /api/source/pin -C shellroot
api: /api/source/pin
status: 405
Method Not Allowed
Error: /api/source/pin returned HTTP 405
? 1
```

## Test: crawl progress

`--api` waits for the scan before requesting this route, so the transcript records the
settled answer rather than whichever moment the request landed in.
Progress is read live from the browser while a scan is running, which is where the
in-progress values mean something.

```console
$ metab api /api/index/progress -C shellroot
api: /api/index/progress
status: 200
{
  "status": "done",
  "indexed_files": 4,
  "max_files": 1000000,
  "truncated": false,
  "complete": true,
  "active": false,
  "provider": "python",
  "contract": "inventory-provider-v1"
}
? 0
```

## Test: index metadata

`watch_reason` is the same host fact the capabilities transcript elides, so it is elided
here too.
`provider` and `contract` are pinned: they name which engine answered, which is
exactly what a second implementation changes.

```console
$ metab api /api/index/meta -C shellroot
api: /api/index/meta
status: 200
{
  "status": "done",
  "indexed_files": 4,
  "indexed_dirs": 1,
  "max_files": 1000000,
  "truncated": false,
  "complete": true,
  "oldest_mtime_ns": 1700000000000000000,
  "newest_mtime_ns": 1700000000000000000,
  "suffixes": [
    {
      "ext": ".json",
      "count": 3
    },
    {
      "ext": ".md",
      "count": 1
    }
  ],
  "provider": "python",
  "contract": "inventory-provider-v1",
  "watch_mode": "[..]",
  "watch_state": "[..]",
  "watch_reason": "[..]"
}
? 0
```

## Test: the route index lists what this build serves

`--api` can reach any route, but nothing told a reader or an agent which routes exist.
`/api/routes` reads the live routing table, so plugin data hooks and lazily-added
inventory routes are included and the answer cannot drift from what is mounted.

```console
$ metab api /api/routes -C shellroot
api: /api/routes
status: 200
{
  "routes": [
    {
      "path": "/api/activity",
      "methods": [
        "GET",
        "HEAD"
      ],
      "kind": "api"
    },
    {
      "path": "/api/cache/layout",
      "methods": [
        "GET",
        "HEAD"
      ],
      "kind": "api"
    },
    {
      "path": "/api/cache/source/{slug}",
      "methods": [
        "GET",
        "HEAD"
      ],
      "kind": "api"
    },
    {
      "path": "/api/cache/sources",
      "methods": [
        "GET",
        "HEAD"
      ],
      "kind": "api"
    },
    {
      "path": "/api/cache/stores",
      "methods": [
        "GET",
        "HEAD"
      ],
      "kind": "api"
    },
    {
      "path": "/api/capabilities",
      "methods": [
        "GET",
        "HEAD"
      ],
      "kind": "api"
    },
    {
      "path": "/api/catalog",
      "methods": [
        "GET",
        "HEAD"
      ],
      "kind": "api"
    },
    {
      "path": "/api/counterpart",
      "methods": [
        "GET",
        "HEAD"
      ],
      "kind": "api"
    },
    {
      "path": "/api/diagnostics/pending-tallies",
      "methods": [
        "POST"
      ],
      "kind": "api"
    },
    {
      "path": "/api/event-log",
      "methods": [
        "GET",
        "HEAD"
      ],
      "kind": "api"
    },
    {
      "path": "/api/event-log/client",
      "methods": [
        "POST"
      ],
      "kind": "api"
    },
    {
      "path": "/api/event-log/failures",
      "methods": [
        "GET",
        "HEAD"
      ],
      "kind": "api"
    },
    {
      "path": "/api/events",
      "methods": [
        "GET",
        "HEAD"
      ],
      "kind": "api"
    },
    {
      "path": "/api/events/watch",
      "methods": [
        "POST"
      ],
      "kind": "api"
    },
    {
      "path": "/api/file",
      "methods": [
        "GET",
        "HEAD"
      ],
      "kind": "api"
    },
    {
      "path": "/api/git/commit-markdown/{revision}",
      "methods": [
        "GET",
        "HEAD"
      ],
      "kind": "api"
    },
    {
      "path": "/api/git/commit-size/{revision}",
      "methods": [
        "GET",
        "HEAD"
      ],
      "kind": "api"
    },
    {
      "path": "/api/git/commit/{revision}",
      "methods": [
        "GET",
        "HEAD"
      ],
      "kind": "api"
    },
    {
      "path": "/api/git/contributor",
      "methods": [
        "GET",
        "HEAD"
      ],
      "kind": "api"
    },
    {
      "path": "/api/git/contributors",
      "methods": [
        "GET",
        "HEAD"
      ],
      "kind": "api"
    },
    {
      "path": "/api/git/log",
      "methods": [
        "GET",
        "HEAD"
      ],
      "kind": "api"
    },
    {
      "path": "/api/git/pulse",
      "methods": [
        "GET",
        "HEAD"
      ],
      "kind": "api"
    },
    {
      "path": "/api/git/pulse/commits",
      "methods": [
        "GET",
        "HEAD"
      ],
      "kind": "api"
    },
    {
      "path": "/api/git/refs",
      "methods": [
        "GET",
        "HEAD"
      ],
      "kind": "api"
    },
    {
      "path": "/api/git/repo",
      "methods": [
        "GET",
        "HEAD"
      ],
      "kind": "api"
    },
    {
      "path": "/api/git/summary",
      "methods": [
        "GET",
        "HEAD"
      ],
      "kind": "api"
    },
    {
      "path": "/api/identity",
      "methods": [
        "GET",
        "HEAD"
      ],
      "kind": "api"
    },
    {
      "path": "/api/index/meta",
      "methods": [
        "GET",
        "HEAD"
      ],
      "kind": "api"
    },
    {
      "path": "/api/index/progress",
      "methods": [
        "GET",
        "HEAD"
      ],
      "kind": "api"
    },
    {
      "path": "/api/kpress/export",
      "methods": [
        "POST"
      ],
      "kind": "api"
    },
    {
      "path": "/api/kpress/render",
      "methods": [
        "GET",
        "HEAD",
        "POST"
      ],
      "kind": "api"
    },
    {
      "path": "/api/plugin/agents/catalog",
      "methods": [
        "GET",
        "HEAD"
      ],
      "kind": "api"
    },
    {
      "path": "/api/plugin/agents/charts",
      "methods": [
        "GET",
        "HEAD"
      ],
      "kind": "api"
    },
    {
      "path": "/api/plugin/agents/live",
      "methods": [
        "GET",
        "HEAD"
      ],
      "kind": "api"
    },
    {
      "path": "/api/plugin/agents/records",
      "methods": [
        "GET",
        "HEAD"
      ],
      "kind": "api"
    },
    {
      "path": "/api/plugin/agents/session",
      "methods": [
        "GET",
        "HEAD"
      ],
      "kind": "api"
    },
    {
      "path": "/api/plugin/agents/sessions",
      "methods": [
        "GET",
        "HEAD"
      ],
      "kind": "api"
    },
    {
      "path": "/api/plugin/binary/chunk",
      "methods": [
        "GET",
        "HEAD"
      ],
      "kind": "api"
    },
    {
      "path": "/api/plugin/diff/children",
      "methods": [
        "GET",
        "HEAD"
      ],
      "kind": "api"
    },
    {
      "path": "/api/plugin/diff/comparison",
      "methods": [
        "GET",
        "HEAD"
      ],
      "kind": "api"
    },
    {
      "path": "/api/plugin/diff/document",
      "methods": [
        "GET",
        "HEAD"
      ],
      "kind": "api"
    },
    {
      "path": "/api/plugin/event-log/errors",
      "methods": [
        "GET",
        "HEAD"
      ],
      "kind": "api"
    },
    {
      "path": "/api/plugin/event-log/kinds",
      "methods": [
        "GET",
        "HEAD"
      ],
      "kind": "api"
    },
    {
      "path": "/api/plugin/event-log/slowest",
      "methods": [
        "GET",
        "HEAD"
      ],
      "kind": "api"
    },
    {
      "path": "/api/plugin/event-log/timeline",
      "methods": [
        "GET",
        "HEAD"
      ],
      "kind": "api"
    },
    {
      "path": "/api/plugin/fsqlite/children",
      "methods": [
        "GET",
        "HEAD"
      ],
      "kind": "api"
    },
    {
      "path": "/api/plugin/fsqlite/info",
      "methods": [
        "GET",
        "HEAD"
      ],
      "kind": "api"
    },
    {
      "path": "/api/plugin/fsqlite/schema",
      "methods": [
        "GET",
        "HEAD"
      ],
      "kind": "api"
    },
    {
      "path": "/api/plugin/github/activity",
      "methods": [
        "GET",
        "HEAD"
      ],
      "kind": "api"
    },
    {
      "path": "/api/plugin/github/activity-refresh",
      "methods": [
        "POST"
      ],
      "kind": "api"
    },
    {
      "path": "/api/plugin/github/cache-clear",
      "methods": [
        "POST"
      ],
      "kind": "api"
    },
    {
      "path": "/api/plugin/github/contributors",
      "methods": [
        "GET",
        "HEAD"
      ],
      "kind": "api"
    },
    {
      "path": "/api/plugin/github/contributors-refresh",
      "methods": [
        "POST"
      ],
      "kind": "api"
    },
    {
      "path": "/api/plugin/github/gh-requests",
      "methods": [
        "GET",
        "HEAD"
      ],
      "kind": "api"
    },
    {
      "path": "/api/plugin/github/guided-review",
      "methods": [
        "GET",
        "HEAD"
      ],
      "kind": "api"
    },
    {
      "path": "/api/plugin/github/issues",
      "methods": [
        "GET",
        "HEAD"
      ],
      "kind": "api"
    },
    {
      "path": "/api/plugin/github/issues-refresh",
      "methods": [
        "POST"
      ],
      "kind": "api"
    },
    {
      "path": "/api/plugin/github/labels",
      "methods": [
        "GET",
        "HEAD"
      ],
      "kind": "api"
    },
    {
      "path": "/api/plugin/github/labels-refresh",
      "methods": [
        "POST"
      ],
      "kind": "api"
    },
    {
      "path": "/api/plugin/github/pull",
      "methods": [
        "GET",
        "HEAD"
      ],
      "kind": "api"
    },
    {
      "path": "/api/plugin/github/pull-comparison",
      "methods": [
        "GET",
        "HEAD"
      ],
      "kind": "api"
    },
    {
      "path": "/api/plugin/github/pull-cores-prepare",
      "methods": [
        "POST"
      ],
      "kind": "api"
    },
    {
      "path": "/api/plugin/github/pull-files",
      "methods": [
        "GET",
        "HEAD"
      ],
      "kind": "api"
    },
    {
      "path": "/api/plugin/github/pull-files-refresh",
      "methods": [
        "POST"
      ],
      "kind": "api"
    },
    {
      "path": "/api/plugin/github/pull-files-summary",
      "methods": [
        "GET",
        "HEAD"
      ],
      "kind": "api"
    },
    {
      "path": "/api/plugin/github/pull-image",
      "methods": [
        "GET",
        "HEAD"
      ],
      "kind": "api"
    },
    {
      "path": "/api/plugin/github/pull-markdown",
      "methods": [
        "GET",
        "HEAD"
      ],
      "kind": "api"
    },
    {
      "path": "/api/plugin/github/pull-refresh",
      "methods": [
        "POST"
      ],
      "kind": "api"
    },
    {
      "path": "/api/plugin/github/pull-rendered-diff",
      "methods": [
        "GET",
        "HEAD"
      ],
      "kind": "api"
    },
    {
      "path": "/api/plugin/github/pull-size",
      "methods": [
        "GET",
        "HEAD"
      ],
      "kind": "api"
    },
    {
      "path": "/api/plugin/github/pull-statuses",
      "methods": [
        "GET",
        "HEAD"
      ],
      "kind": "api"
    },
    {
      "path": "/api/plugin/github/pull-timeline",
      "methods": [
        "POST"
      ],
      "kind": "api"
    },
    {
      "path": "/api/plugin/github/pulls",
      "methods": [
        "GET",
        "HEAD"
      ],
      "kind": "api"
    },
    {
      "path": "/api/plugin/github/pulls-prefetch",
      "methods": [
        "GET",
        "HEAD",
        "POST"
      ],
      "kind": "api"
    },
    {
      "path": "/api/plugin/github/pulls-refresh",
      "methods": [
        "POST"
      ],
      "kind": "api"
    },
    {
      "path": "/api/plugin/github/release-markdown",
      "methods": [
        "GET",
        "HEAD"
      ],
      "kind": "api"
    },
    {
      "path": "/api/plugin/github/releases",
      "methods": [
        "GET",
        "HEAD"
      ],
      "kind": "api"
    },
    {
      "path": "/api/plugin/github/releases-refresh",
      "methods": [
        "POST"
      ],
      "kind": "api"
    },
    {
      "path": "/api/plugin/github/repo-metadata",
      "methods": [
        "GET",
        "HEAD"
      ],
      "kind": "api"
    },
    {
      "path": "/api/plugin/github/repo-metadata-refresh",
      "methods": [
        "POST"
      ],
      "kind": "api"
    },
    {
      "path": "/api/plugin/github/stack",
      "methods": [
        "GET",
        "HEAD"
      ],
      "kind": "api"
    },
    {
      "path": "/api/plugin/github/stack-change",
      "methods": [
        "GET",
        "HEAD"
      ],
      "kind": "api"
    },
    {
      "path": "/api/plugin/github/stack-comparison",
      "methods": [
        "GET",
        "HEAD"
      ],
      "kind": "api"
    },
    {
      "path": "/api/plugin/github/stacks",
      "methods": [
        "GET",
        "HEAD"
      ],
      "kind": "api"
    },
    {
      "path": "/api/plugin/github/stacks-refresh",
      "methods": [
        "POST"
      ],
      "kind": "api"
    },
    {
      "path": "/api/plugin/github/status",
      "methods": [
        "POST"
      ],
      "kind": "api"
    },
    {
      "path": "/api/plugin/pdf/preview",
      "methods": [
        "GET",
        "HEAD"
      ],
      "kind": "api"
    },
    {
      "path": "/api/plugin/pdf/preview-image",
      "methods": [
        "GET",
        "HEAD"
      ],
      "kind": "api"
    },
    {
      "path": "/api/plugin/softschema/collection",
      "methods": [
        "GET",
        "HEAD"
      ],
      "kind": "api"
    },
    {
      "path": "/api/plugin/sqlite/children",
      "methods": [
        "GET",
        "HEAD"
      ],
      "kind": "api"
    },
    {
      "path": "/api/plugin/sqlite/info",
      "methods": [
        "GET",
        "HEAD"
      ],
      "kind": "api"
    },
    {
      "path": "/api/plugin/sqlite/schema",
      "methods": [
        "GET",
        "HEAD"
      ],
      "kind": "api"
    },
    {
      "path": "/api/plugin/structured/parsed",
      "methods": [
        "GET",
        "HEAD"
      ],
      "kind": "api"
    },
    {
      "path": "/api/plugin/table/card",
      "methods": [
        "GET",
        "HEAD"
      ],
      "kind": "api"
    },
    {
      "path": "/api/plugin/table/record",
      "methods": [
        "GET",
        "HEAD"
      ],
      "kind": "api"
    },
    {
      "path": "/api/plugin/table/rows",
      "methods": [
        "GET",
        "HEAD"
      ],
      "kind": "api"
    },
    {
      "path": "/api/plugin/table/schema",
      "methods": [
        "GET",
        "HEAD"
      ],
      "kind": "api"
    },
    {
      "path": "/api/plugin/table/tables",
      "methods": [
        "GET",
        "HEAD"
      ],
      "kind": "api"
    },
    {
      "path": "/api/recent",
      "methods": [
        "GET",
        "HEAD"
      ],
      "kind": "api"
    },
    {
      "path": "/api/rollup",
      "methods": [
        "GET",
        "HEAD"
      ],
      "kind": "api"
    },
    {
      "path": "/api/routes",
      "methods": [
        "GET",
        "HEAD"
      ],
      "kind": "api"
    },
    {
      "path": "/api/source/link",
      "methods": [
        "POST"
      ],
      "kind": "api"
    },
    {
      "path": "/api/source/pin",
      "methods": [
        "POST"
      ],
      "kind": "api"
    },
    {
      "path": "/api/source/refresh",
      "methods": [
        "POST"
      ],
      "kind": "api"
    },
    {
      "path": "/api/source/refs",
      "methods": [
        "GET",
        "HEAD"
      ],
      "kind": "api"
    },
    {
      "path": "/api/source/status",
      "methods": [
        "GET",
        "HEAD"
      ],
      "kind": "api"
    },
    {
      "path": "/api/stream",
      "methods": [
        "GET",
        "HEAD"
      ],
      "kind": "api"
    },
    {
      "path": "/api/tree",
      "methods": [
        "GET",
        "HEAD"
      ],
      "kind": "api"
    },
    {
      "path": "/api/updates",
      "methods": [
        "GET",
        "HEAD"
      ],
      "kind": "api"
    },
    {
      "path": "/api/updates/item",
      "methods": [
        "GET",
        "HEAD"
      ],
      "kind": "api"
    },
    {
      "path": "/kpress-static/{path:path}",
      "methods": [
        "GET",
        "HEAD"
      ],
      "kind": "asset"
    },
    {
      "path": "/plugin-static/{plugin}/{path:path}",
      "methods": [
        "GET",
        "HEAD"
      ],
      "kind": "asset"
    },
    {
      "path": "/raw",
      "methods": [
        "GET",
        "HEAD"
      ],
      "kind": "asset"
    },
    {
      "path": "/raw-worktree/{path:path}",
      "methods": [
        "GET",
        "HEAD"
      ],
      "kind": "asset"
    },
    {
      "path": "/raw/{path:path}",
      "methods": [
        "GET",
        "HEAD"
      ],
      "kind": "asset"
    },
    {
      "path": "/static",
      "methods": null,
      "kind": "asset"
    },
    {
      "path": "/",
      "methods": [
        "GET",
        "HEAD"
      ],
      "kind": "browser"
    },
    {
      "path": "/commit/{rest:path}",
      "methods": [
        "GET",
        "HEAD"
      ],
      "kind": "browser"
    },
    {
      "path": "/issues",
      "methods": [
        "GET",
        "HEAD"
      ],
      "kind": "browser"
    },
    {
      "path": "/pull/{rest:path}",
      "methods": [
        "GET",
        "HEAD"
      ],
      "kind": "browser"
    },
    {
      "path": "/pulls",
      "methods": [
        "GET",
        "HEAD"
      ],
      "kind": "browser"
    },
    {
      "path": "/stack/{rest:path}",
      "methods": [
        "GET",
        "HEAD"
      ],
      "kind": "browser"
    },
    {
      "path": "/tree/{rest:path}",
      "methods": [
        "GET",
        "HEAD"
      ],
      "kind": "browser"
    },
    {
      "path": "/view/{path:path}",
      "methods": [
        "GET",
        "HEAD"
      ],
      "kind": "browser"
    },
    {
      "path": "/_debug/inventory",
      "methods": [
        "GET",
        "HEAD"
      ],
      "kind": "debug"
    },
    {
      "path": "/_debug/tasks",
      "methods": [
        "GET",
        "HEAD"
      ],
      "kind": "debug"
    }
  ],
  "count": 126
}
? 0
```

## Test: the pending-tally diagnostic accepts a POST body

`version` is the provider’s change-batch counter when the diagnostic ran.
It is matched as a number rather than pinned, because no reader depends on the count and
a provider that batches differently is not thereby defective.

The route logs a diagnostic line to stderr by design: the client’s report and the
server’s snapshot, after the wall-clock time the logger writes, which is matched as a
time of day. Everything else in the line and the envelope is pinned exactly.

```console
$ metab api /api/diagnostics/pending-tallies -C shellroot --data shellroot/diag.json
[CLOCK] metabrowser.events_route | pending folder tallies diagnostic id=pending-tally-unknown client={"pending":[],"reason":"golden"} server={"diagnostic_id":"pending-tally-unknown","events":{"bus_started":true,"connections":0,"latest_event_id":0},"inventory":{"contract":"inventory-provider-v1","provider":"python","requested_paths":[],"status":"done","version":[COUNT],"walker_task":"done"}}
api: /api/diagnostics/pending-tallies
status: 200
{
  "diagnostic_id": "pending-tally-unknown",
  "inventory": {
    "status": "done",
    "walker_task": "done",
    "provider": "python",
    "contract": "inventory-provider-v1",
    "version": [COUNT],
    "requested_paths": []
  },
  "events": {
    "bus_started": true,
    "connections": 0,
    "latest_event_id": 0
  }
}
? 0
```

## Test: the diagnostic refuses a GET

```console
$ metab api /api/diagnostics/pending-tallies -C shellroot
api: /api/diagnostics/pending-tallies
status: 405
Method Not Allowed
Error: /api/diagnostics/pending-tallies returned HTTP 405
? 1
```

## Test: rendering a document

The rendered `html` starts with the icon sprite KPress inlines ahead of every document:
one hidden `<svg>` of tens of kilobytes, the same whatever the document.
Its contents are elided; the `<article>` after it, which is the render of this document,
is pinned, and so is the asset manifest and the rest of the envelope.

```console
$ metab api '/api/kpress/render?path=README.md&view=document' -C shellroot
api: /api/kpress/render?path=README.md&view=document
status: 200
{
  "type": "kpress-rendered-document",
  "html": "<svg xmlns=\"http://www.w3.org/2000/svg\" style=\"display: none\">[..]</svg>\n<article class=\"kpress kpress-doc kpress-print-surface\" data-kpress-profile=\"document\" data-kpress-fonts=\"custom\" data-kpress-card=\"on\" data-kpress-table-wide-min-columns=\"6\" data-kpress-table-wide-min-row-chars=\"100\" aria-label=\"README.md\"><div class=\"kpress-doc-layout kpress-content-with-toc\"><div class=\"kpress-prose kpress-long-text\"><h1 id=\"sample\">Sample</h1>\n<p>Hello.</p></div></div></article>",
  "profile": "document",
  "printable": true,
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
      },
      {
        "id": "fonts/pt-serif-latin-400-normal.woff2",
        "kind": "package",
        "path": "fonts/pt-serif-latin-400-normal.woff2",
        "mode": "hosted",
        "media_type": "font/woff2",
        "content_hash": "4271064a37f3ffc0",
        "output_path": "fonts/pt-serif-latin-400-normal.woff2",
        "public_url": "/kpress-static/@d5d8f1b526343e97/v0.3.12/fonts/pt-serif-latin-400-normal.woff2",
        "entry_point": false,
        "loading": "resource"
      },
      {
        "id": "fonts/pt-serif-latin-700-normal.woff2",
        "kind": "package",
        "path": "fonts/pt-serif-latin-700-normal.woff2",
        "mode": "hosted",
        "media_type": "font/woff2",
        "content_hash": "bf23a7a4eebedbb8",
        "output_path": "fonts/pt-serif-latin-700-normal.woff2",
        "public_url": "/kpress-static/@d5d8f1b526343e97/v0.3.12/fonts/pt-serif-latin-700-normal.woff2",
        "entry_point": false,
        "loading": "resource"
      },
      {
        "id": "fonts/pt-serif-latin-400-italic.woff2",
        "kind": "package",
        "path": "fonts/pt-serif-latin-400-italic.woff2",
        "mode": "hosted",
        "media_type": "font/woff2",
        "content_hash": "cb373bde18855c82",
        "output_path": "fonts/pt-serif-latin-400-italic.woff2",
        "public_url": "/kpress-static/@d5d8f1b526343e97/v0.3.12/fonts/pt-serif-latin-400-italic.woff2",
        "entry_point": false,
        "loading": "resource"
      },
      {
        "id": "fonts/pt-serif-latin-700-italic.woff2",
        "kind": "package",
        "path": "fonts/pt-serif-latin-700-italic.woff2",
        "mode": "hosted",
        "media_type": "font/woff2",
        "content_hash": "3cb3cfab3c562cbb",
        "output_path": "fonts/pt-serif-latin-700-italic.woff2",
        "public_url": "/kpress-static/@d5d8f1b526343e97/v0.3.12/fonts/pt-serif-latin-700-italic.woff2",
        "entry_point": false,
        "loading": "resource"
      },
      {
        "id": "fonts/source-sans-3-latin-wght-normal.woff2",
        "kind": "package",
        "path": "fonts/source-sans-3-latin-wght-normal.woff2",
        "mode": "hosted",
        "media_type": "font/woff2",
        "content_hash": "7a19a7027e125257",
        "output_path": "fonts/source-sans-3-latin-wght-normal.woff2",
        "public_url": "/kpress-static/@d5d8f1b526343e97/v0.3.12/fonts/source-sans-3-latin-wght-normal.woff2",
        "entry_point": false,
        "loading": "resource"
      },
      {
        "id": "fonts/source-sans-3-latin-wght-italic.woff2",
        "kind": "package",
        "path": "fonts/source-sans-3-latin-wght-italic.woff2",
        "mode": "hosted",
        "media_type": "font/woff2",
        "content_hash": "9a15dafc2c2b2414",
        "output_path": "fonts/source-sans-3-latin-wght-italic.woff2",
        "public_url": "/kpress-static/@d5d8f1b526343e97/v0.3.12/fonts/source-sans-3-latin-wght-italic.woff2",
        "entry_point": false,
        "loading": "resource"
      },
      {
        "id": "fonts/kpress-quotes.woff2",
        "kind": "package",
        "path": "fonts/kpress-quotes.woff2",
        "mode": "hosted",
        "media_type": "font/woff2",
        "content_hash": "c1b4e25238045596",
        "output_path": "fonts/kpress-quotes.woff2",
        "public_url": "/kpress-static/@d5d8f1b526343e97/v0.3.12/fonts/kpress-quotes.woff2",
        "entry_point": false,
        "loading": "resource"
      },
      {
        "id": "fonts/kpress-print-sans-latin-370-normal.woff2",
        "kind": "package",
        "path": "fonts/kpress-print-sans-latin-370-normal.woff2",
        "mode": "hosted",
        "media_type": "font/woff2",
        "content_hash": "f41033bac2496b3b",
        "output_path": "fonts/kpress-print-sans-latin-370-normal.woff2",
        "public_url": "/kpress-static/@d5d8f1b526343e97/v0.3.12/fonts/kpress-print-sans-latin-370-normal.woff2",
        "entry_point": false,
        "loading": "resource"
      },
      {
        "id": "fonts/kpress-print-sans-latin-400-normal.woff2",
        "kind": "package",
        "path": "fonts/kpress-print-sans-latin-400-normal.woff2",
        "mode": "hosted",
        "media_type": "font/woff2",
        "content_hash": "a957bd8de97e31da",
        "output_path": "fonts/kpress-print-sans-latin-400-normal.woff2",
        "public_url": "/kpress-static/@d5d8f1b526343e97/v0.3.12/fonts/kpress-print-sans-latin-400-normal.woff2",
        "entry_point": false,
        "loading": "resource"
      },
      {
        "id": "fonts/kpress-print-sans-latin-410-normal.woff2",
        "kind": "package",
        "path": "fonts/kpress-print-sans-latin-410-normal.woff2",
        "mode": "hosted",
        "media_type": "font/woff2",
        "content_hash": "bf059edc7dd4843b",
        "output_path": "fonts/kpress-print-sans-latin-410-normal.woff2",
        "public_url": "/kpress-static/@d5d8f1b526343e97/v0.3.12/fonts/kpress-print-sans-latin-410-normal.woff2",
        "entry_point": false,
        "loading": "resource"
      },
      {
        "id": "fonts/kpress-print-sans-latin-550-normal.woff2",
        "kind": "package",
        "path": "fonts/kpress-print-sans-latin-550-normal.woff2",
        "mode": "hosted",
        "media_type": "font/woff2",
        "content_hash": "050256481eaa7d24",
        "output_path": "fonts/kpress-print-sans-latin-550-normal.woff2",
        "public_url": "/kpress-static/@d5d8f1b526343e97/v0.3.12/fonts/kpress-print-sans-latin-550-normal.woff2",
        "entry_point": false,
        "loading": "resource"
      },
      {
        "id": "fonts/kpress-print-sans-latin-600-normal.woff2",
        "kind": "package",
        "path": "fonts/kpress-print-sans-latin-600-normal.woff2",
        "mode": "hosted",
        "media_type": "font/woff2",
        "content_hash": "900df4999e4dc354",
        "output_path": "fonts/kpress-print-sans-latin-600-normal.woff2",
        "public_url": "/kpress-static/@d5d8f1b526343e97/v0.3.12/fonts/kpress-print-sans-latin-600-normal.woff2",
        "entry_point": false,
        "loading": "resource"
      },
      {
        "id": "fonts/kpress-print-sans-latin-650-normal.woff2",
        "kind": "package",
        "path": "fonts/kpress-print-sans-latin-650-normal.woff2",
        "mode": "hosted",
        "media_type": "font/woff2",
        "content_hash": "8cd1aee8d860fe72",
        "output_path": "fonts/kpress-print-sans-latin-650-normal.woff2",
        "public_url": "/kpress-static/@d5d8f1b526343e97/v0.3.12/fonts/kpress-print-sans-latin-650-normal.woff2",
        "entry_point": false,
        "loading": "resource"
      },
      {
        "id": "fonts/kpress-print-sans-latin-370-italic.woff2",
        "kind": "package",
        "path": "fonts/kpress-print-sans-latin-370-italic.woff2",
        "mode": "hosted",
        "media_type": "font/woff2",
        "content_hash": "4d839c9d54c57ab0",
        "output_path": "fonts/kpress-print-sans-latin-370-italic.woff2",
        "public_url": "/kpress-static/@d5d8f1b526343e97/v0.3.12/fonts/kpress-print-sans-latin-370-italic.woff2",
        "entry_point": false,
        "loading": "resource"
      },
      {
        "id": "fonts/kpress-print-sans-latin-400-italic.woff2",
        "kind": "package",
        "path": "fonts/kpress-print-sans-latin-400-italic.woff2",
        "mode": "hosted",
        "media_type": "font/woff2",
        "content_hash": "bd1f2a046978c67d",
        "output_path": "fonts/kpress-print-sans-latin-400-italic.woff2",
        "public_url": "/kpress-static/@d5d8f1b526343e97/v0.3.12/fonts/kpress-print-sans-latin-400-italic.woff2",
        "entry_point": false,
        "loading": "resource"
      },
      {
        "id": "fonts/kpress-print-sans-latin-410-italic.woff2",
        "kind": "package",
        "path": "fonts/kpress-print-sans-latin-410-italic.woff2",
        "mode": "hosted",
        "media_type": "font/woff2",
        "content_hash": "298817be3c07f0d3",
        "output_path": "fonts/kpress-print-sans-latin-410-italic.woff2",
        "public_url": "/kpress-static/@d5d8f1b526343e97/v0.3.12/fonts/kpress-print-sans-latin-410-italic.woff2",
        "entry_point": false,
        "loading": "resource"
      },
      {
        "id": "fonts/kpress-print-sans-latin-550-italic.woff2",
        "kind": "package",
        "path": "fonts/kpress-print-sans-latin-550-italic.woff2",
        "mode": "hosted",
        "media_type": "font/woff2",
        "content_hash": "05c33c4d0b64b915",
        "output_path": "fonts/kpress-print-sans-latin-550-italic.woff2",
        "public_url": "/kpress-static/@d5d8f1b526343e97/v0.3.12/fonts/kpress-print-sans-latin-550-italic.woff2",
        "entry_point": false,
        "loading": "resource"
      },
      {
        "id": "fonts/kpress-print-sans-latin-600-italic.woff2",
        "kind": "package",
        "path": "fonts/kpress-print-sans-latin-600-italic.woff2",
        "mode": "hosted",
        "media_type": "font/woff2",
        "content_hash": "90ee17afac862425",
        "output_path": "fonts/kpress-print-sans-latin-600-italic.woff2",
        "public_url": "/kpress-static/@d5d8f1b526343e97/v0.3.12/fonts/kpress-print-sans-latin-600-italic.woff2",
        "entry_point": false,
        "loading": "resource"
      },
      {
        "id": "fonts/kpress-print-sans-latin-650-italic.woff2",
        "kind": "package",
        "path": "fonts/kpress-print-sans-latin-650-italic.woff2",
        "mode": "hosted",
        "media_type": "font/woff2",
        "content_hash": "ff519fb1358fa12a",
        "output_path": "fonts/kpress-print-sans-latin-650-italic.woff2",
        "public_url": "/kpress-static/@d5d8f1b526343e97/v0.3.12/fonts/kpress-print-sans-latin-650-italic.woff2",
        "entry_point": false,
        "loading": "resource"
      },
      {
        "id": "fonts/planetaire-mono-text-latin-400-normal.woff2",
        "kind": "package",
        "path": "fonts/planetaire-mono-text-latin-400-normal.woff2",
        "mode": "hosted",
        "media_type": "font/woff2",
        "content_hash": "0ecd530d8bdc55cc",
        "output_path": "fonts/planetaire-mono-text-latin-400-normal.woff2",
        "public_url": "/kpress-static/@d5d8f1b526343e97/v0.3.12/fonts/planetaire-mono-text-latin-400-normal.woff2",
        "entry_point": false,
        "loading": "resource"
      },
      {
        "id": "fonts/planetaire-mono-text-latin-700-normal.woff2",
        "kind": "package",
        "path": "fonts/planetaire-mono-text-latin-700-normal.woff2",
        "mode": "hosted",
        "media_type": "font/woff2",
        "content_hash": "5b01f48d9a28b265",
        "output_path": "fonts/planetaire-mono-text-latin-700-normal.woff2",
        "public_url": "/kpress-static/@d5d8f1b526343e97/v0.3.12/fonts/planetaire-mono-text-latin-700-normal.woff2",
        "entry_point": false,
        "loading": "resource"
      },
      {
        "id": "fonts/planetaire-mono-text-latin-400-italic.woff2",
        "kind": "package",
        "path": "fonts/planetaire-mono-text-latin-400-italic.woff2",
        "mode": "hosted",
        "media_type": "font/woff2",
        "content_hash": "079d54b75f6d5822",
        "output_path": "fonts/planetaire-mono-text-latin-400-italic.woff2",
        "public_url": "/kpress-static/@d5d8f1b526343e97/v0.3.12/fonts/planetaire-mono-text-latin-400-italic.woff2",
        "entry_point": false,
        "loading": "resource"
      },
      {
        "id": "fonts/planetaire-mono-text-latin-700-italic.woff2",
        "kind": "package",
        "path": "fonts/planetaire-mono-text-latin-700-italic.woff2",
        "mode": "hosted",
        "media_type": "font/woff2",
        "content_hash": "4665ca22f8e64518",
        "output_path": "fonts/planetaire-mono-text-latin-700-italic.woff2",
        "public_url": "/kpress-static/@d5d8f1b526343e97/v0.3.12/fonts/planetaire-mono-text-latin-700-italic.woff2",
        "entry_point": false,
        "loading": "resource"
      }
    ],
    "import_map": {}
  },
  "diagnostics": [],
  "widgets": {},
  "model": {
    "version": 1,
    "title": "README.md",
    "route": "",
    "profile": "document",
    "headings": [],
    "widgets": {}
  },
  "sanitizer_diagnostics": [],
  "raw_versions": {}
}
? 0
```

## Test: rendering a transformed source through a POST body

`--data` sends the body, which is the path the browser uses when the Source view has
been transformed.
It reaches a different branch of the handler than the query form above:
the rendered heading and paragraph below come from `source_text`, not from the file on
disk, which is what proves the override took effect.
The asset manifest is the one pinned in full by the test above, so its lines are elided
here.

```console
$ metab api /api/kpress/render -C shellroot --data shellroot/render.json
api: /api/kpress/render
status: 200
{
  "type": "kpress-rendered-document",
  "html": "<svg xmlns=\"http://www.w3.org/2000/svg\" style=\"display: none\">[..]</svg>\n<article class=\"kpress kpress-doc kpress-print-surface\" data-kpress-profile=\"document\" data-kpress-fonts=\"custom\" data-kpress-card=\"on\" data-kpress-table-wide-min-columns=\"6\" data-kpress-table-wide-min-row-chars=\"100\" aria-label=\"README.md\"><div class=\"kpress-doc-layout kpress-content-with-toc\"><div class=\"kpress-prose kpress-long-text\"><h1 id=\"overridden\">Overridden</h1>\n<p>Body.</p></div></div></article>",
  "profile": "document",
  "printable": true,
  "assets": {
...
  },
  "diagnostics": [],
  "widgets": {},
  "model": {
    "version": 1,
    "title": "README.md",
    "route": "",
    "profile": "document",
    "headings": [],
    "widgets": {}
  },
  "sanitizer_diagnostics": [],
  "raw_versions": {}
}
? 0
```

## Test: export refuses a GET

```console
$ metab api /api/kpress/export -C shellroot
api: /api/kpress/export
status: 405
Method Not Allowed
Error: /api/kpress/export returned HTTP 405
? 1
```

## Test: exporting a document writes it and reports the build

This is the one golden that writes.
The tryscript sandbox is created per run and discarded after it, the report’s paths
normalize to `<ROOT>`, and the content hash is stable across runs and across sandbox
paths -- so the write is deterministic evidence rather than a source of churn.
It runs last so no earlier test sees the written file.

```console
$ metab api /api/kpress/export -C shellroot --data shellroot/export.json
api: /api/kpress/export
status: 200
{
  "type": "kpress-export-report",
  "report": {
    "schema_version": "kpress-build-manifest-v2",
    "output_dir": "<ROOT>",
    "files": [
      {
        "path": "out.html",
        "kind": "html",
        "content_hash": "8692e29b2f14ad92",
        "size": 10902,
        "applied_pipeline": []
      }
    ],
    "assets": [],
    "routes": {},
    "diagnostics": [],
    "pipeline": []
  },
  "destination": "<ROOT>/out.html"
}
? 0
```
