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
  mkdir -p apiroot titledroot &&
  printf '# Sample\n\nHello.\n' > apiroot/README.md &&
  printf 'plain\n' > apiroot/notes.txt &&
  printf '%s\n' '---' 'title: A document title' 'author: Ada' '---' '# A heading' > titledroot/titled.md &&
  touch -t 202311142213.20 apiroot/README.md apiroot/notes.txt apiroot titledroot/titled.md
---
# Golden tests: `--api` wire parity

`--api` issues one route through the real ASGI stack — the same middleware, routing, and
serialization the browser reaches — and prints the normalized envelope.
`--walk` and `--diff` reach their models through the library instead, so they prove the
model and not the wire.

The fixture pins mtimes (`touch -t` under `TZ=UTC`, epoch 1700000000) so timestamps are
deterministic, and the served root normalizes to `<ROOT>` so the sandbox path never
reaches the transcript.

## Test: a tree envelope through the route

```console
$ metab apiroot --api '/api/tree?depth=1'
api: /api/tree?depth=1
status: 200
{
  "root": "<ROOT>",
  "tree": [
    {
      "name": "README.md",
      "path": "README.md",
      "type": "file",
      "size": 17,
      "mtime": 1700000000.0,
      "ext": ".md"
    },
    {
      "name": "notes.txt",
      "path": "notes.txt",
      "type": "file",
      "size": 6,
      "mtime": 1700000000.0,
      "ext": ".txt"
    }
  ],
  "filtered": null,
  "tally_cache_status": "done",
  "tally_cache_max_files": 1000000,
  "summary": null,
  "file_type_registry": null,
  "extensions": null,
  "canonical_extensions": null,
  "type_families": null,
  "type_presets": null,
  "recency_tallies": null
}
? 0
```

## Test: file link metadata when no title is declared

```console
$ metab apiroot --api '/api/file?path=README.md&metadata=1' --format json
{
  "size": 17,
  "mtime": 1700000000.0
}
? 0
```

## Test: file link metadata for a titled document

```console
$ metab titledroot --api '/api/file?path=titled.md&metadata=1' --format json
{
  "size": 56,
  "mtime": 1700000000.0,
  "title": "A document title"
}
? 0
```

## Test: a file selection carries its kind and view list

This is the surface the parity plan called the biggest gap: `/api/file` decides the tabs
a reader sees, and nothing outside a browser proved it.

```console
$ metab apiroot --api '/api/file?path=README.md'
api: /api/file?path=README.md
status: 200
{
  "type": "text",
  "kind": "markdown",
  "views": [
    {
      "id": "rendered",
      "label": "Document",
      "key": "v",
      "default": true,
      "container_class": "content-body metabrowser-kpress-host md-body",
      "printable": true,
      "print_profile": "document",
      "render_runtime": "kpress"
    },
    {
      "id": "source",
      "label": "Source",
      "key": "s",
      "default": false,
      "container_class": "content-body metabrowser-source-host",
      "printable": true,
      "print_profile": "source",
      "render_runtime": "client"
    }
  ],
  "path": "README.md",
  "ext": ".md",
  "size": 17,
  "mtime": 1700000000.0,
  "mtime_hash": "README_md_17_1700000000000000000_g2zgranz5n3p809yrp44i27596jw754",
  "content": "# Sample\n\nHello.\n",
  "content_offset": 0,
  "content_bytes": 17,
  "bytes_read": 17,
  "content_truncated": false,
  "content_preview_limit": 524288,
  "content_max_preview_limit": 16777216,
  "highlight_disabled": false
}
? 0
```

## Test: query parameters are parsed by the route, not the library

A type filter reaches the route and changes the envelope: `notes.txt` drops out and a
`filtered` summary appears.
A library-level transcript cannot show this.

```console
$ metab apiroot --api '/api/tree?depth=1&types=.md'
api: /api/tree?depth=1&types=.md
status: 200
{
  "root": "<ROOT>",
  "tree": [
    {
      "name": "README.md",
      "path": "README.md",
      "type": "file",
      "size": 17,
      "mtime": 1700000000.0,
      "ext": ".md"
    }
  ],
  "filtered": {
    "files": 1,
    "size": 17,
    "entries": 1
  },
  "tally_cache_status": "done",
  "tally_cache_max_files": 1000000,
  "summary": null,
  "file_type_registry": null,
  "extensions": null,
  "canonical_extensions": null,
  "type_families": null,
  "type_presets": null,
  "recency_tallies": null
}
? 0
```

