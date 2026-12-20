---
type: is
id: is-01ma8e00qkynwjeey3fzndnwrh
title: "Flake: cli-github-pulls.tryscript.md status_scan_at race in sidekick.py"
kind: bug
status: open
priority: 3
version: 1
labels:
  - flake
dependencies: []
created_at: 2026-12-20T00:35:29.649Z
updated_at: 2026-12-20T00:35:29.649Z
---
Observed in CI run 50559084907 (job 156005461001) on cli-github-pulls.tryscript.md:984 ('a refresh returns at once, and the command says how it ended'): status_scan_at raced to a timestamp instead of null due to async scheduling in src/metabrowser/builtin_plugins/github/sidekick.py:944-957.
