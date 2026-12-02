---
type: is
id: is-01m8mq2vcfzvkagknfahh27qps
title: Use regular text for YAML and JSON source keys
kind: bug
status: closed
priority: 2
version: 11
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/967
    at: 2026-11-29T22:48:30.878Z
delegate: codex@spud10.local
labels: []
dependencies:
  - type: blocks
    target: is-01m8men4j995t96p5m3f8n64y3
parent_id: is-01m7wys8y3epj61gncgjakhsd0
child_order_hints:
  - is-01m8mrq0rsy461gknww8s95vxh
  - is-01m8mrq1pyme5cm1ht3n8getcq
  - is-01m8mssxq3msc0259q1yc0rvjx
  - is-01m8mssza1dnwcqx4fs7t9ezc9
  - is-01m8mst082j6cd4dmyvhp72ewm
  - is-01m8mtkcxqvbdgk0sx0r1cf70t
hold: null
hold_until: null
created_at: 2026-11-29T22:33:49.196Z
updated_at: 2026-11-30T01:09:58.284Z
started_at: 2026-11-29T22:34:35.148Z
closed_at: 2026-11-30T01:09:58.282Z
close_reason: "Merged PR #967 as febffde168a52582ddf418e707f86e3200b0465e from exact approved head 4703df5a802abfc9db26a6917757feb499afbb5f. Astra Review D approved, standard CI 46324353008, full verify 46324367526, and current main 46329693699 passed. The collapsed Markdown quoted-key Pygments case is tracked separately in mb-lw8o."
resolution: null
duplicate_of: null
---
Match structured Values and Tree key paint in YAML and JSON Source, Markdown excerpts, and syntax-highlighted diffs in both themes. Keep scalar values highlighted and limit the change to structured keys.
