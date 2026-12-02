---
type: is
id: is-01m8sxjh39e8kgysrwy61my9e6
title: "PR #1003 A10: The budget-edge row cites the wrong fdu rule"
kind: bug
status: closed
priority: 2
version: 3
spec_path: docs/project/specs/active/plan-2026-12-01-swappable-inventory-backend-on-fdu.md
delegate: claude-code@vm
labels: []
dependencies: []
parent_id: is-01m8sxhr5ft5gebey891236zc0
hold: null
hold_until: null
created_at: 2026-12-01T23:03:26.569Z
updated_at: 2026-12-01T23:15:20.058Z
started_at: 2026-12-01T23:03:35.629Z
closed_at: 2026-12-01T23:15:20.057Z
close_reason: "A10: fixed in `b506e5f46`: `mb-8lc3` now cites fdu's discovery rule (the `resource_budget` issue: a stop only when an admissible file is refused after retaining `max_files`), in its own row. Q8's `max_work` edge has a separate row, which the Python provider already meets; step 0.6 (`mb-bxty`, retitled) pins each with one conformance case."
resolution: null
duplicate_of: null
---
Review A on jlevy/metabrowser#1003 (https://github.com/jlevy/metabrowser/pull/1003#issuecomment-7325462255), A10, severity Low. plan:252, 0.3; python_inventory.py:3921, :1657; fdu engine_contract.rs:679-684. Fix: cite fdu's discovery resource_budget rule for mb-8lc3; keep Q8 for max_work.
