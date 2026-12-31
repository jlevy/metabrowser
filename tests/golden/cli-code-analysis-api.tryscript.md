---
sandbox: true
path:
  - ../fixtures/github-status
  - ../fixtures/fdu-status
  - ../../.venv/bin
env:
  TERM: "dumb"
  TZ: "UTC"
  METABROWSER_PLUGINS_DIRS: ""
  METABROWSER_OPEN_IN: "browser"
before: >-
  mkdir -p coderoot/src coderoot/vendor &&
  printf 'vendor/\n' > coderoot/.gitignore &&
  printf '# Demo\n' > coderoot/README.md &&
  printf 'def main():\n    pass\n' > coderoot/src/app.py &&
  printf 'def dep():\n    pass\n' > coderoot/vendor/dep.py
---
# Golden tests: Code Analysis `/report` and `/graph` routes

Exercises `/api/plugin/code-analysis/report` and `/api/plugin/code-analysis/graph`
through `metab api`, verifying default `ignored=exclude`, 64-bit integer normalization,
0.8.1 clean-subtree graph fallback vs.
native `--ignored` fast path, language filtering, folder-view placement (`code` before
`treemap`), and typed parameter/path refusals.

## Test: /api/plugin/code-analysis/report defaults to ignored=exclude and normalizes 64-bit integers

```console
$ metab api '/api/plugin/code-analysis/report?include_files=1' -C coderoot --json
{
  "schema": "metabrowser.code_analysis.report/1",
  "fdu_schema": "fdu.report/14",
  "generator": "fdu 0.8.1",
  "path": "",
  "age_reference_at": "2026-12-30T01:00:00Z",
  "age_reference_s": 1798603600.0,
  "request": {
    "ignored": "exclude",
    "size": "allocated",
    "time": "changed",
    "depth": 3,
    "limit": 50,
    "type_mix": 6,
    "words_per_page": 250,
    "include_files": true
  },
  "selected": {
    "files": 7,
    "dirs": 1,
    "bytes": 6370,
    "allocated": 28672
  },
  "scanned": {
    "files": 8,
    "dirs": 2,
    "bytes": 6770,
    "allocated": 32768
  },
  ...
  "analysis": {
    "analyze": [
      "lines",
      "code",
      "words"
    ],
    "type_rules_fingerprint": "13905742316352078227",
    "options_fingerprint": "12638149817160282822",
    ...
  },
  "views": {
    "summary": {
      "view": "summary",
      "summary": {
        "files": 7,
        "dirs": 1,
        "bytes": 6370,
        "allocated": 28672,
        "ignored": {
          "files": 0,
          "dirs": 0,
          "bytes": 0,
          "allocated": 0
        },
        "newest_file_time_s": 1798600000.0,
        "newest_file_time_at": "2026-12-30T03:06:40Z"
      }
    },
    "tree": {
      ...
    },
    "code": {
      "view": "code",
      "code": {
        "population": "exclude",
        "share_metric": "code_lines",
        "analyzed_languages": 2,
        "selected": {
          "source_files": 6,
          "analyzed_files": 6,
          "code_lines": 134,
          "comment_lines": 13,
          "blank_lines": 21,
          "missing_records": 0,
          "coverage": {
            "analyzed": 6
          }
        },
        ...
      }
    },
    "documents": {
      ...
    },
    "languages": {
      ...
    },
    "families": {
      ...
    },
    "types": {
      ...
    },
    "extensions": {
      ...
    },
    "ages": {
      ...
    },
    "largest": {
      ...
    },
    "recent": {
      ...
    }
  },
  "files": [
    {
      "path": "src/core.py",
      "served_path": "src/core.py",
      "bytes": 2400,
      "allocated": 4096,
      "ignored": false,
      "time_at": "2026-12-30T00:00:00Z",
      "time_s": 1798600000.0,
      "age_s": 3600.0,
      "file_type": "python",
      "family": "code",
      "code_lines": 50,
      "comment_lines": 6,
      "blank_lines": 8,
      "physical_lines": 64,
      "paragraphs": 5,
      "document_words": 220
    },
    ...
  ],
  "files_bound": {
    "shown": 7,
    "total": 7
  }
}
? 0
```

