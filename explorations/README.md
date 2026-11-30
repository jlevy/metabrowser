# Explorations

Measured-improvement loops.
Each subdirectory is one campaign against one subject: a registry of falsifiable
hypotheses, rounds measured against a control, verdicts under a pre-declared accept
rule, and a ledger generated from the record.

| Loop | Subject |
| --- | --- |
| [fdu-inventory-adapter](fdu-inventory-adapter/README.md) | One-time spike, not a loop: the cost and semantic fit of fdu’s opened-root API at `0583a1a` against the inventory-provider contract before Checkpoint 2B, kept as a frozen record |
| [fdu-provider-spike](fdu-provider-spike/README.md) | One-time spike, not a loop: whether fdu 0.6.0 can back the current inventory-provider contract, and Python versus fdu through the real server path, with every temporary fallback named by the fdu addition that removes it |
| [git-history](git-history/README.md) | The server and browser cost shape for continuous, virtualized Git history, including the frozen v0.9.0 structural budgets |
| [performance-loop](performance-loop/README.md) | How fast Metabrowser becomes usable — loading, responsiveness, visual stability, assets, the scan, and the server underneath, using the reusable [Web Performance Framework](../docs/web-performance-framework.md) |
| [plugin-worker-spike](plugin-worker-spike/README.md) | One-time spikes, not a loop: Python data hooks and log parsing served from a plugin’s own environment over stdio and what that costs, the worker’s failure modes, and a child process confined on Linux |
| [repository-cache](repository-cache/README.md) | Acquisition strategy and layout for the worktree-free repository store, blobless reads and lazy fetch, concurrent readers and fetches, maintenance, and the lock and rename primitives behind cache publication |

The [SoftSchema collection projection](softschema-projection/README.md) exploration
compares the eager table preview with a reference-first prototype on GitHub Universe and
on a synthetic mixed-format tree.

Nothing here runs in CI. An exploration answers a question once; a benchmark defends an
answer forever, and only the second earns a place in the release gate — which is what
[`devtools/bench_serving.py`](../devtools/bench_serving.py) is for.

<!-- This document follows common-doc-guidelines.md.
See github.com/jlevy/practical-prose and review guidelines before editing.
-->
