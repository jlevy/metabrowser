---
type: is
id: is-01m9168bxyd5qg6vrfg4sznynn
title: Show the shared green rail for an added document in every diff presentation
kind: task
status: closed
priority: 2
version: 5
spec_path: docs/project/specs/active/plan-2026-08-17-general-diff-rendering.md
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1087
    at: 2026-12-04T19:09:26.260Z
delegate: codex@spud10
labels: []
dependencies:
  - type: blocks
    target: is-01m9186qegxafnveks9cm1z78a
parent_id: is-01m8xcc180grb24bb1vx2ft9q3
hold: null
hold_until: null
review: null
created_at: 2026-12-04T18:49:51.805Z
updated_at: 2026-12-04T19:47:15.058Z
started_at: 2026-12-04T18:49:53.547Z
closed_at: 2026-12-04T19:47:15.056Z
close_reason: "Formal stack #1088 merged at d06dd866 after exact paired reviews and CI. Verified continuous rail and transparent table shading against real KPress light and dark themes, including Source and fallback."
resolution: null
duplicate_of: null
---
Derive the whole-file addition marker from authoritative comparison change kind at the shared card boundary. Keep the semantic green rail across rendered and source, pending, folded and refused presentations. Verify that users can switch to source and that the marker does not depend on background color.
