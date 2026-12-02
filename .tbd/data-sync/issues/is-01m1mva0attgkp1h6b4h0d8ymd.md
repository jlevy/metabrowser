---
type: is
id: is-01m1mva0attgkp1h6b4h0d8ymd
title: "PR #101 R3.5: metab --walk bypasses the coordinator in both modes"
kind: bug
status: in_progress
priority: 1
version: 10
spec_path: docs/project/specs/active/plan-2026-12-01-swappable-inventory-backend-on-fdu.md
delegate: claude-code@vm
labels: []
dependencies:
  - type: blocks
    target: is-01m0r8xt95921dabcddjjm7csf
  - type: blocks
    target: is-01m8skpfpp7qha42tckd29eyat
parent_id: is-01m8skpf742kp874gwbn3yf6qf
hold: null
hold_until: null
created_at: 2026-09-03T23:57:45.177Z
updated_at: 2026-12-02T00:29:47.677Z
started_at: 2026-12-01T23:10:54.335Z
---
Text-mode metab --walk (walk_collect, src/metabrowser/walk.py:110) and metab --walk --stream (stream_entries, walk.py:556) drive walk_tree directly and bypass the coordinator, so with a second provider they would describe an engine that is not running. walk_collect also omits hidden_allowlist, agreeing with the provider only by coincidence of defaults. JSON and YAML walk already select the configured provider through inventory_provider_from_environment (walk.py:411). Settle the text and stream provider semantics before native adoption, and do not describe the whole CLI as provider-selectable until then.

## Notes

JSON/YAML walk now selects the configured provider through inventory_provider_from_environment; a regression rejects an unknown configured provider rather than silently using Python. Text and --stream still expose the explicit Python walker diagnostic. Keep this bead open to settle their provider semantics before native adoption; do not describe the whole CLI as provider-selectable yet.

2026-11-20 audit: absorbs mb-v1dj (found by the documentation rewrite, closed as a duplicate): src/metabrowser/walk.py calls walker.walk_tree directly, so swapping the engine would leave metab --walk on the Python walker. Either route the text and --stream modes through the provider, or keep them on the walker deliberately and say so in arch-inventory-provider.md.


2026-12-01 (review A15 on #1003): this is step 0.7 of the fdu rebuild plan, under Phase 0 (mb-n6ih). Decided there: text-mode metab --walk (walk_report -> walk_collect -> walk_tree, walk.py) renders from the same coordinator read as JSON and YAML; --stream, whose surface is the walker's own record sequence as it yields (cli/walk_cli.py), stays on the walker by design, the Consumer Mapping says so (arch-inventory-provider.md, added on #1003), and its goldens are evidence for neither provider. Review A15 called this bead stale; it is not: only the JSON and YAML paths read through runtime.coordinator (walk.py around inventory_provider_from_environment).
