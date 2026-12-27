---
type: is
id: is-01ma8e00qkynwjeey3fzndnwrh
title: "Flake: cli-github-pulls.tryscript.md status_scan_at race in sidekick.py"
kind: bug
status: closed
priority: 3
version: 2
labels:
  - flake
dependencies: []
review: null
created_at: 2026-12-20T00:35:29.649Z
updated_at: 2026-12-27T16:05:44.630Z
closed_at: 2026-12-27T16:05:44.630Z
close_reason: "Merged to main in Stack #1245 (#1251, #1254, #1255, #1256, #1257) at ed1b6733b982e95287f29d5397ccd0e514464de5 with all 5 layers 24/24 CI green (ci-ok) and independent reviews addressed."
resolution: null
duplicate_of: null
---
Observed in CI run 50559084907 (job 156005461001) on cli-github-pulls.tryscript.md:984 ('a refresh returns at once, and the command says how it ended'): status_scan_at raced to a timestamp instead of null due to async scheduling in src/metabrowser/builtin_plugins/github/sidekick.py:944-957.
