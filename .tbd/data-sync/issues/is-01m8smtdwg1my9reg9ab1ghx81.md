---
type: is
id: is-01m8smtdwg1my9reg9ab1ghx81
title: "Quick Search flashes its Searching spinner for one frame after #"
kind: bug
status: in_progress
priority: 3
version: 3
delegate: claude-code@spud10.local
labels: []
dependencies: []
hold: null
hold_until: null
created_at: 2026-12-01T20:30:28.239Z
updated_at: 2026-12-01T22:22:56.510Z
started_at: 2026-12-01T22:22:56.509Z
---

## Notes

Gui-demo quick take 2026-12-01: after # in Quick Search, '#' alone runs a full files+pulls server search (controller.search target all). It took ~137 ms at load 12-20, so SEARCHING_STATUS_DELAY_MS (120, search-palette.js) let the spinner show for 17 ms, one frame, and verify.mjs's hold check failed on step 13. Options: answer a bare pull prefix from the loaded pull requests without a server search, or end the status's delay against the search's own progress.
