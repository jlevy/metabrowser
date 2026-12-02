---
type: is
id: is-01m1mva0attgkp1h6b4h0d8ymd
title: "PR #101 R3.5: metab --walk bypasses the coordinator in both modes"
kind: bug
status: in_progress
priority: 1
version: 16
spec_path: docs/project/specs/active/plan-2026-12-01-swappable-inventory-backend-on-fdu.md
delegate: claude-code@vm
labels: []
dependencies:
  - type: blocks
    target: is-01m0r8xt95921dabcddjjm7csf
parent_id: is-01m8skpf742kp874gwbn3yf6qf
hold: null
hold_until: null
created_at: 2026-09-03T23:57:45.177Z
updated_at: 2026-12-02T01:39:08.501Z
started_at: 2026-12-01T23:10:54.335Z
---
Text-mode metab --walk (walk_collect, src/metabrowser/walk.py:110) and metab --walk --stream (stream_entries, walk.py:556) drive walk_tree directly and bypass the coordinator, so with a second provider they would describe an engine that is not running. walk_collect also omits hidden_allowlist, agreeing with the provider only by coincidence of defaults. JSON and YAML walk already select the configured provider through inventory_provider_from_environment (walk.py:411). Settle the text and stream provider semantics before native adoption, and do not describe the whole CLI as provider-selectable until then.

## Notes

JSON/YAML walk now selects the configured provider through inventory_provider_from_environment; a regression rejects an unknown configured provider rather than silently using Python. Text and --stream still expose the explicit Python walker diagnostic. Keep this bead open to settle their provider semantics before native adoption; do not describe the whole CLI as provider-selectable yet.

2026-11-20 audit: absorbs mb-v1dj (found by the documentation rewrite, closed as a duplicate): src/metabrowser/walk.py calls walker.walk_tree directly, so swapping the engine would leave metab --walk on the Python walker. Either route the text and --stream modes through the provider, or keep them on the walker deliberately and say so in arch-inventory-provider.md.


2026-12-01 (review A15 on #1003): this is step 0.7 of the fdu rebuild plan, under Phase 0 (mb-n6ih). Decided there: text-mode metab --walk (walk_report -> walk_collect -> walk_tree, walk.py) renders from the same coordinator read as JSON and YAML; --stream, whose surface is the walker's own record sequence as it yields (cli/walk_cli.py), stays on the walker by design, the Consumer Mapping says so (arch-inventory-provider.md, added on #1003), and its goldens are evidence for neither provider. Review A15 called this bead stale; it is not: only the JSON and YAML paths read through runtime.coordinator (walk.py around inventory_provider_from_environment).

2026-12-02 (review B3, B4 on #1003; maintainer decision 6): --stream no longer stays on the walker. Step 0.7: text with no filter renders from the same coordinator read as JSON (text with a filter already reads a FilteredTreeQuery through the coordinator, so the earlier note's "only the JSON and YAML paths" was wrong); --stream prints what /api/events sends one connection from the selected provider, through the live feed's snapshot and change projection (_EventBus in events_route.py), until a change reports a settled phase, replacing stream_entries' walker path; walk.py's stream docstring and docs/command-line.md's --stream line are corrected. The contract lacks one capability, added as a statement with a conformance case: every change of lifecycle phase is a change batch (Python sends one at discovery's end; fdu commits StateTransition::IndexState). The --stream goldens pin each path's last record sorted by path and the stream's end, so they exercise fdu under the fdu job. Needs no other Phase 0 step; no longer blocks mb-gkaf.

2026-12-02 (review C1, C3, C4 on #1003): --stream ends at the first settled phase (SETTLED_PHASES in contract.py: ready, watching, stopped, failed, the set build_tree_envelope waits for) that the snapshot's own read or a later change reports; waiting for a later change alone hangs when discovery settles before the snapshot, since the bus forwards no change the snapshot covers (_change_is_covered) and the walk runtime runs with its watch off. fs.snapshot gains the phase its read saw, and capability.update reports the phase of the change that sent it. A golden case streams a tree small enough to settle before its snapshot, and a route test settles discovery before following. The contract rule is scoped: a phase change the provider can still read reaches changes() as a batch (diagnostics dirty, or a reset); a handle that cannot read its state raises from changes() (A Failed Root), and close() ends the stream. Tested by one conformance case (settled complete and stopped by budget) and a Python provider test for a discovery failure. This step now depends on 0.2 (mb-1q35): it is based on main and lands after 0.2 merges, updated from main first so its conformance case is written in 0.2's registry.
