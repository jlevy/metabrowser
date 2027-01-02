---
sandbox: true
path:
  - ../../.venv/bin
env:
  TZ: "UTC"
  METABROWSER_PLUGINS_DIRS: ""
before: >-
  mkdir corpus &&
  printf '%s\n' '{"speaker":{"name":"Ada","roles":["host",null]}}' > corpus/block.json &&
  printf '%s\n' 'speaker:' '  name: Ada' '  roles: [host, null]' > corpus/block.yaml &&
  printf '%s\n' 'speaker: {name: Ada, roles: [host, null]}' > corpus/flow.yaml &&
  printf '%s\n' 'person: {name: Ada, roles: [host, "null"]}' 'flag: "true"' 'other: {}' > corpus/values.yaml &&
  printf '%s\r\n' '---' '# Original comment' 'speaker: {name: Ada}' '---' '# Body' > corpus/flow.md &&
  printf '%s\n' '---' '{"speaker":{"name":"Ada"}}' '---' '# Body' > corpus/json.md &&
  printf '%s\r\n' '# Notes' '' '~~~json' '{"who": [' '  "Zoé", null' ']}' '~~~' 'After.' > corpus/fences.md &&
  printf '%s\r\n' 'day: 2031-05-17' 'when: 2031-05-17 09:08:07.1200 -05:30' > corpus/timestamps.yaml &&
  printf '%s\r\n' '---' 'day: 2031-05-17' 'when: 2031-05-17 09:08:07.1200 -05:30' '---' '# Study' > corpus/timestamps.md &&
  touch -t 202311142213.20 corpus/block.json corpus/block.yaml corpus/flow.yaml corpus/values.yaml corpus/flow.md corpus/json.md corpus/fences.md corpus/timestamps.yaml corpus/timestamps.md
---
# Golden test: structured JSON and YAML nodes

## Test: Markdown frontmatter keeps comments and original line endings

```console
$ metab api '/api/plugin/structured/parsed?projection=nodes&frontmatter=1&source=1&path=flow.md' -C corpus
api: /api/plugin/structured/parsed?projection=nodes&frontmatter=1&source=1&path=flow.md
status: 200
{
  "type": "structured_nodes",
  "path": "flow.md",
  "ext": ".md",
  "mtime_hash": "flow_md_60_1700000000000000000_k3mw680b0ukgjxfrupkr41vxo1vdxm8",
  "size": 60,
  "status": "ready",
  "document_count": 1,
  "record_table": false,
  "node": {
    "kind": "object",
    "child_count": 1,
    "source_range": {
      "start_byte": 25,
      "end_byte": 47
    }
  },
  "children": [
    {
      "segment": "speaker",
      "node": {
        "kind": "object",
        "child_count": 1,
        "source_range": {
          "start_byte": 34,
          "end_byte": 45
        }
      }
    }
  ],
  "next_offset": null,
  "excerpt": {
    "start_byte": 5,
    "end_byte": 47
  },
  "source_text": "# Original comment\r\nspeaker: {name: Ada}\r\n",
  "source_start_line": 2
}
? 0
```

## Test: JSON frontmatter Values and Source use the same grammar

```console
$ metab api '/api/plugin/structured/parsed?projection=nodes&frontmatter=1&source=1&path=json.md&node=%5B%22speaker%22%5D&presentation=values' -C corpus
api: /api/plugin/structured/parsed?projection=nodes&frontmatter=1&source=1&path=json.md&node=%5B%22speaker%22%5D&presentation=values
status: 200
{
  "type": "structured_nodes",
  "path": "json.md",
  "ext": ".md",
  "mtime_hash": "json_md_42_1700000000000000000_p9okp7hr3or2wn3zggzj75xgndf5fn5",
  "size": 42,
  "status": "ready",
  "format": "json",
  "page_limit": 100,
  "document_count": 1,
  "record_table": false,
  "node": {
    "kind": "object",
    "child_count": 1,
    "source_range": {
      "start_byte": 15,
      "end_byte": 29
    },
    "preview": "{\"name\": \"Ada\"}",
    "preview_tokens": [
      [
        0,
        1,
        "punct"
      ],
      [
        1,
        7,
        "key"
      ],
      [
        7,
        9,
        "punct"
      ],
      [
        9,
        14,
        "string"
      ],
      [
        14,
        15,
        "punct"
      ]
    ]
  },
  "children": [
    {
      "segment": "name",
      "node": {
        "kind": "string",
        "child_count": 0,
        "source_range": {
          "start_byte": 23,
          "end_byte": 28
        },
        "value": "Ada"
      }
    }
  ],
  "next_offset": null,
  "excerpt": {
    "start_byte": 4,
    "end_byte": 31
  },
  "source_text": "{\"name\":\"Ada\"}",
  "source_start_line": 2
}
? 0
```

