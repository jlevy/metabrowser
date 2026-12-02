---
type: is
id: is-01m8nr7n118cvz2qskhax2pjzf
title: Defer closed Folder Overview Details rendering during indexing
kind: bug
status: closed
priority: 2
version: 6
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/980
    at: 2026-11-30T08:17:39.859Z
delegate: codex@spud10
labels: []
dependencies: []
parent_id: is-01m8nqnyk2ktp1bbhp46wv7kwp
child_order_hints:
  - is-01m8nrs5wztc04t42erpa1jgrj
  - is-01m8nschft8jzyp221738hc971
hold: null
hold_until: null
created_at: 2026-11-30T08:13:09.536Z
updated_at: 2026-11-30T09:20:51.642Z
started_at: 2026-11-30T08:13:10.217Z
closed_at: 2026-11-30T09:20:51.582Z
close_reason: "Merged PR #980 at 996b8c10b with independent correctness and performance approvals on 92e9adacd. Full local lint, 11308 parallel tests, 84 serial tests, 100 Chrome tests and 168 goldens passed, as did exact hosted CI. Release timing comparisons remain under mb-newf."
resolution: null
duplicate_of: null
---
The closed Details table was rebuilt during catalog refreshes. Keep the newest model and reconcile detail rows when the panel is opened, with visible summary, keyboard focus and closing motion preserved. Check first-open cost and full paired release timings on the merged candidate.
