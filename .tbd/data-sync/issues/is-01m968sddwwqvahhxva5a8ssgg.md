---
type: is
id: is-01m968sddwwqvahhxva5a8ssgg
title: Qualify Agents stack 1064 for final review
kind: task
status: in_progress
priority: 2
version: 7
spec_path: docs/project/specs/active/plan-2026-12-03-live-agent-sessions.md
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1091#pullrequestreview-6212358539
    at: 2026-12-06T18:34:45.854Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/47685366024
    at: 2026-12-06T18:34:45.861Z
delegate: codex@spud10.local
labels: []
dependencies: []
parent_id: is-01m93pjebbdjyfg2fv2wbjgh4k
child_order_hints:
  - is-01m9693s00vtyk38wcr7eyy8qm
  - is-01m9693txb7sn0j7w5htrpq02m
  - is-01m9693wrrq5x55cn4wm9b5yyx
hold: null
hold_until: null
created_at: 2026-12-06T18:10:19.705Z
updated_at: 2026-12-06T18:34:56.334Z
started_at: 2026-12-06T18:11:07.999Z
---
Reconcile all ten exact-head reviews and findings, publish missing follow-up and dedicated review evidence, verify stack shape and CI, and mark the stack ready for final human review.

## Notes

Formal stack 1064, ten layers. Rebasing onto b097f58ae preserved six stable layer patch IDs and kept four sets of corrections at the owning layers. Published exact-head follow-up reviews and dedicated coverage, fixed dispositions for Tail, Conversation, usage history, and nested metadata, and tracked Tail measurement and eager projection under their open beads. Integrated focused tests passed 77 cases and six CLI transcripts passed all 39 commands. All ten guide pins and rendered 12-step stack guide verified. Hosted exact-head checks are queued/running.