## Test: JSON yields ordered children with original source ranges

```console
$ metab api '/api/plugin/structured/parsed?projection=nodes&path=block.json&node=%5B%22speaker%22%5D' -C corpus
api: /api/plugin/structured/parsed?projection=nodes&path=block.json&node=%5B%22speaker%22%5D
status: 200
{
  "type": "structured_nodes",
  "path": "block.json",
  "ext": ".json",
  "mtime_hash": "block_json_49_1700000000000000000_r1puyrpz4am2pa4q2z9cjk98wplescz",
  "size": 49,
  "status": "ready",
  "document_count": 1,
  "record_table": false,
  "node": {
    "kind": "object",
    "child_count": 2,
    "source_range": {
      "start_byte": 11,
      "end_byte": 47
    }
  },
  "children": [
    {
      "segment": "name",
      "node": {
        "kind": "string",
        "child_count": 0,
        "source_range": {
          "start_byte": 19,
          "end_byte": 24
        },
        "value": "Ada"
      }
    },
    {
      "segment": "roles",
      "node": {
        "kind": "array",
        "child_count": 2,
        "source_range": {
          "start_byte": 33,
          "end_byte": 46
        }
      }
    }
  ],
  "next_offset": null
}
? 0
```

## Test: block YAML yields the same ordered children with its own source ranges

```console
$ metab api '/api/plugin/structured/parsed?projection=nodes&path=block.yaml&node=%5B%22speaker%22%5D' -C corpus
api: /api/plugin/structured/parsed?projection=nodes&path=block.yaml&node=%5B%22speaker%22%5D
status: 200
{
  "type": "structured_nodes",
  "path": "block.yaml",
  "ext": ".yaml",
  "mtime_hash": "block_yaml_43_1700000000000000000_dz3w44fa486yxsdeyhdgqb64l2bt00i",
  "size": 43,
  "status": "ready",
  "document_count": 1,
  "record_table": false,
  "node": {
    "kind": "object",
    "child_count": 2,
    "source_range": {
      "start_byte": 11,
      "end_byte": 43
    }
  },
  "children": [
    {
      "segment": "name",
      "node": {
        "kind": "string",
        "child_count": 0,
        "source_range": {
          "start_byte": 17,
          "end_byte": 20
        },
        "value": "Ada"
      }
    },
    {
      "segment": "roles",
      "node": {
        "kind": "array",
        "child_count": 2,
        "source_range": {
          "start_byte": 30,
          "end_byte": 42
        }
      }
    }
  ],
  "next_offset": null
}
? 0
```

## Test: flow YAML yields the same ordered children with its own source ranges

```console
$ metab api '/api/plugin/structured/parsed?projection=nodes&path=flow.yaml&node=%5B%22speaker%22%5D' -C corpus
api: /api/plugin/structured/parsed?projection=nodes&path=flow.yaml&node=%5B%22speaker%22%5D
status: 200
{
  "type": "structured_nodes",
  "path": "flow.yaml",
  "ext": ".yaml",
  "mtime_hash": "flow_yaml_42_1700000000000000000_cf3afy525otkf10pba0gmi6b1n1nxr2",
  "size": 42,
  "status": "ready",
  "document_count": 1,
  "record_table": false,
  "node": {
    "kind": "object",
    "child_count": 2,
    "source_range": {
      "start_byte": 9,
      "end_byte": 41
    }
  },
  "children": [
    {
      "segment": "name",
      "node": {
        "kind": "string",
        "child_count": 0,
        "source_range": {
          "start_byte": 16,
          "end_byte": 19
        },
        "value": "Ada"
      }
    },
    {
      "segment": "roles",
      "node": {
        "kind": "array",
        "child_count": 2,
        "source_range": {
          "start_byte": 28,
          "end_byte": 40
        }
      }
    }
  ],
  "next_offset": null
}
? 0
```

