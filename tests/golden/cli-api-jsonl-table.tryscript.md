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
  mkdir -p jsonlroot &&
  printf '{"name":"Ada","age":36,"score":1.5,"joined":"2020-01-02","seen":"2024-01-02T09:00:00Z","active":true,"tags":["math","engines"],"meta":{"born":1815}}\n{"name":"Bob","age":29,"score":2.25,"joined":"2021-03-04","seen":"2024-01-03T10:30:00Z","active":false,"tags":[],"meta":null}\n{"name":"Cy","age":null,"score":3,"joined":"2019-12-31","seen":"2024-01-01T08:00:00Z","active":true,"tags":["ops"]}\n' > jsonlroot/people.jsonl &&
  printf '{"host":"alpha","ms":12.5,"ok":true}\n{"host":"beta","ms":4.0,"ok":false}\n' > jsonlroot/metrics.ndjson &&
  printf '{"name":"Ada","n":1}\n{broken json\n[1,2,3]\n{"name":"Bob","n":2}\n' > jsonlroot/mixed.jsonl &&
  printf '1\n2\n3\n' > jsonlroot/scalars.jsonl &&
  printf 'not json\n' > jsonlroot/broken.jsonl &&
  printf '{"ts":"2026-01-01T00:00:00Z","kind":"http.request","duration_ms":12}\n' > jsonlroot/events-20260101T000000Z-p1-001.jsonl &&
  touch -t 202311142213.20 jsonlroot/people.jsonl jsonlroot/metrics.ndjson jsonlroot/mixed.jsonl jsonlroot/scalars.jsonl jsonlroot/broken.jsonl jsonlroot/events-20260101T000000Z-p1-001.jsonl
---
# Golden tests: the table routes over generic JSONL and NDJSON

Generic `.jsonl` and `.ndjson` streams classify as `unknown-jsonl`, exposing Log, Table,
and Raw JSON views. Their Table view is served by `/api/plugin/table/*` through the
`unknown-jsonl` table source adapter: each non-blank JSON object line becomes a
positional row (`@<n>`), fields are inferred from the leading valid objects (including
homogeneous scalar lists as `list: true`), malformed or non-object lines mixed with
valid objects are kept with `$parse_error` and `$raw` diagnostic fields, and streams
with no JSON objects are refused with `source_unreadable`.

A generation is the file’s identity, size, and modification time, so it differs from one
checkout to the next and the transcripts elide it.

## Test: generic JSONL and NDJSON files expose Log, Table, and Raw JSON

```console
$ metab show people.jsonl -C jsonlroot
show: people.jsonl
route: /view/people.jsonl
object: file people.jsonl
kind: unknown-jsonl
views: log (default, key V), table (key A), raw (key S), tail (key L)
model: jsonl envelope; size=[..]
? 0
```

```console
$ metab show metrics.ndjson -C jsonlroot
show: metrics.ndjson
route: /view/metrics.ndjson
object: file metrics.ndjson
kind: unknown-jsonl
views: log (default, key V), table (key A), raw (key S), tail (key L)
model: jsonl envelope; size=[..]
? 0
```

```console
$ metab api '/api/plugin/table/tables?path=metrics.ndjson' -C jsonlroot
api: /api/plugin/table/tables?path=metrics.ndjson
status: 200
{
  "type": "table_list",
  "path": "metrics.ndjson",
  "generation": "[..]",
  "tables": [
    {
      "id": "",
      "label": "metrics.ndjson",
      "group": "tables",
      "keyed": false,
      "estimate": null,
      "path": "metrics.ndjson"
    }
  ]
}
? 0
```

## Test: schema infers scalar types, dates, homogeneous scalar lists, and nested JSON

```console
$ metab api '/api/plugin/table/schema?path=people.jsonl' -C jsonlroot > schema.txt
? 0
```

