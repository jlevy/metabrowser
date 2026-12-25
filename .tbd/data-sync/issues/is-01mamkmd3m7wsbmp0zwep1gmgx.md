---
type: is
id: is-01mamkmd3m7wsbmp0zwep1gmgx
title: "Spec: GitHub Issues browsing and Pull Request parity"
kind: epic
status: in_progress
priority: 1
version: 9
spec_path: docs/project/specs/active/plan-2026-12-24-github-issues-and-pr-parity.md
delegate: antigravity-99f81b03@spud10.local
labels: []
dependencies: []
child_order_hints:
  - is-01ma7gv981qj12njsytmqckv4s
  - is-01ma7gvaaaagkbeedp2acjebhh
  - is-01mamjydsj214xbaa8bb2p3q67
  - is-01mapqvrj4a2s2hp04e9a38avc
hold: null
hold_until: null
created_at: 2026-12-24T18:04:53.747Z
updated_at: 2026-12-25T13:57:18.019Z
started_at: 2026-12-24T18:05:54.270Z
---

## Notes

All 3 phases implemented and submitted as 3 formal GitHub PR stacks (13 PRs total): Phase 1 Stack #1205 (PRs #1200-#1204, base main 8d0996571, 5/5 CI green); Phase 2 Stack #1217 (PRs #1212-#1216, base stack/issues-p1-5-search-pulse-and-updates, 5/5 CI green); Phase 3 Stack #1221 (PRs #1218-#1220, base stack/issues-p2-5-url-reduction-cli-and-macos-contract; #1218 24/24 jobs passed, #1220 23/23 jobs passed, #1219 22/23 passed with 1 transient activity-chrome 25s flake). Next convenient milestone: rebase Stack #1205 -> #1217 -> #1221 onto latest origin/main aa5589531 (#930, #940, #941, #1209). Merge-tree preview shows only 5 conflicting files (all in Phase 1, zero new conflicts in Phases 2 or 3): devtools/check_parity.py, src/metabrowser/cli/show_cli.py, src/metabrowser/counterpart.py, src/metabrowser/static/main-tabs.js, tests/golden/cli-api-shell.tryscript.md.
