---
type: is
id: is-01m8skpgnx13qyh0ccy4ezbm85
title: The discovery-budget edge, the work-budget edge, and the ignore rule outside a repository follow fdu
kind: task
status: in_progress
priority: 2
version: 4
spec_path: docs/project/specs/active/plan-2026-12-01-swappable-inventory-backend-on-fdu.md
delegate: claude-code@vm
labels: []
dependencies:
  - type: blocks
    target: is-01m1mva0attgkp1h6b4h0d8ymd
parent_id: is-01m8skpf742kp874gwbn3yf6qf
hold: null
hold_until: null
created_at: 2026-12-01T20:10:51.453Z
updated_at: 2026-12-01T23:12:43.568Z
started_at: 2026-12-01T23:10:54.333Z
---
Plan step 0.6. (1) Discovery budget: the Python provider reports truncated, budget coverage, and a resource_budget issue only when discovery refused an admissible file after retaining max_files, as fdu's resource_budget issue states its rule (fdu engine_contract.rs, "verified work refused an admissible file after retaining {max_files}"); today it stops when files_indexed >= max_files after the boot walk (python_inventory.py), so a tree of exactly max_files files reports a stop. Closes mb-8lc3. (2) A query's max_work edge already matches fdu Q8 (#230): whole at equality, refused only past it (python_inventory.py, len(rows) > query.max_work); one conformance case pins it. (3) The ignore rule outside a repository follows fdu Q7 once the maintainer confirms it (plan Open Question 1). Each rule is a contract statement with one conformance case, and a changelog fragment where a user can see it. Review A10 on #1003 corrected the rule mb-8lc3 cites.
