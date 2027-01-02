---
sandbox: true
path:
  - ../../.venv/bin
env:
  TERM: "dumb"
  TZ: "UTC"
  METABROWSER_PLUGINS_DIRS: ""
  METABROWSER_LOG_LEVEL: "WARNING"
before: |-
  uv --config-file "$TRYSCRIPT_TEST_DIR/../../uv.toml" run --frozen --no-sync --project "$TRYSCRIPT_TEST_DIR/../.." python -c '
  import bz2, gzip, lzma, os, pathlib, zlib
  from metabrowser.gz_io import compress_zstd
  root = pathlib.Path("root")
  root.mkdir()
  files = {
      "notes.md.zst": compress_zstd(b"# Compressed Note\n\nStreamed from zstd.\n"),
      "data.json.bz2": bz2.compress(b"{\"codec\":\"bzip2\",\"ok\":true}\n"),
      "metrics.csv.xz": lzma.compress(b"name,value\nalpha,10\nbeta,20\n"),
      "log.txt.zlib": zlib.compress(b"hello zlib\n"),
      "readme.txt.gz": gzip.compress(b"hello gzip\n", mtime=0),
      "Makefile.zst": compress_zstd(b"all:\n\techo ok\n"),
      "bundle.tar.zst": compress_zstd(b"tar-archive-payload"),
      "broken.txt.xz": b"not-valid-xz-data",
  }
  for name, data in files.items():
      p = root / name
      p.write_bytes(data)
      os.utime(p, (1700000000, 1700000000))
  '
---
# Golden tests: transparent single-file compression streaming

Single-file compressed formats (`.gz`, `.zst`, `.zlib`, `.bz2`, `.xz`) unwrap their
inner extension for kind classification, view selection, structured parsing, and table
rows, while keeping container archives like `.tar.zst` out of single-file streaming and
returning structured errors on corrupt payloads.

## Test: a zstd Markdown file opens with Markdown views

```console
$ metab show notes.md.zst -C root
show: notes.md.zst
route: /view/notes.md.zst
object: file notes.md.zst
kind: markdown
views: rendered (default, key V), source (key S)
model: text envelope; size=48 content_bytes=39 content_truncated=False
? 0
```

## Test: `/api/file` returns decompressed content and codec metadata across codecs

```console
$ metab api '/api/file?path=notes.md.zst' -C root
api: /api/file?path=notes.md.zst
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
  "path": "notes.md.zst",
  "ext": ".md",
  "size": 48,
  "mtime": 1700000000.0,
  "mtime_hash": "[..]",
  "content": "# Compressed Note\n\nStreamed from zstd.\n",
  "content_offset": 0,
  "content_bytes": 39,
  "bytes_read": 39,
  "content_truncated": false,
  "content_preview_limit": 524288,
  "content_max_preview_limit": 16777216,
  "highlight_disabled": false,
  "size_uncompressed": 39,
  "logical_ext": ".md",
  "compressed": true,
  "compression": "zstd"
}
? 0
```

```console
$ metab api '/api/file?path=data.json.bz2' -C root
api: /api/file?path=data.json.bz2
status: 200
{
  "type": "text",
  "kind": "structured",
  "views": [
    {
      "id": "table",
      "label": "Values",
      "key": "a",
      "default": true,
      "container_class": "content-body table-view-host",
      "printable": true,
      "print_profile": "table",
      "render_runtime": "client"
    },
    {
      "id": "tree",
      "label": "Tree",
      "key": "v",
      "default": false,
      "container_class": "content-body",
      "printable": false,
      "print_profile": "plain",
      "render_runtime": null
    },
    {
      "id": "source",
      "label": "Source",
      "key": "s",
      "default": false,
      "container_class": "content-body",
      "printable": true,
      "print_profile": "source",
      "render_runtime": "client"
    }
  ],
  "path": "data.json.bz2",
  "ext": ".json",
  "size": 68,
  "mtime": 1700000000.0,
  "mtime_hash": "[..]",
  "content": "{\"codec\":\"bzip2\",\"ok\":true}\n",
  "content_offset": 0,
  "content_bytes": 28,
  "bytes_read": 28,
  "content_truncated": false,
  "content_preview_limit": 524288,
  "content_max_preview_limit": 16777216,
  "highlight_disabled": false,
  "size_uncompressed": 28,
  "logical_ext": ".json",
  "compressed": true,
  "compression": "bzip2"
}
? 0
```

```console
$ metab api '/api/file?path=Makefile.zst' -C root
api: /api/file?path=Makefile.zst
status: 200
{
  "type": "text",
  "kind": "text",
  "views": [
    {
      "id": "source",
      "label": "Source",
      "default": true,
      "container_class": "content-body metabrowser-source-host",
      "printable": true,
      "print_profile": "source",
      "render_runtime": "client"
    }
  ],
  "path": "Makefile.zst",
  "ext": "",
  "size": 23,
  "mtime": 1700000000.0,
  "mtime_hash": "[..]",
  "content": "all:\n\techo ok\n",
  "content_offset": 0,
  "content_bytes": 14,
  "bytes_read": 14,
  "content_truncated": false,
  "content_preview_limit": 524288,
  "content_max_preview_limit": 16777216,
  "highlight_disabled": false,
  "size_uncompressed": 14,
  "logical_ext": "",
  "compressed": true,
  "compression": "zstd"
}
? 0
```

## Test: compressed tables stream directly through `/api/plugin/table/rows`

```console
$ metab api '/api/plugin/table/rows?path=metrics.csv.xz&cols=name&cols=value' -C root
api: /api/plugin/table/rows?path=metrics.csv.xz&cols=name&cols=value
status: 200
{
  "type": "table_rows",
  "path": "metrics.csv.xz",
  "table": "",
  "generation": "[..]",
  "columns": [
    "name",
    "value"
  ],
  "rows": [
    {
      "key": "@1",
      "cells": {
        "name": "alpha",
        "value": 10
      }
    },
    {
      "key": "@2",
      "cells": {
        "name": "beta",
        "value": 20
      }
    }
  ],
  "next_after": null,
  "complete": true,
  "truncated": false,
  "reason": null,
  "count": 2,
  "count_complete": true,
  "estimate": null,
  "skipped": 0,
  "examined": null,
  "searched": null,
  "sort_refused": null,
  "limit": 100
}
? 0
```

## Test: container archives stay binary and are not unwrapped

```console
$ metab show bundle.tar.zst -C root
show: bundle.tar.zst
route: /view/bundle.tar.zst
object: file bundle.tar.zst
kind: binary
views: bytes (default)
model: binary envelope; size=28
? 0
```

## Test: corrupt compressed payloads return a structured error envelope

```console
$ metab api '/api/file?path=broken.txt.xz' -C root
api: /api/file?path=broken.txt.xz
status: 200
{
  "type": "error",
  "kind": "error",
  "views": [],
  "path": "broken.txt.xz",
  "size": 17,
  "mtime": 1700000000.0,
  "error": "This compressed file is damaged.",
  "detail": "invalid xz stream: [..]",
  "logical_ext": ".txt",
  "compressed": true,
  "compression": "xz"
}
? 0
```
