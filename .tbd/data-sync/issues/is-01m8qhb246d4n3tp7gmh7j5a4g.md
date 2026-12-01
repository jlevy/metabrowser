---
type: is
id: is-01m8qhb246d4n3tp7gmh7j5a4g
title: Tiered prefetch ask and a lane that keeps up
kind: task
status: open
priority: 1
version: 2
spec_path: docs/project/specs/active/plan-2026-11-30-prefetch-visible-first.md
labels: []
dependencies: []
parent_id: is-01m8qhaytkwcm6k9jdrtvh3ddq
created_at: 2026-12-01T00:51:10.085Z
updated_at: 2026-12-01T02:45:10.997Z
---
The lane runs one item at a time, records and files taking turns, and its caps count items started, not points charged. Tiers in the ask, files ahead of records within a tier, a few items at once, caps by points charged.

## Notes

Audit 2026-11-30 (quick.md, Chrome, #996 server, load 15): after LOCAL_LISTS_AT_ONCE and commits_present, the Pulls list's change lines still pend ~3.1 s on step 16 (G) and ~1.1 s on P. Rows drawn by the all-states walk (pulls?state=all&limit=8&after=...) are mostly merged pull requests whose lists the store cannot give from the base branch, so the lane reads them from GitHub one at a time. Next: tier the ask by what is on screen, and list a merged pull request from its record's comparison or merge commit in the store.