## Test: Values previews include collapsed descendants and preserve YAML string types

```console
$ metab api '/api/plugin/structured/parsed?projection=nodes&path=values.yaml&presentation=values&limit=2' -C corpus
api: /api/plugin/structured/parsed?projection=nodes&path=values.yaml&presentation=values&limit=2
status: 200
{
  "type": "structured_nodes",
  "path": "values.yaml",
  "ext": ".yaml",
  "mtime_hash": "values_yaml_66_170000000000000000_aefbexi6weqff6zwbbhmf13w5wxk88q",
  "size": 66,
  "status": "ready",
  "format": "yaml",
  "page_limit": 100,
  "document_count": 1,
  "record_table": false,
  "node": {
    "kind": "object",
    "child_count": 3,
    "source_range": {
      "start_byte": 0,
      "end_byte": 66
    },
    "preview": "{person: {name: Ada, roles: [host, \"null\"]}, flag: \"true\", other: {}}",
    "preview_tokens": [
      [
        0,
        1,
        "punct"
      ],
      [
        1,
        7,
        "key"
      ],
      [
        7,
        10,
        "punct"
      ],
      [
        10,
        14,
        "key"
      ],
      [
        14,
        16,
        "punct"
      ],
      [
        16,
        19,
        "string"
      ],
      [
        19,
        21,
        "punct"
      ],
      [
        21,
        26,
        "key"
      ],
      [
        26,
        29,
        "punct"
      ],
      [
        29,
        33,
        "string"
      ],
      [
        33,
        35,
        "punct"
      ],
      [
        35,
        41,
        "string"
      ],
      [
        41,
        45,
        "punct"
      ],
      [
        45,
        49,
        "key"
      ],
      [
        49,
        51,
        "punct"
      ],
      [
        51,
        57,
        "string"
      ],
      [
        57,
        59,
        "punct"
      ],
      [
        59,
        64,
        "key"
      ],
      [
        64,
        69,
        "punct"
      ]
    ]
  },
  "children": [
    {
      "segment": "person",
      "node": {
        "kind": "object",
        "child_count": 2,
        "source_range": {
          "start_byte": 8,
          "end_byte": 42
        },
        "preview": "{name: Ada, roles: [host, \"null\"]}",
        "preview_tokens": [
          [
            0,
            1,
            "punct"
          ],
          [
            1,
            5,
            "key"
          ],
          [
            5,
            7,
            "punct"
          ],
          [
            7,
            10,
            "string"
          ],
          [
            10,
            12,
            "punct"
          ],
          [
            12,
            17,
            "key"
          ],
          [
            17,
            20,
            "punct"
          ],
          [
            20,
            24,
            "string"
          ],
          [
            24,
            26,
            "punct"
          ],
          [
            26,
            32,
            "string"
          ],
          [
            32,
            34,
            "punct"
          ]
        ]
      }
    },
    {
      "segment": "flag",
      "node": {
        "kind": "string",
        "child_count": 0,
        "source_range": {
          "start_byte": 49,
          "end_byte": 55
        },
        "value": "true",
        "quoted": true
      }
    }
  ],
  "next_offset": 2
}
? 0
```

## Test: a sequence page preserves index and explicit null

