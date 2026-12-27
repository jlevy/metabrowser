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
  mkdir -p shellroot &&
  printf '# Sample\n\nHello.\n' > shellroot/README.md &&
  printf '{"path": "README.md", "view": "rendered", "destination": "out.html"}\n'
  > shellroot/export.json &&
  touch -t 202311142213.20 shellroot/README.md shellroot/export.json shellroot
---
# Golden tests: document export

`/api/kpress/export` writes a rendered document to a destination inside the served root
and returns the build manifest.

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

The tryscript sandbox is created per run and discarded after it, the report’s paths
normalize to `<ROOT>`, and the content hash is stable across runs and across sandbox
paths -- so the write is deterministic evidence rather than a source of churn.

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
