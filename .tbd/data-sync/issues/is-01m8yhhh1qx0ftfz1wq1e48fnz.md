---
type: is
id: is-01m8yhhh1qx0ftfz1wq1e48fnz
title: Align text-adjacent icons through one optical baseline
kind: bug
status: in_progress
priority: 2
version: 4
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
updated_at: 2026-12-03T18:35:05.127Z
started_at: 2026-12-03T18:10:22.816Z
---
Check icons beside text visually, including file navigation and inline filename links, PR row labels, PR titles and PR views. Use one adjustable shared design token for the slight upward offset and apply it by construction. Use the same file icon height beside equal-sized text while the navigation retains a fixed column and inline uses natural icon widths. Preserve standalone icon centering, typography, color and hit targets.
