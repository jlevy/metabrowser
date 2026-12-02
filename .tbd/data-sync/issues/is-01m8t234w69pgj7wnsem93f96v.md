---
type: is
id: is-01m8t234w69pgj7wnsem93f96v
title: "PR #1003 B1: step 0.4's symlinks group has no contract selection, and a Git revision still types symlink blobs"
kind: bug
status: closed
priority: 2
version: 3
spec_path: docs/project/specs/active/plan-2026-12-01-swappable-inventory-backend-on-fdu.md
delegate: claude-code@vm
labels: []
dependencies: []
parent_id: is-01m8t22mq9gdcqky1tgmmcz068
hold: null
hold_until: null
created_at: 2026-12-02T00:22:25.414Z
updated_at: 2026-12-02T00:58:22.075Z
started_at: 2026-12-02T00:22:33.039Z
closed_at: 2026-12-02T00:58:22.075Z
close_reason: "B1: fixed in 1f573a6a8 per maintainer decision 5: step 0.4 names the contract kind selection (InventoryFilter, TreeGroupFilter, API Changes), the folder group and browser reveal (cli-ui-files-group-by), the Git revision (blob index keeps the mode; cli-git-pin-groups moves links/to-readme.md to Symlinks), and the diff sidekick (type:symlinks matched by entry_type). Dispositions: https://github.com/jlevy/metabrowser/pull/1003#issuecomment-7331161938"
resolution: null
duplicate_of: null
---
Review B on jlevy/metabrowser#1003 (https://github.com/jlevy/metabrowser/pull/1003#issuecomment-7329485250), B1, severity Medium. plan :396-406, :343-344, :546-549; contract.py:980-1012, :1057 (TreeGroupFilter refuses a group with neither type group nor age band); tree_groups.py:87; git/content_routes.py:1780 (groups_for); git/tree_source.py:1119-1129 (_index_blob_records drops the mode); tests/golden/cli-git-pin-groups.txt:177, :263; builtin_plugins/diff/sidekick.py:437-441. Fix per maintainer decision of 2026-12-02: a Symlinks group after Other everywhere, Git revisions included; a contract kind selection on InventoryFilter and TreeGroupFilter; the sidekick's type:<id> acceptance handles type:symlinks.
