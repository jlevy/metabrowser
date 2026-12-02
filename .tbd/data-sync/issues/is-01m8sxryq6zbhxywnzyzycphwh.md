---
type: is
id: is-01m8sxryq6zbhxywnzyzycphwh
title: Type groups hold files only, symlinks get their own Group by group, and presets are registry group ids
kind: task
status: open
priority: 2
version: 9
spec_path: docs/project/specs/active/plan-2026-12-01-swappable-inventory-backend-on-fdu.md
delegate: null
labels: []
dependencies:
  - type: blocks
    target: is-01m8sxrzf7yck7wbyerdgj3z1z
parent_id: is-01m8skpf742kp874gwbn3yf6qf
hold: null
hold_until: null
created_at: 2026-12-01T23:06:57.126Z
updated_at: 2026-12-02T01:39:09.630Z
started_at: 2026-12-01T23:10:54.352Z
---
Plan step 0.4, maintainer decisions 2 (2026-12-01) and 5 (2026-12-02). A type group holds the files the registry classifies into it, Other the files it does not recognize, never a symlink. Group by type ends with a Symlinks group after Other, holding the symlinks the filter keeps, with its own count, on every surface that groups by type:
- Contract: InventoryFilter and TreeGroupFilter gain a kind selection mirroring U1's kinds (none named keeps today's selection; the symlink kind alone keeps only symlinks); TreeGroupFilter selects by type group, age band, or kind (contract.py). Python provider: _group_type_id and _filter_matches stop placing symlinks in Other.
- Folder: tree_groups.py adds the group after Other (not a registry display group, so FILE_TYPE_GROUP_DISPLAY_ORDER and the type filter's presets do not gain it; the MAX_TREE_GROUPS comment counts it if 0.3 kept GroupedTreeQuery). static/tree-filter-model.js likelySectionKey reveals a symlink in type:symlinks first; tests/golden/cli-ui-files-group-by.tryscript.md's reveal block changes.
- Git revision: a symlink blob is a symlink, not a file classified by name. The blob index keeps each blob's mode (iter_ls_tree_records yields it; _index_blob_records in git/tree_source.py drops it today); groups_for in git/content_routes.py and _git_base_matches place a mode-120000 blob in Symlinks and no type group; the revision's type tallies count files only. tests/golden/cli-git-pin-groups.txt changes: links/to-readme.md leaves Documentation for Symlinks.
- Diff sidekick: group=type:symlinks keeps changes with a symlink on either side, and a symlink side is in no type group (change_in_type_group in file_type_match.py reads each side's entry_type; builtin_plugins/diff/sidekick.py matches the Symlinks group by kind).
NavigationQuery.presets becomes registry group ids (server.py navigation query; FILTER_TYPE_PRESETS in file_type_filters.py is already built from groups). Under fdu: U2 group_ids; the Symlinks group is kinds=[symlink] with no classification (Q25, U3 strict half); one summary per preset group. Changelog fragment; read the diffs of the two goldens above and cli-api-tree-groups.tryscript.md; update the Consumer Mapping. Needs 0.3. Review A2, A3, B1 on #1003.

## Notes

2026-12-02 (review C2 on #1003): GroupedTreeQuery is decided at the start of step 0.5, after this step, so this step always has the kind: the grouped read carries the Symlinks group as one more group (seven of MAX_TREE_GROUPS), and the comment beside MAX_TREE_GROUPS counts it. Review C5: "after Other" and the kind selection were part of the option the maintainer chose for decision 5 ("A separate group after Other, everywhere: working tree and Git revisions. The contract gains a kind selection so the group can be filtered."). Review C8 (presets as registry ids as a separate layer) was declined: it stays in this step.
