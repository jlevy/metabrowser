---
type: is
id: is-01m8yhhh1qx0ftfz1wq1e48fnz
title: Align text-adjacent icons through one optical baseline
kind: bug
status: in_progress
priority: 2
version: 5
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1050
    at: 2026-12-03T18:35:05.125Z
delegate: codex@spud10
labels: []
dependencies: []
parent_id: is-01m7wysf407hkpj5n35r533gzc
hold: null
hold_until: null
created_at: 2026-12-03T18:09:22.998Z
updated_at: 2026-12-03T19:41:23.885Z
started_at: 2026-12-03T18:10:22.816Z
---
Check icons beside text visually, including file navigation and inline filename links, PR row labels, PR titles and PR views. Use one adjustable shared design token for the slight upward offset and apply it by construction. Use the same file icon height beside equal-sized text while the navigation retains a fixed column and inline uses natural icon widths. Preserve standalone icon centering, typography, color and hit targets.

## Notes

2026-12-03 live preview feedback: sidebar icons should lift a fraction while inline serif README icons should sit a little lower and can extend just below the baseline. Folder view title icon placement is approved. Chrome on the actual README verified Source Sans 3/sidebar and PT Serif/prose, plus fallback and sans variants. Keep category and title scopes under their existing optical token and test the sidebar and inline roles against paint and text baseline.