## Test: the content window and its truncation state

`limit` and `offset` bound the content window.
Both are parsed by the route, so a truncated read needs no large fixture -- and a
library-level transcript could not show either parameter taking effect.

```console
$ metab apiroot --api '/api/file?path=README.md&limit=4'
api: /api/file?path=README.md&limit=4
status: 200
{
  "type": "text",
  "kind": "markdown",
  "views": [
    {
      "id": "rendered",
      "label": "Document",
      "key": "v",
      "default": true,
      "container_class": "content-body metabrowser-kpress-host md-body",
      "printable": true,
      "print_profile": "document",
      "render_runtime": "kpress"
    },
    {
      "id": "source",
      "label": "Source",
      "key": "s",
      "default": false,
      "container_class": "content-body metabrowser-source-host",
      "printable": true,
      "print_profile": "source",
      "render_runtime": "client"
    }
  ],
  "path": "README.md",
  "ext": ".md",
  "size": 17,
  "mtime": 1700000000.0,
  "mtime_hash": "README_md_17_1700000000000000000_g2zgranz5n3p809yrp44i27596jw754",
  "content": "# Sa",
  "content_offset": 0,
  "content_bytes": 4,
  "bytes_read": 4,
  "content_truncated": true,
  "content_preview_limit": 4,
  "content_max_preview_limit": 16777216,
  "highlight_disabled": false
}
? 0
```

## Test: a second window reports its offset

```console
$ metab apiroot --api '/api/file?path=README.md&offset=9&limit=8'
api: /api/file?path=README.md&offset=9&limit=8
status: 200
{
  "type": "text_chunk",
  "path": "README.md",
  "size": 17,
  "mtime": 1700000000.0,
  "mtime_hash": "README_md_17_1700000000000000000_g2zgranz5n3p809yrp44i27596jw754",
  "content": "\nHello.\n",
  "content_offset": 9,
  "content_bytes": 8,
  "bytes_read": 17,
  "content_truncated": false,
  "content_preview_limit": 8,
  "content_max_preview_limit": 16777216,
  "highlight_disabled": false
}
? 0
```

## Test: a format asked for is that document alone

`--format json` or `--format yaml` prints the envelope with nothing above it, so a tool
can parse stdout, and the exit status carries the outcome.
Without one, the route and the status come first, as in every other transcript here.

```console
$ metab apiroot --api /api/git/repo --format json
{
  "is_repo": false,
  "root": null,
  "head": null,
  "reason": "not_a_repo"
}
? 0
```

A route that answers outside 2xx still prints its envelope and exits non-zero, with the
error on stderr, and a body that is not JSON is one string, so stdout still parses.

```console
$ metab apiroot --api '/api/file?path=missing.md' --format json
{
  "summary": "Could not open this file.",
  "error": "This file is no longer available."
}
Error: /api/file?path=missing.md returned HTTP 404
? 1
```

```console
$ metab apiroot --api /api/plugin/github/pull-refresh --format json
"Method Not Allowed"
Error: /api/plugin/github/pull-refresh returned HTTP 405
? 1
```

```console
$ metab apiroot --api '/api/tree?depth=1' --format yaml
root: <ROOT>
tree:
- name: README.md
  path: README.md
  type: file
  size: 17
  mtime: 1700000000.0
  ext: .md
- name: notes.txt
  path: notes.txt
  type: file
  size: 6
  mtime: 1700000000.0
  ext: .txt
filtered: null
tally_cache_status: done
tally_cache_max_files: 1000000
summary: null
file_type_registry: null
extensions: null
canonical_extensions: null
type_families: null
type_presets: null
recency_tallies: null
? 0
```

## Test: a missing path reports its status and exits non-zero

```console
$ metab apiroot --api '/api/file?path=missing.md'
api: /api/file?path=missing.md
status: 404
{
  "summary": "Could not open this file.",
  "error": "This file is no longer available."
}
Error: /api/file?path=missing.md returned HTTP 404
? 1
```

## Test: a route outside the API surface is rejected

```console
$ metab apiroot --api /etc/passwd
Error: route must begin with /api/; got /etc/passwd
? 1
```
