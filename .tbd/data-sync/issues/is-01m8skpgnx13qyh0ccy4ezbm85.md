---
type: is
id: is-01m8skpgnx13qyh0ccy4ezbm85
title: The discovery-budget edge, the work-budget edge, and the ignore rule outside a repository follow fdu
kind: task
status: open
priority: 2
version: 11
spec_path: docs/project/specs/active/plan-2026-12-01-swappable-inventory-backend-on-fdu.md
delegate: null
labels: []
dependencies: []
parent_id: is-01m8skpf742kp874gwbn3yf6qf
hold: null
hold_until: null
created_at: 2026-12-01T20:10:51.453Z
updated_at: 2026-12-02T01:39:08.079Z
started_at: 2026-12-01T23:10:54.333Z
---
Plan step 0.6. Needs only 0.2 (review B2, 2026-12-02); no longer waits on a decision.
(1) Discovery budget: the Python provider reports truncated, budget coverage, and a resource_budget issue only when discovery refused an admissible file after retaining max_files, as fdu's resource_budget issue states its rule (fdu engine_contract.rs); today it stops when files_indexed >= max_files after the boot walk (python_inventory.py), so a tree of exactly max_files files reports a stop. Closes mb-8lc3.
(2) A query's max_work edge already matches fdu Q8 (#230): whole at equality, refused only past it; one conformance case pins it.
(3) Maintainer decision 4 of 2026-12-02 (fdu Q7): for a root outside a Git repository, apply the .gitignore files at or below the root and none above it, with no repository detection, so the ignored set depends only on the tree under the root. build_gitignore_check (tree.py) roots its filter at the served root where _find_git_root finds no repository, instead of _never_ignore, and build_gitignore_check_for (walker.py) stops returning None there. Inside a repository nothing changes; rules above a served subdirectory stay G14's known difference.
Each rule is a contract statement with one conformance case; the ignore rule gets a changelog fragment. Review A10 on #1003 corrected the rule mb-8lc3 cites; review B2 closed Open Question 1.

## Notes

2026-12-02 (review C5 on #1003): correction to (3). Decision 4 applies only to a root outside a Git repository: there the Python provider applies the .gitignore files at or below the root and none above it, as fdu does there. Inside a repository nothing changes: Metabrowser keeps finding the enclosing repository (_find_git_root in tree.py) and applies its rules as before, including the rules above a served subdirectory (G14's known difference). "With no repository detection, so the ignored set depends only on the tree under the root" is fdu's own rule, not Metabrowser's; do not remove _find_git_root. Review C4: this step is based on main and lands after 0.2 (mb-1q35) merges, updated from main first so its conformance cases are written in 0.2's registry; it is not a layer of the 0.2-0.5 stack.
