---
type: is
id: is-01m8yjn6np3m7snzzzv2eek0v7
title: Use the same file-type colors in Files Overview and file icons
kind: bug
status: closed
priority: 2
version: 7
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1053
    at: 2026-12-03T19:10:45.368Z
delegate: codex@spud10
labels: []
dependencies: []
parent_id: is-01m7wysf407hkpj5n35r533gzc
hold: null
hold_until: null
review: null
created_at: 2026-12-03T18:28:52.020Z
updated_at: 2026-12-03T20:45:01.181Z
started_at: 2026-12-03T18:29:51.414Z
closed_at: 2026-12-03T20:45:01.181Z
close_reason: "Merged through #1056 into main at 7d342d7. Each original reviewed PR is marked merged by GitHub. Exact standard CI passed and native development build 6942 was restarted with the merged managed CLI. Post-merge and full source-attested runs are tracked on #1056."
resolution: null
duplicate_of: null
---
Verify Markdown and other concrete file types use the same palette hue in file icons and Files Overview. Keep category-heading icons like Documentation neutral and color family and extension icons by construction. Evaluate a tunable, shared pair of tones for compact icon ink and larger Treemap fills, using theme-appropriate contrast and avoiding per-family or per-surface color overrides. Verify both themes visually.

## Notes

Local implementation 7afc779e5be0caaae054a25b3016408d7c2536b9 is followed by contrast/docs fix 7eb86383b8416b686f8601d582067d14fcac14a8 and Chrome oracle follow-up 5ce72038207e89ff2eb9f74add2a33b714c0d7fd. The complete required fileTypeIcon descriptor reaches Overview Details, table source links, folder/Treemap tooltips, and descriptor-keyed canvas probes; existing inline/link-card adapters already forwarded style. Category icons remain neutral and chart/Treemap fill recipes are unchanged.

Astra identified that the initial 85% ink measurement covered only the page background. The final shared 72% ink token is measured across page, navigation, hover/focus, selection overlays, panel, tooltip, and actual normal Treemap tinted cells for every registry family in both themes. The lowest normal-cell contrast is TypeScript 3.0696:1 in light and Markdown 4.4422:1 in dark. All other covered surfaces clear 3.3646:1 light and 5.3082:1 dark. The pre-existing filtered Treemap hover gap is explicit in docs/tests and tracked separately as mb-zzu1 (light minimum 1.4810:1, dark 3.1567:1); this change preserves hover semantics.

Frozen make format and lint-check passed. The initial implementation passed 52 focused tests; final Overview palette and Treemap Chrome fixtures passed together (2 passed in 28.95s). The latter also checks that opaque SVG and ImageBitmap swatches exactly equal direct CSS-to-canvas ink in both themes. Measured six-pixel antialias drift is bounded separately; deliberately forcing production probes to raw-fill and neutral makes the oracle fail with errors far above its tolerance. Startup transfer is unchanged at 225776 bytes, 15 bytes under this branch's gate. Both follow-up commits passed normal applicable hooks, and the worktree is clean. Review screenshots/readings for the final tone are retained outside temporary scratch. Parent owns publishing, combined/full verification, preview deployment, and restart.
