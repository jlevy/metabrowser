---
type: is
id: is-01m8n5ncgdmwhp9h4tc7p23dr9
title: Fit embedded front matter Tree and Source to their content
kind: bug
status: in_progress
priority: 2
version: 6
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/977
    at: 2026-11-30T07:00:32.662Z
delegate: codex@spud10.local
labels: []
dependencies: []
parent_id: is-01m7wysdnvzch4gb5zvqwvn04e
child_order_hints:
  - is-01m8nmghy704br9hr7dbm8dn0a
  - is-01m8nmgjg2w36napa53aa1s9wn
  - is-01m8nmgk273t9ewrp9eah63bcy
hold: null
hold_until: null
created_at: 2026-11-30T02:48:36.620Z
updated_at: 2026-11-30T07:08:08.134Z
started_at: 2026-11-30T02:48:56.162Z
---
Markform and Markdown front matter Tree and Source should size naturally to small excerpts and use local vertical scrolling for longer content. Tree should fit its width and keep bounded initial expansion and its virtualized rows. Source preserves its lines and can scroll long lines horizontally in its own pane. Verify real browser geometry and CSS ownership.
