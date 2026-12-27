---
type: is
id: is-01mapn5crc4xhahevfmdwp34mt
title: Produce polished Metabrowser GUI demo videos with co-developed Vidtk
kind: feature
status: in_progress
priority: 2
version: 6
spec_path: docs/project/specs/active/plan-2026-12-01-shared-demo-toolkit.md
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1253
    at: 2026-12-26T14:29:20.226Z
  - kind: pr
    url: https://github.com/jlevy/vidtk/pull/33
    at: 2026-12-26T14:29:20.227Z
delegate: antigravity-c53356d8@spud10.local
labels: []
dependencies: []
parent_id: is-01m8q4gntff7xgxwf2wddarzpg
hold: null
hold_until: null
created_at: 2026-12-25T13:10:07.878Z
updated_at: 2026-12-27T15:42:12.826Z
started_at: 2026-12-25T13:10:31.669Z
---
Co-develop Vidtk GUI visual polish (studio framing, floating overlays, 1x auto-hiding cursor, key-hold Shift reveal, smooth scroll) via vendor/vidtk submodule and produce verified end-to-end Metabrowser videos (Hero README + 3 feature clips) with linked PRs in jlevy/vidtk and jlevy/metabrowser.

## Notes

Upgraded vendor/vidtk to b9afe39 (13/13 CI green on jlevy/vidtk#33) with customizable keystroke badge placement/size/radius and declarative square callout/title primitives; updated all 4 studio scenarios for PR Commits (M), Diff file-type filter, and Issues (I); fixed missing metabrowser-diff-host on PR single-commit diffs; recorded, re-rendered, and visually verified 40/40 checks across all 4 native macOS demos (all WebPs <= 4.4 MB); pushed 1ff71be95 to PR #1253.
