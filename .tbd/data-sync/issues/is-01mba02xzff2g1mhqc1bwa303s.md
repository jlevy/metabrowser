---
type: is
id: is-01mba02xzff2g1mhqc1bwa303s
title: "PR #1439 A4: Tighten lifecycle guards on aborted root continuation busy callback and post-dispose mode toggles"
kind: bug
status: closed
priority: 3
version: 3
spec_path: docs/project/specs/active/plan-2027-01-01-scalable-softschema-and-structured-browsing.md
delegate: antigravity-41f61b70@spud10.local
labels: []
dependencies: []
parent_id: is-01mb9yyjbs9ex8y0nff34dsj8q
hold: null
hold_until: null
review: null
created_at: 2027-01-02T01:26:35.755Z
updated_at: 2027-01-02T01:46:15.028Z
started_at: 2027-01-02T01:26:44.821Z
closed_at: 2027-01-02T01:46:15.028Z
close_reason: "Fixed in 1346d751bde5152557e8c7e068451eeb105708c1 on PR #1439; verified locally and in GitHub CI (22/22 checks green)."
resolution: null
duplicate_of: null
---
PR #1439 Review A (https://github.com/jlevy/metabrowser/pull/1439#pullrequestreview-6587226648) finding A4 [Low]. Location: src/metabrowser/static/structured-node-table.js:525-531,1167-1173,1196-1231. Guard continuation busy(false) and buildRootGrid busy(loading) against abort/detachment, tighten alive check to verify table.parentNode === content, and guard renderRoot/mode toggles against signal.aborted.
