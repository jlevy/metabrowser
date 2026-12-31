---
cwd: ../..
env:
  TZ: "UTC"
---
# Code Analysis Visualization Plates (Browserless Session)

```console
$ node tests/dom/code-analysis-viz-session.js
{
  "terrain": {
    "x_mode": "coupling",
    "fallback_x_mode": "comments",
    "total_points": 6,
    "python_filtered_points": 5,
    "first_hit": "src/a.py"
  },
  "bowtie": {
    "empty": "No graph-supported source files found in this selection.",
    "unavailable": "Dependency graph unavailable.",
    "counts": {
      "entry": 1,
      "nucleus": 1,
      "cycle": 2,
      "bedrock": 1,
      "halo": 1,
      "total": 6
    },
    "has_cycle_ring": true,
    "bedrock_file": "src/util.py",
    "bedrock_upstream_blast": [
      "src/app.py",
      "src/core.py"
    ],
    "entry_file": "src/app.py",
    "entry_downstream_reach": [
      "src/core.py",
      "src/util.py"
    ]
  },
  "karyotype": {
    "tracks": 1,
    "bands": 6,
    "default_file": "src/core.py",
    "default_symbols": 2,
    "symbol_hit": {
      "served_path": "src/core.py",
      "name": "Engine",
      "fragment": "L3-L48"
    },
    "non_graph_tracks": 1
  },
  "keyboard_source": [
    {
      "p": "src/core.py",
      "opts": {
        "line": 15,
        "endLine": 40
      }
    },
    {
      "p": "src/util.py",
      "opts": {
        "source": true
      }
    },
    {
      "p": "src/app.py",
      "opts": {
        "source": true
      }
    },
    {
      "p": "src/core.py",
      "opts": {
        "source": true
      }
    },
    {
      "p": "docs/guide.md",
      "opts": {
        "source": true
      }
    }
  ],
  "plate_host": {
    "active_backing": [
      1520,
      720
    ],
    "suspended_backing": [
      0,
      0
    ],
    "resumed_backing": [
      1520,
      720
    ]
  }
}
? 0
```
