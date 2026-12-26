---
type: is
id: is-01mar8mw1cnt0ep5kseejw44gn
title: Retire changelog fragments and needless repository ceremony
kind: epic
status: in_progress
priority: 2
version: 11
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
created_at: 2026-12-26T04:09:52.426Z
updated_at: 2026-12-26T13:54:55.998Z
started_at: 2026-12-26T13:10:51.506Z
---
Eliminate per-PR changelog fragment queues (changelog.d/ and apps/macos/changelog.d/) in favor of judgment-based release-time synthesis from git history and beads, replace prose-marker app-contract versioning with direct previous-tag comparison, and clean up adjacent repository process ceremony audited across devtools, docs, and tbd doc-forks.
