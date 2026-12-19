---
cwd: ../..
sandbox: false
env:
  TZ: "UTC"
---
# Golden test: structured node tables

## Test: expand, collapse and grow visible rows in place

```console
$ node tests/dom/structured-node-table-session.js
{
  "summaries": [
    "[\"host\", \"editor\"] (2 items)",
    "{\"a\": 1, \"b\": [true, null]} (2 keys)",
    "{\"quote\\\"\": \"line\\nnext\"} (1 key)",
    "[9007199254740993] (1 item)",
    "[1, 2, 3, …] (12 items)",
    "{plant: 🌿, shade: yes} (2 keys)"
  ],
  "pagination": {
    "readers": "host, editor, author, reviewer, reader, guest",
    "failedPage": "The Values view could not be loaded. Expanded rows and focus retained through retry and append.",
    "continuations": [
      "… More… (More… in record)",
      "… More… (More… values)",
      "… More… (More… in options)"
    ],
    "recordCounts": [
      16,
      32,
      64,
      128,
      256,
      270
    ],
    "rootCounts": [
      16,
      32,
      64,
      128,
      256,
      270
    ],
    "chunkFailure": "A failed second chunk appends nothing; retry repeats both offsets and preserves nested rows.",
    "repeatedOffset": "Rejected after one read; retry uses the same cursor.",
    "cancellation": "Disposal and document changes abort and ignore late continuations.",
    "requests": [
      "[] offset=0 depth=3 limit=16",
      "[\"access\",\"readers\"] offset=0 depth=1 limit=16",
      "[\"0\",0,\"record\"] offset=0 depth=1 limit=16",
      "[\"0\",0,\"record\",\"field-2\"] offset=0 depth=1 limit=16",
      "[\"0\",0,\"record\"] offset=16 depth=1 limit=16",
      "[\"0\",0,\"record\"] offset=16 depth=1 limit=16",
      "[\"0\",0,\"record\"] offset=32 depth=1 limit=32",
      "[\"0\",0,\"record\"] offset=64 depth=1 limit=64",
      "[\"0\",0,\"record\"] offset=128 depth=1 limit=100",
      "[\"0\",0,\"record\"] offset=228 depth=1 limit=28",
      "[\"0\",0,\"record\"] offset=128 depth=1 limit=100",
      "[\"0\",0,\"record\"] offset=228 depth=1 limit=28",
      "[\"0\",0,\"record\"] offset=256 depth=1 limit=100",
      "[] offset=16 depth=3 limit=16",
      "[] offset=32 depth=3 limit=32",
      "[] offset=64 depth=3 limit=64",
      "[] offset=128 depth=3 limit=100",
      "[] offset=228 depth=3 limit=28",
      "[] offset=256 depth=3 limit=100",
      "[\"options\"] offset=16 depth=1 limit=16",
      "[\"options\"] offset=16 depth=1 limit=16",
      "[\"options\"] offset=32 depth=1 limit=32"
    ],
    "selections": [
      "[]",
      "[\"access\",\"readers\"]",
      "[\"0\",0,\"record\"]",
      "[\"0\",0,\"record\"]",
      "[\"0\",0,\"record\"]",
      "[\"0\",0,\"record\",\"field-2\"]"
    ]
  },
  "continuation": {
    "requests": [
      "initial",
      "expanded",
      "expanded"
    ],
    "pairedControls": "one pending request; both disabled",
    "failure": "The Values view could not be loaded. Original rows retained; both controls can retry.",
    "expandedRows": [
      "first",
      "second"
    ],
    "followingReads": "table, Source, Tree and copy keep the expanded window and pinned revision",
    "disposal": "aborts the read, ignores its late answer and does not retain the expanded window",
    "terminalFailures": [
      "This file exceeds the Values view’s parsing limit. Original rows retained; controls retired.",
      "The file changed after this view was opened. Original rows retained; controls retired."
    ]
  },
  "inlineCopy": {
    "clipboardAPIs": [
      "writeText",
      "write"
    ],
    "copied": [
      "",
      "  first\nsecond\t ",
      " \tquoted \"key\"\n",
      "unquoted \"value\"\\suffix",
      "9007199254740993",
      "-0",
      "false",
      "null",
      "partial",
      "kept",
      "group:\n  inside: complete\n",
      "0",
      "\nitem ",
      "{inside: complete}",
      "\troot\n",
      "{}"
    ]
  }
}
? 0
```