```console
$ metab api '/api/plugin/structured/parsed?projection=nodes&path=flow.yaml&node=%5B%22speaker%22%2C%22roles%22%5D&offset=1&limit=1' -C corpus
api: /api/plugin/structured/parsed?projection=nodes&path=flow.yaml&node=%5B%22speaker%22%2C%22roles%22%5D&offset=1&limit=1
status: 200
{
  "type": "structured_nodes",
  "path": "flow.yaml",
  "ext": ".yaml",
  "mtime_hash": "flow_yaml_42_1700000000000000000_cf3afy525otkf10pba0gmi6b1n1nxr2",
  "size": 42,
  "status": "ready",
  "document_count": 1,
  "record_table": false,
  "node": {
    "kind": "array",
    "child_count": 2,
    "source_range": {
      "start_byte": 28,
      "end_byte": 40
    }
  },
  "children": [
    {
      "segment": 1,
      "node": {
        "kind": "null",
        "child_count": 0,
        "source_range": {
          "start_byte": 35,
          "end_byte": 39
        },
        "value": null
      }
    }
  ],
  "next_offset": null
}
? 0
```

## Test: an inline page keeps nested values and their original source ranges

```console
$ metab api '/api/plugin/structured/parsed?projection=nodes&path=flow.md&frontmatter=1&depth=3' -C corpus
api: /api/plugin/structured/parsed?projection=nodes&path=flow.md&frontmatter=1&depth=3
status: 200
{
  "type": "structured_nodes",
  "path": "flow.md",
  "ext": ".md",
  "mtime_hash": "flow_md_60_1700000000000000000_k3mw680b0ukgjxfrupkr41vxo1vdxm8",
  "size": 60,
  "status": "ready",
  "document_count": 1,
  "record_table": false,
  "node": {
    "kind": "object",
    "child_count": 1,
    "source_range": {
      "start_byte": 25,
      "end_byte": 47
    }
  },
  "children": [
    {
      "segment": "speaker",
      "node": {
        "kind": "object",
        "child_count": 1,
        "source_range": {
          "start_byte": 34,
          "end_byte": 45
        },
        "children": [
          {
            "segment": "name",
            "node": {
              "kind": "string",
              "child_count": 0,
              "source_range": {
                "start_byte": 41,
                "end_byte": 44
              },
              "value": "Ada"
            }
          }
        ]
      }
    }
  ],
  "next_offset": null,
  "excerpt": {
    "start_byte": 5,
    "end_byte": 47
  }
}
? 0
```

## Test: a page from a stale file version asks for refresh

```console
$ metab api '/api/plugin/structured/parsed?projection=nodes&path=flow.yaml&mtime_hash=old' -C corpus
api: /api/plugin/structured/parsed?projection=nodes&path=flow.yaml&mtime_hash=old
status: 409
{
  "type": "structured_nodes",
  "path": "flow.yaml",
  "ext": ".yaml",
  "mtime_hash": "flow_yaml_42_1700000000000000000_cf3afy525otkf10pba0gmi6b1n1nxr2",
  "size": 42,
  "status": "changed"
}
Error: /api/plugin/structured/parsed?projection=nodes&path=flow.yaml&mtime_hash=old returned HTTP 409
? 1
```

## Test: copy a nested field with its key and the complete value

```console
$ metab api '/api/plugin/structured/parsed?projection=nodes&path=flow.yaml&node=%5B%22speaker%22%2C%22roles%22%5D&copy=row&limit=1' -C corpus
api: /api/plugin/structured/parsed?projection=nodes&path=flow.yaml&node=%5B%22speaker%22%2C%22roles%22%5D&copy=row&limit=1
status: 200
{
  "type": "structured_nodes",
  "path": "flow.yaml",
  "ext": ".yaml",
  "mtime_hash": "flow_yaml_42_1700000000000000000_cf3afy525otkf10pba0gmi6b1n1nxr2",
  "size": 42,
  "copy_text": "{roles: [host, null]}",
  "status": "ready",
  "document_count": 1,
  "record_table": false,
  "node": {
    "kind": "array",
    "child_count": 2,
    "source_range": {
      "start_byte": 28,
      "end_byte": 40
    }
  },
  "children": [
    {
      "segment": 0,
      "node": {
        "kind": "string",
        "child_count": 0,
        "source_range": {
          "start_byte": 29,
          "end_byte": 33
        },
        "value": "host"
      }
    }
  ],
  "next_offset": 1
}
? 0
```

## Test: a fenced field keeps its original lines, parsed children, and complete copy

