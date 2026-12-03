---
type: is
id: is-01m8q9sz6hpkmr4nz6px5m68zg
title: Keep the pull-files golden fixture within its setup deadline under load
kind: bug
status: open
priority: 3
version: 4
spec_path: docs/project/specs/active/plan-2026-08-21-load-time-performance.md
refs:
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/47062992298/job/144102962619
    at: 2026-12-03T08:17:05.947Z
delegate: codex@spud10
labels: []
dependencies: []
parent_id: is-01m0k5wh7jgr0dgs5y78kwwke1
hold: null
hold_until: null
created_at: 2026-11-30T22:39:29.997Z
updated_at: 2026-12-03T08:17:06.765Z
started_at: 2026-12-03T08:17:00.249Z
---
The unchanged cli-github-pull-files before hook hit its default 30-second ceiling on the merged release-notes baseline 0721877c1 and on the Setup candidate, including a one-file rerun. Its fixture preloads up to thirty fake GitHub pages before running any assertions. Measure fixture creation and reduce unnecessary setup work or choose a justified fixture-local deadline. Preserve the production request budgets and run ordinary CI without a host-specific override.