## Test: /api/plugin/code-analysis/report switches to ignored=include

```console
$ metab api '/api/plugin/code-analysis/report?ignored=include' -C coderoot --json
{
  "schema": "metabrowser.code_analysis.report/1",
  "fdu_schema": "fdu.report/14",
  "generator": "fdu 0.8.1",
  "path": "",
  ...
  "request": {
    "ignored": "include",
    ...
  },
  "selected": {
    "files": 8,
    "dirs": 1,
    "bytes": 6770,
    "allocated": 32768
  },
  ...
  "views": {
    "summary": {
      "view": "summary",
      "summary": {
        "files": 8,
        ...
        "ignored": {
          "files": 1,
          "dirs": 0,
          "bytes": 400,
          "allocated": 4096
        },
        ...
      }
    },
    ...
    "code": {
      "view": "code",
      "code": {
        "population": "include",
        "share_metric": "code_lines",
        "analyzed_languages": 2,
        "selected": {
          "source_files": 7,
          "analyzed_files": 7,
          "code_lines": 145,
          ...
        },
        ...
      }
    },
    ...
  }
}
? 0
```

## Test: /api/plugin/code-analysis/graph builds topology, cycles, blast radius, and barcodes (0.8.1 fallback)

```console
$ metab api '/api/plugin/code-analysis/graph' -C coderoot --json
{
  "schema": "metabrowser.code_analysis.graph/1",
  "fdu_schema": "fdu.graph/1",
  "path": "",
  "request": {
    "ignored": "exclude",
    "languages": null,
    "max_files": 500,
    "max_symbols_per_file": 80
  },
  "strategy": "subtree_fallback",
  "complete": true,
  "totals": {
    "files": 6,
    "shown_files": 6,
    "files_truncated": false,
    "edges": 4,
    "shown_edges": 4,
    "symbols": 7,
    "cycles": 1,
    "cycle_files": 2,
    "external_packages": 1,
    "regions": {
      "entry": 1,
      "nucleus": 1,
      "cycle": 2,
      "bedrock": 1,
      "halo": 1
    }
  },
  "languages": [
    "javascript",
    "python"
  ],
  ...
  "files": [
    {
      "path": "src/core.py",
      "served_path": "src/core.py",
      "dir": "src",
      "language": "python",
      "bytes": 2400,
      "allocated": 4096,
      "code_lines": 50,
      "comment_lines": 6,
      "blank_lines": 8,
      "physical_lines": 64,
      "in_degree": 1,
      "out_degree": 1,
      "coupling": 2,
      "blast_radius": 1,
      "downstream_reach": 1,
      "scc_id": null,
      "region": "nucleus",
      "symbol_count": 2,
      "symbols": [
        {
          "name": "Engine",
          "kind": "class",
          "start_line": 3,
          "end_line": 48,
          "modifiers": []
        },
        {
          "name": "run",
          "kind": "method",
          "start_line": 15,
          "end_line": 40,
          "modifiers": [
            "async"
          ]
        }
      ],
      "barcode": [
        ...
      ]
    },
    ...
  ],
  "edges": [
    {
      "source": "src/a.py",
      "target": "src/b.py",
      "weight": 1,
      "kinds": [
        "imports"
      ],
      "in_cycle": true
    },
    {
      "source": "src/app.py",
      "target": "src/core.py",
      "weight": 1,
      "kinds": [
        "imports"
      ],
      "in_cycle": false
    },
    {
      "source": "src/b.py",
      "target": "src/a.py",
      "weight": 1,
      "kinds": [
        "imports"
      ],
      "in_cycle": true
    },
    {
      "source": "src/core.py",
      "target": "src/util.py",
      "weight": 1,
      "kinds": [
        "imports"
      ],
      "in_cycle": false
    }
  ],
  "cycles": [
    {
      "id": 0,
      "size": 2,
      "files": [
        "src/a.py",
        "src/b.py"
      ]
    }
  ],
  "external_deps": [
    {
      "package": "starlette",
      "language": "python",
      "references": 1
    }
  ],
  "subdirectories": [
    {
      "path": "src",
      "file_count": 6,
      "total_sloc": 134,
      "total_symbols": 7,
      "internal_edges": 4,
      "cycle_files": 2
    }
  ],
  "coverage": {
    "admitted_files": 6,
    ...
    "inventory_complete": true,
    "controls_complete": true,
    "notes": []
  }
}
? 0
```

