---
type: is
id: is-01m8skpg75k6ade0gc547my2e0
title: Filtered and grouped trees are complete or limited, and the contract owns the filter's rules
kind: task
status: open
priority: 2
version: 10
spec_path: docs/project/specs/active/plan-2026-12-01-swappable-inventory-backend-on-fdu.md
delegate: null
labels: []
dependencies:
  - type: blocks
    target: is-01m8sxryq6zbhxywnzyzycphwh
parent_id: is-01m8skpf742kp874gwbn3yf6qf
hold: null
hold_until: null
created_at: 2026-12-01T20:10:50.981Z
updated_at: 2026-12-02T00:31:24.099Z
started_at: 2026-12-01T23:10:54.330Z
---
Plan step 0.3. Port claude/mb-groundwork-3-contract-filters (d4b11b248, one commit on an older main) without InventoryFilter.rejects_symlinks, whose place step 0.4's kind selection takes. It brings:
- The filter's rules into the contract, no behaviour change: recency_cutoff_ns, band_cutoff_ns, floor_ns (the filter's windows) and window_cutoff_ns (the navigation tally's); extension_matches_by_suffix and bounded_count replacing the Python provider's private copies; fs_paths.is_logical_extension_component; a structural test holding the provider to them.
- Complete or limited trees: FilteredTreeQuery.after and max_rows, GroupedTreeQuery.max_rows, group_query's after, the projections' next_page, the filtered-page memo, assemble_grouped_tree, the filtered half of assemble_tree_pages, and InventoryRuntime.grouped_tree_admission go; a kept folder row describes the selection alone. Confirm first that no route returns such a continuation to a client.
- The three contract fields nothing sets or reads: InventoryFilter.type_families, NavigationProjection.valid_until_ns, RecentProjection.valid_until_ns, with arch-inventory-provider.md's sentence on valid_until_ns. No other field qualifies (state and work facts the contract doc defines and tests assert; the scope flags the scope fingerprint in the inventory ETags reads; count_cap, whose default bounds each count).
Then decide GroupedTreeQuery by a paired measurement on the tree build_corpus makes at the larger BENCHMARK_SIZES size (Makefile; devtools/bench_serving.py, fixed seed): Group by type (counting 0.4's Symlinks group) and Group by age, each as one grouped_tree and as one filtered_tree per group in one read, interleaved in one run. Delete GroupedTreeQuery and MAX_TREE_GROUPS unless the grouped read is faster by more than the run's spread between repeats; record the figures beside the decision; if the kind stays, they replace the unreproducible figure beside MAX_TREE_GROUPS. Update the Consumer Mapping. Needs 0.2. Review A19, B9 on #1003.
