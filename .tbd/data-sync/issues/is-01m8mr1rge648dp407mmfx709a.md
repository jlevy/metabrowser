---
type: is
id: is-01m8mr1rge648dp407mmfx709a
title: Use the shared Values presentation for Markdown diff metadata
kind: bug
status: closed
priority: 2
version: 6
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/968
    at: 2026-11-29T23:02:34.606Z
delegate: codex@spud10.local
labels: []
dependencies:
  - type: blocks
    target: is-01m8men4j995t96p5m3f8n64y3
parent_id: is-01m7wys8y3epj61gncgjakhsd0
child_order_hints:
  - is-01m8ms6hq2w3n7n5z57gbyevyh
hold: null
hold_until: null
created_at: 2026-11-29T22:50:42.058Z
updated_at: 2026-11-29T23:47:33.719Z
started_at: 2026-11-29T22:51:14.135Z
closed_at: 2026-11-29T23:47:33.717Z
close_reason: "Merged as 8f3dc70d9d89441fa194c647c677b9644b57321e from exact reviewed head b37473930e88e4386198c764db370c3424649fba in PR #968. Astra Review B approved after all Review A fixes. Standard CI run 46322028782 passed, and current main run 46322562598 was green before direct merge. The supplemental full verify 46322452759 and merged main 46324998103 remain tracked by the release bead mb-vo9s."
resolution: null
duplicate_of: null
---
Render Markdown diff front matter with the shared Field/Value grid and disclosure treatment. Preserve Current and Full filtering, accessible addition and deletion marks, and the all-fields-removed notice. Exercise the real renderer in the browserless transcript and Chrome.