## Test: /api/plugin/code-analysis/graph uses native strategy when fdu supports --ignored on graph

```console
$ FAKE_FDU_STATUS=ok-graph-ignored metab api '/api/plugin/code-analysis/graph?fresh=1' -C coderoot --json
{
  "schema": "metabrowser.code_analysis.graph/1",
  "fdu_schema": "fdu.graph/1",
  "path": "",
  ...
  "strategy": "native",
  "complete": true,
  "totals": {
    "files": 6,
    "shown_files": 6,
    "files_truncated": false,
    "edges": 4,
    "shown_edges": 4,
    "symbols": 7,
    "cycles": 1,
    "cycle_files": 2,
    "external_packages": 1,
    "regions": {
      "entry": 1,
      "nucleus": 1,
      "cycle": 2,
      "bedrock": 1,
      "halo": 1
    }
  },
  ...
}
? 0
```

## Test: /api/plugin/code-analysis/graph filters by language dialect

```console
$ metab api '/api/plugin/code-analysis/graph?lang=python' -C coderoot --json
{
  "schema": "metabrowser.code_analysis.graph/1",
  "fdu_schema": "fdu.graph/1",
  "path": "",
  "request": {
    "ignored": "exclude",
    "languages": [
      "python"
    ],
    "max_files": 500,
    "max_symbols_per_file": 80
  },
  "strategy": "subtree_fallback",
  "complete": true,
  "totals": {
    "files": 5,
    "shown_files": 5,
    "files_truncated": false,
    "edges": 4,
    "shown_edges": 4,
    "symbols": 6,
    "cycles": 1,
    "cycle_files": 2,
    "external_packages": 1,
    "regions": {
      "entry": 1,
      "nucleus": 1,
      "cycle": 2,
      "bedrock": 1,
      "halo": 0
    }
  },
  "languages": [
    "python"
  ],
  ...
}
? 0
```

## Test: folder envelope offers Code tab before Treemap when fdu is available

```console
$ metab api '/api/file?path=' -C coderoot --json
{
  "type": "folder",
  "kind": "folder",
  "path": "",
  "name": "coderoot",
  "views": [
    {
      "id": "overview",
      "label": "Overview",
      "key": "o",
      "default": true,
      "container_class": "content-body folder-overview-host",
      "printable": false,
      "print_profile": "plain",
      "render_runtime": null
    },
    {
      "id": "code",
      "label": "Code",
      "key": "e",
      "default": false,
      "container_class": "content-body folder-code-analysis-host",
      "printable": false,
      "print_profile": "plain",
      "render_runtime": null
    },
    {
      "id": "treemap",
      "label": "Treemap",
      "key": "m",
      "default": false,
      "container_class": "content-body folder-treemap-host",
      "printable": false,
      "print_profile": "plain",
      "render_runtime": null
    }
  ],
  "dir": {
    ...
  },
  "readme_path": "README.md",
  "readme_search_truncated": false
}
? 0
```

## Test: invalid parameter returns typed 400 refusal

```console
$ metab api '/api/plugin/code-analysis/report?ignored=bogus' -C coderoot --json
{
  "error": "ignored must be one of: exclude, include, only",
  "code": "invalid_parameter",
  "param": "ignored"
}
Error: /api/plugin/code-analysis/report?ignored=bogus returned HTTP 400
? 1
```

## Test: missing directory returns typed 404 refusal

```console
$ metab api '/api/plugin/code-analysis/graph?path=missing-dir' -C coderoot --json
{
  "error": "Directory was not found under the served root.",
  "code": "not_found",
  "param": "path"
}
Error: /api/plugin/code-analysis/graph?path=missing-dir returned HTTP 404
? 1
```
