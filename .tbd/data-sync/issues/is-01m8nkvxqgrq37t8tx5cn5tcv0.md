---
type: is
id: is-01m8nkvxqgrq37t8tx5cn5tcv0
title: Investigate unsupported YAML scalar diagnostic on valid rendered Markdown
kind: bug
status: in_progress
priority: 2
version: 2
delegate: codex@spud10
labels: []
dependencies: []
parent_id: is-01m7wysdnvzch4gb5zvqwvn04e
hold: null
hold_until: null
created_at: 2026-11-30T06:56:50.928Z
updated_at: 2026-11-30T06:57:34.227Z
started_at: 2026-11-30T06:57:34.225Z
---
A readable rendered Markdown document reports Unsupported YAML tag or scalar spelling in the structured metadata view. Reproduce with the current renderer, pin down the YAML semantic mismatch, fix valid safe spellings and cover them using a synthetic fixture. Preserve rejection for unsupported or unsafe tags.
