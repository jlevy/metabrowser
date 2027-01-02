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
  mkdir -p showroot/docs 'showroot/docs%1' &&
  printf '# Sample\n\nHello.\n' > showroot/README.md &&
  printf 'plain text\n' > showroot/notes.txt &&
  printf '{"name": "sample", "version": 1}\n' > showroot/data.json &&
  printf 'name,n\nada,1\n' > showroot/table.csv &&
  printf -- '--- a/x\n+++ b/x\n@@ -1 +1 @@\n-old\n+new\n' > showroot/change.patch &&
  printf '{"type":"system","subtype":"init","session_id":"s1","model":"m1"}\n' > showroot/session.jsonl &&
  printf '{"event":"start"}\n{"event":"stop"}\n' > showroot/events.jsonl &&
  printf '\000\001\002binary\n' > showroot/blob.bin &&
  printf '\211PNG\r\n\032\n' > showroot/pixel.png &&
  printf '%%PDF-1.4\n%%\342\343\317\323\n' > showroot/paper.pdf &&
  printf '<!doctype html>\n<title>Page</title>\n<p>Hello</p>\n' > showroot/page.html &&
  printf '<div class="card">hello</div>\n' > showroot/card.html &&
  printf 'nested\n' > showroot/docs/a.md &&
  printf '# First\n' > 'showroot/%41.md' &&
  printf '# Second sibling\n' > 'showroot/%2541.md' &&
  printf 'nested percent\n' > 'showroot/docs%1/note%.txt' &&
  printf 'flowchart LR\n  A --> B\n' > showroot/flow.mmd &&
  touch -t 202311142213.20 showroot/README.md showroot/notes.txt showroot/data.json showroot/table.csv showroot/flow.mmd
  showroot/change.patch showroot/session.jsonl showroot/events.jsonl showroot/blob.bin
  showroot/pixel.png showroot/paper.pdf showroot/page.html showroot/card.html showroot/docs/a.md
  'showroot/%41.md' 'showroot/%2541.md' 'showroot/docs%1/note%.txt' showroot/docs
  'showroot/docs%1' showroot
---
# Golden tests: `--show`, the four layers for one selection

`--show` answers “what would the browser do with this path”: the route it resolves to,
the kind it classifies as, the views it offers, and a summary of the model behind them.

This is the transcript for `/api/file`, which decides the tabs a reader sees for every
selection. One file of each built-in kind appears below, so a kind losing a view, or a
view losing its default or changing its key, changes this file.

## Test: markdown

```console
$ metab show README.md -C showroot
show: README.md
route: /view/README.md
object: file README.md
kind: markdown
views: rendered (default, key V), source (key S)
model: text envelope; size=17 content_bytes=17 content_truncated=False
? 0
```

## Test: Mermaid diagram file

A `.mmd` or `.mermaid` file opens on its Diagram view, which draws the file as one
diagram, as GitHub’s Preview does, with its Source a key away.

```console
$ metab show flow.mmd -C showroot
show: flow.mmd
route: /view/flow.mmd
object: file flow.mmd
kind: mermaid
views: diagram (default, key V), source (key S)
model: text envelope; size=23 content_bytes=23 content_truncated=False
? 0
```

## Test: plain text

```console
$ metab show notes.txt -C showroot
show: notes.txt
route: /view/notes.txt
object: file notes.txt
kind: text
views: source (default)
model: text envelope; size=11 content_bytes=11 content_truncated=False
? 0
```

## Test: structured data

A JSON mapping opens in Values, with Tree and Source available from the same file.

```console
$ metab show data.json -C showroot
show: data.json
route: /view/data.json
object: file data.json
kind: structured
views: table (default, key A), tree (key V), source (key S)
model: text envelope; size=33 content_bytes=33 content_truncated=False
? 0
```

## Test: delimited text

A `.csv` or `.tsv` file is one table, which the `table/*` routes serve
(`cli-api-table.tryscript.md`); its one view is its source text.

```console
$ metab show table.csv -C showroot
show: table.csv
route: /view/table.csv
object: file table.csv
kind: delimited
views: table (default, key V), source (key S)
model: text envelope; size=13 content_bytes=13 content_truncated=False
? 0
```

## Test: a patch file

```console
$ metab show change.patch -C showroot
show: change.patch
route: /view/change.patch
object: file change.patch
kind: diff
views: diff (default)
model: text envelope; size=38 content_bytes=38 content_truncated=False
? 0
```

## Test: an agent session log

```console
$ metab show session.jsonl -C showroot
show: session.jsonl
route: /view/session.jsonl
object: file session.jsonl
kind: agent-log
views: session (default, key E), log (key V), charts (key C), raw (key S), tail (key L)
model: jsonl envelope; size=66
? 0
```

## Test: JSONL with no recognized adapter

```console
$ metab show events.jsonl -C showroot
show: events.jsonl
route: /view/events.jsonl
object: file events.jsonl
kind: unknown-jsonl
views: log (default, key V), table (key A), raw (key S), tail (key L)
model: jsonl envelope; size=35
? 0
```

