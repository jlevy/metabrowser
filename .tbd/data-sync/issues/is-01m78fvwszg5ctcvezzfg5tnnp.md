---
type: is
id: is-01m78fvwszg5ctcvezzfg5tnnp
title: Declare a compatible range for Softschema
kind: task
status: open
priority: 2
version: 7
spec_path: docs/project/specs/active/plan-2026-11-12-plugin-sources.md
assignee: null
delegate: null
labels: []
dependencies: []
parent_id: is-01m78ftefp9ks9100ebsm7sm29
hold: null
hold_until: null
created_at: 2026-11-12T18:21:06.238Z
updated_at: 2026-11-28T22:40:52.527Z
started_at: 2026-11-26T08:35:34.356Z
---
Reassess Softschema co-installation against the host lock and real consumer requirements. Upstream pins 0.10.0, so the former <0.10 proposal is obsolete. Check a resolver and a paired smoke test against the current consumer bounds, retaining the exact release lock. Explicit foreign environment support is independent of co-installation.

## Notes

Rewritten 2026-11-26 with the plan's second revision (review against main); supersedes the 2026-11-12 body.
