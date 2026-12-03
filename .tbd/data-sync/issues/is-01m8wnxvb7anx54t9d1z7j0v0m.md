---
type: is
id: is-01m8wnxvb7anx54t9d1z7j0v0m
title: Preserve proven earlier changes when lower stack layers advance
kind: bug
status: open
priority: 2
version: 3
labels: []
dependencies: []
child_order_hints:
  - is-01m8wnxw8xrpym0jdj2h3sp6qq
created_at: 2026-12-03T00:47:32.198Z
updated_at: 2026-12-03T00:53:54.080Z
---
A valid GitHub stack can temporarily contain earlier versions of lower PRs after new commits land on their branches. The current comparison drops path attribution for the entire layer when its latest head is outside the top, which can omit paths whose earlier commits are already in the top. Reproduction on a seven-member stack: 294 changed paths between pinned base and top, 82 filtered solely by the latest-head rule. Assess attributable historical prefixes using ancestry and validated layer boundaries, without admitting unrelated base history or claiming newer tips are present. Explicitly outside the CLI 0.16.0 release gate.

## Notes

Astra verified the public vidtk stack #7 at top PR #8 commit 8004d7805. Its latest #1/#2/#3 heads are outside the top. The top contains older tips 4e37637, 32ad5e4, and ec6aca0 respectively; #5 contains the earlier #3 tip. The pinned Git diff has 294 changed paths, of which 82 lack a held current layer and are filtered. A conservative intersection of provable earlier layer ranges with that layer’s own known path set recovered the 82 in this case. A general solution needs verified boundaries on rebases, skipped layers, and unrelated base merges. Separate from release.
