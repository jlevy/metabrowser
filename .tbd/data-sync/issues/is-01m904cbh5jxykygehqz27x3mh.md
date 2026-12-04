---
type: is
id: is-01m904cbh5jxykygehqz27x3mh
title: Allow short bounded pages in provider conformance tests
kind: bug
status: closed
priority: 2
version: 3
spec_path: docs/project/specs/active/plan-2026-12-01-swappable-inventory-backend-on-fdu.md
delegate: codex@spud10
labels: []
dependencies: []
parent_id: is-01m9045f59q255ja6c5kbr5r9c
hold: null
hold_until: null
review: null
created_at: 2026-12-04T08:57:50.884Z
updated_at: 2026-12-04T09:06:27.426Z
started_at: 2026-12-04T08:58:10.760Z
closed_at: 2026-12-04T09:06:27.425Z
close_reason: "Fixed B1 and A1 in 314d290736b768c0d0ebff7f4e6f66a1544eac68: continuation reads accept bounded short pages or typed refusals with same-token retry; only nonpaged Recent is forced to refuse. One-row shim rejected both cases before the fix and accepts both now; focused inventory suites pass 108 tests. A5 also checks ordered same-session prefixes and replay against captured cursor progress; probes reject a reset replaced by all_dirty while accepting broad invalidation and a valid prefix before reset."
resolution: null
duplicate_of: null
---
Exact-head review of #1009 found that a provider returning a legal one-row directory, filtered-tree or catalog page can be falsely required to refuse. Exercise real bounds and complete page assembly, and keep exact Python refusals in Python-only tests.
