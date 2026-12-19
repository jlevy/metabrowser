---
cwd: ../..
sandbox: false
env:
  TZ: "UTC"
---
# Golden test: initial structured expansion

## Test: bound both views by context, depth and available projection

```console
$ node tests/dom/structured-initial-expansion-session.js
{
  "contexts": [
    {
      "shape": "mixed",
      "context": "standalone",
      "valuesRows": 27,
      "treeRows": 32,
      "opened": [
        "wide",
        "deep",
        "a",
        "small",
        "roles"
      ]
    },
    {
      "shape": "mixed",
      "context": "embedded",
      "valuesRows": 11,
      "treeRows": 12,
      "opened": [
        "deep",
        "a",
        "small",
        "roles"
      ]
    },
    {
      "shape": "large-root",
      "context": "standalone",
      "valuesRows": 16,
      "treeRows": 1,
      "opened": []
    },
    {
      "shape": "large-root",
      "context": "embedded",
      "valuesRows": 16,
      "treeRows": 1,
      "opened": []
    },
    {
      "shape": "incomplete",
      "context": "standalone",
      "valuesRows": 7,
      "treeRows": 28,
      "opened": []
    },
    {
      "shape": "incomplete",
      "context": "embedded",
      "valuesRows": 7,
      "treeRows": 8,
      "opened": []
    },
    {
      "shape": "exact-root",
      "context": "standalone",
      "valuesRows": 16,
      "treeRows": 17,
      "opened": []
    },
    {
      "shape": "exact-root",
      "context": "embedded",
      "valuesRows": 16,
      "treeRows": 1,
      "opened": []
    },
    {
      "shape": "overflow-root",
      "context": "standalone",
      "valuesRows": 16,
      "treeRows": 18,
      "opened": []
    },
    {
      "shape": "overflow-root",
      "context": "embedded",
      "valuesRows": 16,
      "treeRows": 1,
      "opened": []
    },
    {
      "shape": "nested-exact",
      "context": "standalone",
      "valuesRows": 16,
      "treeRows": 17,
      "opened": [
        "branch"
      ]
    },
    {
      "shape": "nested-exact",
      "context": "embedded",
      "valuesRows": 16,
      "treeRows": 16,
      "opened": [
        "branch"
      ]
    }
  ],
  "customDepths": [
    {
      "requested": 0,
      "wire": 1,
      "values": 1,
      "tree": 1
    },
    {
      "requested": 1,
      "wire": 1,
      "values": 1,
      "tree": 2
    },
    {
      "requested": 2,
      "wire": 2,
      "values": 2,
      "tree": 3
    },
    {
      "requested": 4,
      "wire": 4,
      "values": 4,
      "tree": 5
    },
    {
      "requested": 9,
      "wire": 4,
      "values": 4,
      "tree": 5
    }
  ],
  "frontmatterTrees": [
    {
      "fields": 16,
      "valuesRows": 16,
      "treeRows": 17
    },
    {
      "fields": 31,
      "valuesRows": 16,
      "treeRows": 32
    },
    {
      "fields": 32,
      "valuesRows": 16,
      "treeRows": 33
    },
    {
      "fields": 64,
      "valuesRows": 16,
      "treeRows": 65
    }
  ],
  "manualTree": {
    "logicalRows": 2001,
    "mountedRows": 26
  },
  "manual": "A collapsed descendant stays closed after reopening its parent.",
  "reads": "One bounded projection per mount; no automatic continuation."
}
? 0
```

<!-- This document follows common-doc-guidelines.md.
See github.com/jlevy/practical-prose and review guidelines before editing.
-->
