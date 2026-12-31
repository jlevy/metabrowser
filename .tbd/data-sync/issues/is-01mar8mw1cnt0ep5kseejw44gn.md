---
type: is
id: is-01mar8mw1cnt0ep5kseejw44gn
title: Retire changelog fragments and needless repository ceremony
kind: epic
status: closed
priority: 2
version: 12
spec_path: docs/project/specs/active/plan-2026-12-26-retire-changelog-fragments-and-repo-ceremony.md
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1247
    at: 2026-12-26T13:39:15.239Z
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1248
    at: 2026-12-26T13:39:15.735Z
delegate: antigravity-fe959989@spud10.local
labels: []
dependencies: []
child_order_hints:
  - is-01mar8n9mfbgxr2051m5avndd1
  - is-01mar8na7se1798fe1ncpzs117
  - is-01mar8navf8ysyhy9q3ah636k6
  - is-01mar8nbggf3qgtyb0gnn52p65
  - is-01mar8nc8g5ve9w1fa3hhs3dax
  - is-01masa3ty6ss59y4mbhjsy5nb1
  - is-01masa44wxmcft7z8jtx9rbhe9
hold: null
hold_until: null
review: null
created_at: 2026-12-26T04:09:52.426Z
updated_at: 2026-12-31T09:58:11.389Z
started_at: 2026-12-26T13:10:51.506Z
closed_at: 2026-12-31T09:58:11.389Z
close_reason: "Merged formal stack #1249 (PR #1247 retiring changelog.d/ + tag-based app-contract checks, and PR #1248 single-sourcing lint, consolidating doc footers, retiring TODO.md and 8 tbd shortcut forks, slimming docs/project/README.md, and demoting startup_script_transfer_kb to target) into main at e5e3153."
resolution: null
duplicate_of: null
---
Eliminate per-PR changelog fragment queues (changelog.d/ and apps/macos/changelog.d/) in favor of judgment-based release-time synthesis from git history and beads, replace prose-marker app-contract versioning with direct previous-tag comparison, and clean up adjacent repository process ceremony audited across devtools, docs, and tbd doc-forks.
