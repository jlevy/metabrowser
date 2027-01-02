---
cwd: ../..
sandbox: false
env:
  TZ: "UTC"
---
# Golden test: structured Tree view on-demand Copy as YAML

## Test: fetch canonical YAML lazily on click, cache per mount, omit over budget, and abort on dispose

```console
$ node tests/dom/structured-tree-copy-yaml-session.js
{
  "clipboardModes": [
    "write",
    "writeText"
  ],
  "initialYamlFetches": 0,
  "cachedRepeatYamlFetches": 1,
  "overBudgetButtonOmitted": true,
  "failedAttemptRetried": true,
  "abortedOnDispose": true,
  "retainedPaneIsolated": true,
  "concurrentMountPreservedNewest": true,
  "pinnedRevisionForwarded": {
    "path": "g1-YQ/g1-cGF5bG9hZC5qc29u",
    "projection": "yaml",
    "mtime_hash": "e7aca33e6d951936387247320c40b0ee8321df7a"
  },
  "copiedPayloads": [
    "a: 1\nb:\n  - 2\n  - 3\n",
    "a: 1\nb:\n  - 2\n  - 3\n",
    "a: 1\nb:\n  - 2\n  - 3\n",
    "recovered: true\n",
    "k: 1\n",
    "file: active-b.json\n",
    "winner: fast-fetch.json\n",
    "winner: fast-btn.json\n"
  ]
}
? 0
```

<!-- This document follows common-doc-guidelines.md.
See github.com/jlevy/practical-prose and review guidelines before editing.
-->
