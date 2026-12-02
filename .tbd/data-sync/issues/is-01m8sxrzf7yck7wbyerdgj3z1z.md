---
type: is
id: is-01m8sxrzf7yck7wbyerdgj3z1z
title: One read fits fdu's per-read bound, and prioritize replaces its set with fdu's path bound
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
created_at: 2026-12-01T23:06:57.894Z
updated_at: 2026-12-02T01:39:07.482Z
started_at: 2026-12-01T23:10:54.349Z
---
Plan step 0.5. A read holds at most a new contract constant of projections, counted as fdu counts them: each query counts as the fdu projections the plan's projections table gives it. Entry queries are one lookup (G1); each group of a grouped tree is one; a navigation query is two (one report per extension level, since U4's level is a field of Selection at fdu dab2c3cb) plus one per preset and per recency window; every other query is one.
- /api/diagnostics/pending-tallies (events_route.py) samples only what fits one read (two plus one per path), so PENDING_TALLY_DIAGNOSTIC_SAMPLE_LIMIT (settings.py) falls; it asks each path for one page of INVENTORY_TREE_PAGE_ROWS children instead of budget.max_files and reports direct_children as that page's count with a flag that the page has more (today it ignores next_page).
- Check every other consumer's request against the bound, the shell page's first tree among them.
- Each prioritize call replaces the provider's priority set (fdu's rule, #230). max_depth stays until G37.
Each bound names its fdu source beside its constant, or says it has none: projections per read: MAX_READ_PROJECTIONS; MAX_QUERIES_PER_READ (entry queries): G1's batched-lookup maximum, not yet fixed; MAX_CHANGE_PATHS: MAX_DIRTY_PATHS today and G2's bounded lists after G2 (admit every fdu impact; stay within MAX_QUERIES_PER_READ); a new PriorityRequest bound: MAX_PRIORITY_PATHS; MAX_COMMAND_PATHS, then refresh only: MAX_REFRESH_PATHS; INVENTORY_TREE_PAGE_ROWS: MAX_PAGE_ROWS (a provider may end any page early with a continuation, which every consumer follows or reports); MAX_TREE_GROUPS: none. Phase 1's job holds each to its source, and a Phase 1 structural test asserts the fdu provider's projection count per consumer request equals the contract's count. Update the Consumer Mapping. Needs 0.4. Review A4, B8 on #1003.

## Notes

2026-12-02 (review C2 on #1003): this step now starts by deciding GroupedTreeQuery, moved here from step 0.3 (mb-r6b0) because the decision must count 0.4's Symlinks group. Paired measurement on the tree build_corpus makes at the larger BENCHMARK_SIZES size (Makefile; devtools/bench_serving.py, fixed seed): Group by type, the Symlinks group included, and Group by age, each as one grouped_tree and as one filtered_tree per group in one read, interleaved in one run. Delete GroupedTreeQuery and MAX_TREE_GROUPS (leaving eight kinds) unless the grouped read is faster by more than the run's spread between repeats; record the figures beside the decision either way; if the kind stays, they replace the unreproducible figure beside MAX_TREE_GROUPS. The projection count then follows: each group of a grouped tree counts as one only if the kind stays, and MAX_TREE_GROUPS's "no fdu source" line applies only if it stays.