```console
$ metab api '/api/plugin/structured/parsed?projection=nodes&path=fences.md&fence_line=3&node=%5B%22who%22%5D&source=1&tree=1&copy=row&limit=1' -C corpus
api: /api/plugin/structured/parsed?projection=nodes&path=fences.md&fence_line=3&node=%5B%22who%22%5D&source=1&tree=1&copy=row&limit=1
status: 200
{
  "type": "structured_nodes",
  "path": "fences.md",
  "ext": ".md",
  "mtime_hash": "fences_md_64_1700000000000000000_deq6q02i2lmb3ho4fsxtfbqtc38gmig",
  "size": 64,
  "copy_text": "{\"who\": [\r\n  \"Zoé\", null\r\n]}",
  "tree_value": [
    "Zoé",
    null
  ],
  "status": "ready",
  "document_count": 1,
  "record_table": false,
  "node": {
    "kind": "array",
    "child_count": 2,
    "source_range": {
      "start_byte": 28,
      "end_byte": 48
    }
  },
  "children": [
    {
      "segment": 0,
      "node": {
        "kind": "string",
        "child_count": 0,
        "source_range": {
          "start_byte": 33,
          "end_byte": 39
        },
        "value": "Zoé"
      }
    }
  ],
  "next_offset": 1,
  "excerpt": {
    "start_byte": 20,
    "end_byte": 51
  },
  "source_text": "[\r\n  \"Zoé\", null\r\n]",
  "source_start_line": 4,
  "format": "json"
}
? 0
```

## Test: Tier B serves large standalone YAML and JSON up to the parse limit while pure YAML keeps preview expansion

```console
$ (printf 'inventory: demo\nentries:\n'; awk 'BEGIN {for(i=1;i<=1200;i++) printf "  entry_%04d: generated member for the documented inventory\n",i}') > corpus/large.yaml
? 0
```

```console
$ metab api '/api/plugin/structured/parsed?projection=nodes&path=large.yaml&depth=2' -C corpus --json > tier-b-yaml.json
? 0
```

```console
$ jq -c '{status,preview:(.preview // false),can_load_more:(.can_load_more // false),entries:(.children[]|select(.segment=="entries")|.node.child_count),has_source_range:(.node|has("source_range"))}' tier-b-yaml.json
{"status":"ready","preview":false,"can_load_more":false,"entries":1200,"has_source_range":false}
? 0
```

```console
$ metab api '/api/plugin/structured/parsed?projection=nodes&path=large.yaml&node=%5B%22entries%22,%22entry_0001%22%5D&copy=row' -C corpus --json > tier-b-yaml-copy.json
? 0
```

```console
$ jq -c '{status,copy_text}' tier-b-yaml-copy.json
{"status":"ready","copy_text":"entry_0001: generated member for the documented inventory\n"}
? 0
```

```console
$ METABROWSER_PURE_YAML=1 metab api '/api/plugin/structured/parsed?projection=nodes&path=large.yaml&depth=2' -C corpus --json > oversized-preview.json
? 0
```

```console
$ jq -c '{status,preview,can_load_more,partial:.node.partial,child_preview:(.children[]|select(.segment=="entries")|.node.partial),has_source_range:(.node|has("source_range"))}' oversized-preview.json
{"status":"ready","preview":true,"can_load_more":true,"partial":true,"child_preview":true,"has_source_range":false}
? 0
```

```console
$ METABROWSER_PURE_YAML=1 metab api '/api/plugin/structured/parsed?projection=nodes&path=large.yaml&node=%5B%22entries%22,%22entry_0001%22%5D&copy=row' -C corpus --json > oversized-copy.json
? 0
```

```console
$ jq -c '{status,copy_text}' oversized-copy.json
{"status":"ready","copy_text":"entry_0001: generated member for the documented inventory"}
? 0
```

```console
$ METABROWSER_PURE_YAML=1 metab api '/api/plugin/structured/parsed?projection=nodes&path=large.yaml&depth=2&values_window=expanded' -C corpus --json > expanded-values.json
? 0
```

