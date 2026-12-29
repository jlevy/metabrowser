---
type: is
id: is-01mapn5crc4xhahevfmdwp34mt
title: Produce polished Metabrowser GUI demo videos with co-developed Vidtk
kind: feature
status: closed
priority: 2
version: 9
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
review: null
created_at: 2026-12-25T13:10:07.878Z
updated_at: 2026-12-29T21:48:14.024Z
started_at: 2026-12-25T13:10:31.669Z
closed_at: 2026-12-29T21:48:14.024Z
close_reason: "Merged PR #1253 into main with vendored vidtk v0.3.0, studio .vidtk.md demos, review gallery, design-system primitives, and README hero demo set b46005626ca4."
resolution: null
duplicate_of: null
---
Co-develop Vidtk GUI visual polish (studio framing, floating overlays, 1x auto-hiding cursor, key-hold Shift reveal, smooth scroll) via vendor/vidtk submodule and produce verified end-to-end Metabrowser videos (Hero README + 3 feature clips) with linked PRs in jlevy/vidtk and jlevy/metabrowser.

## Notes

Refined MB branding (144px MB icon, black small-caps METABROWSER wordmark, macOS MB title-bar mark, neutral monochrome studio defaults, lower-right frosted callouts, bottom-left dark keycaps without blue borders, concise fact-list intro cards without em dashes), implemented first-class off-camera browser warmup and macOS WebKit timing/FrameWriter fixes in vendored Vidtk PR #33 (76c0902, 13/13 CI green), fixed WebKit Commits sidebar scrollTop reset in git-panel.js with regression test, fixed Pulls state=all cohort prewarming in warm-pulls.mjs, filmed and verified all 4 macOS demos 40/40 green (10/10 each, 0 busy states), republished main hero demo set b46005626ca4 (4.5 MB WebP) to README.md, passed make verify and refreshed guided reviews on both PRs.
