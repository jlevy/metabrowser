---
type: is
id: is-01mb2aw0tphj1t3vg4tsvw4ctx
title: Use shared age-bucket colorization and heading formatting on Activity tab age groups
kind: bug
status: closed
priority: 1
version: 3
delegate: antigravity-969a4d86@spud10.local
labels: []
dependencies: []
hold: null
hold_until: null
review: null
created_at: 2026-12-30T02:01:08.181Z
updated_at: 2026-12-30T03:18:50.016Z
started_at: 2026-12-30T02:01:18.835Z
closed_at: 2026-12-30T03:18:50.016Z
close_reason: "Merged in PR #1309"
resolution: null
duplicate_of: null
---
Activity tab groups events by age using plain uncolorized section headings instead of the shared age-bucket formatting and age-tier colorization used when grouping by age in the Files nav column. Share the age-bucket key/token/formatting primitive across Files nav and Activity tab (and any other age-grouped list), and document the rule in docs/design-system.md.
