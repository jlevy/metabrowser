---
cwd: ../..
sandbox: false
env:
  TZ: "UTC"
---
# Golden test: structured node tables

## Test: expand, collapse and page a branch in place, then dispose a pending page

```console
$ node tests/dom/structured-node-table-session.js
{
  "summaries": [
    "[\"host\", \"editor\"]",
    "{\"a\": 1, \"b\": [true, null]}",
    "{\"quote\\\"\": \"line\\nnext\"}",
    "[9007199254740993]",
    "[1, …] (12 items)",
    "{…} (2 keys)"
  ],
  "root": "FieldValue0[{\"record\": {…}}] (1 item)0{\"record\": {…}} (1 key)record{…} (2 keys)keep\"sibling\"Next page",
  "nested": "FieldValue0[{\"record\": {…}}] (1 item)0{\"record\": {…}} (1 key)record{…} (2 keys)id9007199254740993Morekeep\"sibling\"Next page",
  "paged": "FieldValue0[{\"record\": {…}}] (1 item)0{\"record\": {…}} (1 key)record{…} (2 keys)last9007199254740993First pagekeep\"sibling\"Next page",
  "positions": [
    {
      "path": [],
      "offset": 0,
      "depth": 3
    },
    {
      "path": [
        "0",
        0,
        "record"
      ],
      "offset": 0,
      "depth": 1
    },
    {
      "path": [
        "0",
        0,
        "record"
      ],
      "offset": 1,
      "depth": 1
    },
    {
      "path": [],
      "offset": 1,
      "depth": 3
    }
  ],
  "selections": [
    [],
    [
      "0",
      0,
      "record"
    ],
    [
      "0",
      0,
      "record"
    ],
    [
      "0",
      0,
      "record"
    ],
    []
  ],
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
