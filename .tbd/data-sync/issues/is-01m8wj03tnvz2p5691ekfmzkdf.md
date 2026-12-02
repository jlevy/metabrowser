---
type: is
id: is-01m8wj03tnvz2p5691ekfmzkdf
title: Warn authors when a guided review mixes grouped and standalone steps
kind: bug
status: closed
priority: 2
version: 4
spec_path: docs/project/specs/active/plan-2026-11-24-guided-review-groups.md
delegate: codex@spud10
labels: []
dependencies: []
parent_id: is-01m8806zrnxn9jwj89hffd2yv7
hold: null
hold_until: null
review: null
created_at: 2026-12-02T23:38:52.116Z
updated_at: 2026-12-02T23:51:21.021Z
started_at: 2026-12-02T23:38:53.062Z
closed_at: 2026-12-02T23:51:21.019Z
close_reason: null
resolution: null
duplicate_of: null
---
A guide can currently mix top-level groups and individual steps without an authoring warning. Report a nonblocking structured authoring warning through the existing guide validation/read path, and recommend one outline style in the authoring skill. Existing mixed guides must still open, keep their numbered steps, and return ready when their pins match.

## Notes

Duplicate of existing mb-yyko, which carries the historical reviewed unpublished commit. The current work uses mb-yyko for the requested warn-only authoring policy.