```console
$ grep -E '^      "(name|type|list|sortable|filterable|numeric)":|^  "key":' schema.txt
  "key": [],
      "name": "name",
      "type": "text",
      "list": false,
      "sortable": true,
      "filterable": true,
      "numeric": false
      "name": "age",
      "type": "integer",
      "list": false,
      "sortable": true,
      "filterable": true,
      "numeric": true
      "name": "score",
      "type": "real",
      "list": false,
      "sortable": true,
      "filterable": true,
      "numeric": true
      "name": "joined",
      "type": "date",
      "list": false,
      "sortable": true,
      "filterable": true,
      "numeric": false
      "name": "seen",
      "type": "datetime",
      "list": false,
      "sortable": true,
      "filterable": true,
      "numeric": false
      "name": "active",
      "type": "boolean",
      "list": false,
      "sortable": true,
      "filterable": true,
      "numeric": false
      "name": "tags",
      "type": "text",
      "list": true,
      "sortable": false,
      "filterable": true,
      "numeric": false
      "name": "meta",
      "type": "json",
      "list": false,
      "sortable": false,
      "filterable": true,
      "numeric": false
? 0
```

## Test: rows, sorting, filtering, and search over JSONL and NDJSON

```console
$ metab api '/api/plugin/table/rows?path=people.jsonl&sort=age&order=desc&cols=name&cols=age&cols=tags&cols=meta' -C jsonlroot
api: /api/plugin/table/rows?path=people.jsonl&sort=age&order=desc&cols=name&cols=age&cols=tags&cols=meta
status: 200
{
  "type": "table_rows",
  "path": "people.jsonl",
  "table": "",
  "generation": "[..]",
  "columns": [
    "name",
    "age",
    "tags",
    "meta"
  ],
  "rows": [
    {
      "key": "@1",
      "cells": {
        "name": "Ada",
        "age": 36,
        "tags": [
          "math",
          "engines"
        ],
        "meta": {
          "json": {
            "born": 1815
          }
        }
      }
    },
    {
      "key": "@2",
      "cells": {
        "name": "Bob",
        "age": 29,
        "tags": [],
        "meta": null
      }
    },
    {
      "key": "@3",
      "cells": {
        "name": "Cy",
        "age": null,
        "tags": [
          "ops"
        ]
      }
    }
  ],
  "next_after": null,
  "complete": true,
  "truncated": false,
  "reason": null,
  "count": 3,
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

```console
$ metab api '/api/plugin/table/rows?path=people.jsonl&f.tags=contains:engines&cols=name' -C jsonlroot
api: /api/plugin/table/rows?path=people.jsonl&f.tags=contains:engines&cols=name
status: 200
{
  "type": "table_rows",
  "path": "people.jsonl",
  "table": "",
  "generation": "[..]",
  "columns": [
    "name"
  ],
  "rows": [
    {
      "key": "@1",
      "cells": {
        "name": "Ada"
      }
    }
  ],
  "next_after": null,
  "complete": true,
  "truncated": false,
  "reason": null,
  "count": 1,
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

```console
$ metab api '/api/plugin/table/rows?path=people.jsonl&q=ops&cols=name' -C jsonlroot
api: /api/plugin/table/rows?path=people.jsonl&q=ops&cols=name
status: 200
{
  "type": "table_rows",
  "path": "people.jsonl",
  "table": "",
  "generation": "[..]",
  "columns": [
    "name"
  ],
  "rows": [
    {
      "key": "@3",
      "cells": {
        "name": "Cy"
      }
    }
  ],
  "next_after": null,
  "complete": true,
  "truncated": false,
  "reason": null,
  "count": 1,
  "count_complete": true,
  "estimate": null,
  "skipped": 0,
  "examined": null,
  "searched": [
    "name",
    "age",
    "score",
    "joined",
    "seen",
    "active",
    "tags"
  ],
  "sort_refused": null,
  "limit": 100
}
? 0
```

```console
$ metab api '/api/plugin/table/rows?path=metrics.ndjson&sort=ms' -C jsonlroot
api: /api/plugin/table/rows?path=metrics.ndjson&sort=ms
status: 200
{
  "type": "table_rows",
  "path": "metrics.ndjson",
  "table": "",
  "generation": "[..]",
  "columns": [
    "host",
    "ms",
    "ok"
  ],
  "rows": [
    {
      "key": "@2",
      "cells": {
        "host": "beta",
        "ms": 4.0,
        "ok": false
      }
    },
    {
      "key": "@1",
      "cells": {
        "host": "alpha",
        "ms": 12.5,
        "ok": true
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

## Test: record and card routes

```console
$ metab api '/api/plugin/table/record?path=people.jsonl&key=@1&generation=stale' -C jsonlroot
api: /api/plugin/table/record?path=people.jsonl&key=@1&generation=stale
status: 200
{
  "type": "table_record",
  "path": "people.jsonl",
  "table": "",
  "key": "@1",
  "positional": true,
  "generation": "[..]",
  "generation_moved": true,
  "cells": {
    "name": "Ada",
    "age": 36,
    "score": 1.5,
    "joined": "2020-01-02",
    "seen": "2024-01-02T09:00:00Z",
    "active": true,
    "tags": [
      "math",
      "engines"
    ],
    "meta": {
      "json": {
        "born": 1815
      }
    }
  },
  "referenced_by": []
}
? 0
```

```console
$ metab api '/api/plugin/table/card?path=metrics.ndjson&key=@1' -C jsonlroot
api: /api/plugin/table/card?path=metrics.ndjson&key=@1
status: 200
{
  "type": "table_card",
  "path": "metrics.ndjson",
  "table": "",
  "key": "@1",
  "generation": "[..]",
  "label": "alpha",
  "cells": {
    "ms": 12.5,
    "ok": true
  }
}
? 0
```

## Test: mixed malformed and non-object lines keep honest diagnostics

```console
$ metab api '/api/plugin/table/rows?path=mixed.jsonl&f.$parse_error=notnull' -C jsonlroot
api: /api/plugin/table/rows?path=mixed.jsonl&f.$parse_error=notnull
status: 200
{
  "type": "table_rows",
  "path": "mixed.jsonl",
  "table": "",
  "generation": "[..]",
  "columns": [
    "name",
    "n",
    "$parse_error",
    "$raw"
  ],
  "rows": [
    {
      "key": "@2",
      "cells": {
        "$parse_error": "invalid JSON: Expecting property name enclosed in double quotes",
        "$raw": "{broken json"
      }
    },
    {
      "key": "@3",
      "cells": {
        "$parse_error": "expected a JSON object, got a list",
        "$raw": "[1,2,3]"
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

```console
$ metab api '/api/plugin/table/record?path=mixed.jsonl&key=@2' -C jsonlroot
api: /api/plugin/table/record?path=mixed.jsonl&key=@2
status: 200
{
  "type": "table_record",
  "path": "mixed.jsonl",
  "table": "",
  "key": "@2",
  "positional": true,
  "generation": "[..]",
  "generation_moved": null,
  "cells": {
    "$parse_error": "invalid JSON: Expecting property name enclosed in double quotes",
    "$raw": "{broken json"
  },
  "diagnostics": [
    "Line 2: invalid JSON: Expecting property name enclosed in double quotes"
  ],
  "referenced_by": []
}
? 0
```

## Test: streams with no JSON objects and specialized log kinds are refused

```console
$ metab api '/api/plugin/table/schema?path=scalars.jsonl' -C jsonlroot
api: /api/plugin/table/schema?path=scalars.jsonl
status: 422
{
  "type": "table_error",
  "path": "scalars.jsonl",
  "code": "source_unreadable",
  "error": "This JSONL file does not hold JSON objects to show as a table.",
  "detail": "Line 1: expected a JSON object, got a number"
}
Error: /api/plugin/table/schema?path=scalars.jsonl returned HTTP 422
? 1
```

```console
$ metab api '/api/plugin/table/schema?path=broken.jsonl' -C jsonlroot
api: /api/plugin/table/schema?path=broken.jsonl
status: 422
{
  "type": "table_error",
  "path": "broken.jsonl",
  "code": "source_unreadable",
  "error": "This JSONL file does not hold JSON objects to show as a table.",
  "detail": "Line 1: invalid JSON: Expecting value"
}
Error: /api/plugin/table/schema?path=broken.jsonl returned HTTP 422
? 1
```

```console
$ metab api '/api/plugin/table/schema?path=events-20260101T000000Z-p1-001.jsonl' -C jsonlroot
api: /api/plugin/table/schema?path=events-20260101T000000Z-p1-001.jsonl
status: 404
{
  "type": "table_error",
  "path": "events-20260101T000000Z-p1-001.jsonl",
  "code": "not_a_table_source",
  "error": "files of kind 'event-log' are not tables",
  "kind": "event-log"
}
Error: /api/plugin/table/schema?path=events-20260101T000000Z-p1-001.jsonl returned HTTP 404
? 1
```

<!-- This document follows common-doc-guidelines.md.
See github.com/jlevy/practical-prose and review guidelines before editing.
-->
