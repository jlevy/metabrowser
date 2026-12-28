---
type: is
id: is-01mapn5crc4xhahevfmdwp34mt
title: Produce polished Metabrowser GUI demo videos with co-developed Vidtk
kind: feature
status: in_progress
priority: 2
version: 7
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
updated_at: 2026-12-28T16:31:30.679Z
started_at: 2026-12-25T13:10:31.669Z
---
Co-develop Vidtk GUI visual polish (studio framing, floating overlays, 1x auto-hiding cursor, key-hold Shift reveal, smooth scroll) via vendor/vidtk submodule and produce verified end-to-end Metabrowser videos (Hero README + 3 feature clips) with linked PRs in jlevy/vidtk and jlevy/metabrowser.

## Notes

Merged upstream origin/main (7b478d00a, v0.19.0 / macos-v0.2.0), regenerated all 4 studio macOS demos with +50% larger callouts/keycaps, published hero set metabrowser-demo-071a40fa09b9 (3.9 MB WebP) to demos release and embedded in README.md (main video only). Full make verify + make demo-check-release passed; PR #1253 is 25/25 CI green at 9762706f2 and upstream vidtk#33 is 13/13 CI green at 0b93795.