```console
$ jq -c '{status,preview:(.preview // false),can_load_more:(.can_load_more // false),entries:(.children[]|select(.segment=="entries")|.node.child_count)}' expanded-values.json
{"status":"ready","preview":false,"can_load_more":false,"entries":1200}
? 0
```

```console
$ awk 'BEGIN {printf "{\"response\":{\"data\":{\"items\":["; for(i=1;i<=2200;i++) {if(i>1) printf ","; printf "{\"id\":%d,\"note\":\"generated row %04d padding payload text for tier b json\"}", i, i} printf "]}}}\n"}' > corpus/large.json
? 0
```

```console
$ metab api '/api/plugin/structured/parsed?projection=nodes&path=large.json&depth=3&presentation=values' -C corpus --json > tier-b-json.json
? 0
```

```console
$ jq -c '{status,has_source_range:(.node|has("source_range")),record_tables}' tier-b-json.json
{"status":"ready","has_source_range":false,"record_tables":[{"pointer":"/response/data/items","label":"response / data / items","row_count":2200,"columns":["id","note"]}]}
? 0
```

```console
$ STRUCTURED_PARSE_MAX_BYTES=65536 metab api '/api/plugin/structured/parsed?projection=nodes&path=large.json' -C corpus --json > oversized-json.json
? 0
```

```console
$ jq -c '{status,record_table,diagnostic}' oversized-json.json
{"status":"too_large","record_table":false,"diagnostic":"This file exceeds the 64 KiB structured parsing limit."}
? 0
```

## Test: YAML timestamps are display strings with exact frontmatter source and standalone copy

```console
$ metab api '/api/plugin/structured/parsed?projection=nodes&frontmatter=1&path=timestamps.md&node=%5B%22when%22%5D&presentation=values&source=1&tree=1&copy=row' -C corpus
api: /api/plugin/structured/parsed?projection=nodes&frontmatter=1&path=timestamps.md&node=%5B%22when%22%5D&presentation=values&source=1&tree=1&copy=row
status: 200
{
  "type": "structured_nodes",
  "path": "timestamps.md",
  "ext": ".md",
  "mtime_hash": "timestamps_md_75_1700000000000000_3mfjprydsbmzlj3hcnpxxg98ey1yonm",
  "size": 75,
  "copy_text": "when: 2031-05-17 09:08:07.1200 -05:30",
  "tree_value": "2031-05-17 09:08:07.1200 -05:30",
  "status": "ready",
  "format": "yaml",
  "page_limit": 100,
  "document_count": 1,
  "record_table": false,
  "node": {
    "kind": "string",
    "child_count": 0,
    "source_range": {
      "start_byte": 28,
      "end_byte": 59
    },
    "value": "2031-05-17 09:08:07.1200 -05:30",
    "quoted": true
  },
  "children": [],
  "next_offset": null,
  "excerpt": {
    "start_byte": 5,
    "end_byte": 61
  },
  "source_text": "2031-05-17 09:08:07.1200 -05:30",
  "source_start_line": 3
}
? 0
```

```console
$ metab api '/api/plugin/structured/parsed?projection=nodes&path=timestamps.yaml&node=%5B%22day%22%5D&presentation=values&tree=1&copy=row' -C corpus
api: /api/plugin/structured/parsed?projection=nodes&path=timestamps.yaml&node=%5B%22day%22%5D&presentation=values&tree=1&copy=row
status: 200
{
  "type": "structured_nodes",
  "path": "timestamps.yaml",
  "ext": ".yaml",
  "mtime_hash": "timestamps_yaml_56_17000000000000_d70vrjuc0oxg3bixprhpe1ypbwsbtzt",
  "size": 56,
  "copy_text": "day: 2031-05-17",
  "tree_value": "2031-05-17",
  "status": "ready",
  "format": "yaml",
  "page_limit": 100,
  "document_count": 1,
  "record_table": false,
  "node": {
    "kind": "string",
    "child_count": 0,
    "source_range": {
      "start_byte": 5,
      "end_byte": 15
    },
    "value": "2031-05-17",
    "quoted": true
  },
  "children": [],
  "next_offset": null
}
? 0
```
