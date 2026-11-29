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
      "valuesRows": 29,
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
      "valuesRows": 12,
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
      "valuesRows": 18,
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
      "valuesRows": 8,
      "treeRows": 28,
      "opened": []
    },
    {
      "shape": "incomplete",
      "context": "embedded",
      "valuesRows": 8,
      "treeRows": 8,
      "opened": []
    }
  ],
  "manual": "A collapsed descendant stays closed after reopening its parent.",
  "reads": "One bounded projection per mount; no automatic continuation."
}
```

<!-- This document follows common-doc-guidelines.md.
See github.com/jlevy/practical-prose and review guidelines before editing.
-->
