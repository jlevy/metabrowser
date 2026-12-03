---
type: is
id: is-01m8yjn6np3m7snzzzv2eek0v7
title: Use the same file-type colors in Files Overview and file icons
kind: bug
status: in_progress
priority: 2
version: 5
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
created_at: 2026-12-03T18:28:52.020Z
updated_at: 2026-12-03T19:10:45.369Z
started_at: 2026-12-03T18:29:51.414Z
---
Verify Markdown and other concrete file types use the same palette hue in file icons and Files Overview. Keep category-heading icons like Documentation neutral and color family and extension icons by construction. Evaluate a tunable, shared pair of tones for compact icon ink and larger Treemap fills, using theme-appropriate contrast and avoiding per-family or per-surface color overrides. Verify both themes visually.

## Notes

Local implementation commit 7afc779e5be0caaae054a25b3016408d7c2536b9 is ready for parent review. Complete required fileTypeIcon descriptors now reach Overview Details, table source links, folder/Treemap tooltips, and descriptor-keyed canvas color probes; link-card and inline-link adapters already forwarded style. One measured 85% file-ink share gives every registered family at least 3:1 contrast in both themes, with neutral category headings and unchanged chart/Treemap fill recipes. Frozen make format and lint-check passed; 52 focused tests passed, including both Chrome fixtures and canvas pixel checks. Startup transfer is unchanged at 225776 bytes, 15 bytes below the current gate. Review screenshots and color readings are retained outside temporary scratch. No push, PR, app update, or restart; parent owns combined-tree review and hosted/full verification.