## Test: binary

```console
$ metab show blob.bin -C showroot
show: blob.bin
route: /view/blob.bin
object: file blob.bin
kind: binary
views: bytes (default)
model: binary envelope; size=10
? 0
```

## Test: image

```console
$ metab show pixel.png -C showroot
show: pixel.png
route: /view/pixel.png
object: file pixel.png
kind: image
views: preview (default)
model: image envelope; size=8
? 0
```

## Test: PDF

```console
$ metab show paper.pdf -C showroot
show: paper.pdf
route: /view/paper.pdf
object: file paper.pdf
kind: pdf
views: preview (default)
model: binary envelope; size=15
? 0
```

## Test: full-page HTML

```console
$ metab show page.html -C showroot
show: page.html
route: /view/page.html
object: file page.html
kind: html
views: preview (default, key V), source (key S)
model: text envelope; size=49 content_bytes=49 content_truncated=False
? 0
```

## Test: HTML fragment

```console
$ metab show card.html -C showroot
show: card.html
route: /view/card.html
object: file card.html
kind: html
views: preview (key V), source (default, key S)
model: text envelope; size=30 content_bytes=30 content_truncated=False
? 0
```

## Test: a folder

```console
$ metab show docs -C showroot
show: docs
route: /view/docs
object: folder docs
kind: folder
views: overview (default, key O), treemap (key M)
model: folder envelope; readme_path=
? 0
```

## Test: JSON output carries the same four layers

```console
$ metab show README.md -C showroot --json
{
  "show": "README.md",
  "route": "/view/README.md",
  "object": {
    "type": "file",
    "id": "README.md"
  },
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
  "model": "text envelope; size=17 content_bytes=17 content_truncated=False"
}
? 0
```

## Test: a container inner path resolves to the entry inside it

`/view/<container>/<inner>` addresses one entry inside a container file.
The URL grammar had no end-to-end coverage before this.

```console
$ metab show change.patch/x.txt -C showroot
show: change.patch/x.txt
route: /view/change.patch/x.txt
object: file change.patch/x.txt
kind: diff
views: diff (default)
model: text envelope; size=0 content_bytes=0 content_truncated=False container=change.patch inner=x.txt
? 0
```

## Test: a browser view route resolves the same as a bare path

```console
$ metab show /view/README.md -C showroot
show: /view/README.md
route: /view/README.md
object: file README.md
kind: markdown
views: rendered (default, key V), source (key S)
model: text envelope; size=17 content_bytes=17 content_truncated=False
? 0
```

## Test: native and browser spellings agree for a literal-percent file

The native name `%41.md` looks like a URL escape, while the browser route encodes its
literal percent as `%25`. Both inputs must select the eight-byte file on disk.

```console
$ metab show '%41.md' -C showroot
show: %41.md
route: /view/%2541.md
object: file %2541.md
kind: markdown
views: rendered (default, key V), source (key S)
model: text envelope; size=8 content_bytes=8 content_truncated=False
? 0
```

```console
$ metab show '/view/%2541.md' -C showroot
show: /view/%2541.md
route: /view/%2541.md
object: file %2541.md
kind: markdown
views: rendered (default, key V), source (key S)
model: text envelope; size=8 content_bytes=8 content_truncated=False
? 0
```

## Test: a canonical-looking native sibling remains distinct

`%2541.md` is also a real native filename.
It is not the canonical identity of the first file when supplied on the command line, so
it resolves to its own route and seventeen-byte model.

```console
$ metab show '%2541.md' -C showroot
show: %2541.md
route: /view/%252541.md
object: file %252541.md
kind: markdown
views: rendered (default, key V), source (key S)
model: text envelope; size=17 content_bytes=17 content_truncated=False
? 0
```

```console
$ metab show '/view/%252541.md' -C showroot
show: /view/%252541.md
route: /view/%252541.md
object: file %252541.md
kind: markdown
views: rendered (default, key V), source (key S)
model: text envelope; size=17 content_bytes=17 content_truncated=False
? 0
```

## Test: literal-percent directories and descendants use the same identity

```console
$ metab show 'docs%1' -C showroot
show: docs%1
route: /view/docs%251
object: folder docs%251
kind: folder
views: overview (default, key O), treemap (key M)
model: folder envelope; readme_path=
? 0
```

```console
$ metab show '/view/docs%251' -C showroot
show: /view/docs%251
route: /view/docs%251
object: folder docs%251
kind: folder
views: overview (default, key O), treemap (key M)
model: folder envelope; readme_path=
? 0
```

```console
$ metab show '/view/docs%251/note%25.txt' -C showroot
show: /view/docs%251/note%25.txt
route: /view/docs%251/note%25.txt
object: file docs%251/note%25.txt
kind: text
views: source (default)
model: text envelope; size=15 content_bytes=15 content_truncated=False
? 0
```

<!-- This document follows common-doc-guidelines.md.
See github.com/jlevy/practical-prose and review guidelines before editing.
-->
