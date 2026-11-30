---
type: is
id: is-01m8np784sk3fb304qjkzhda64
title: Apply an exact cool-off cutoff to fresh CLI release Skill checks
kind: task
status: in_progress
priority: 2
version: 3
delegate: codex@spud10
labels: []
dependencies: []
parent_id: is-01m8men4j995t96p5m3f8n64y3
hold: null
hold_until: null
created_at: 2026-11-30T07:37:59.192Z
updated_at: 2026-11-30T11:07:43.300Z
started_at: 2026-11-30T07:37:59.853Z
---
The isolated release rehearsal found npm admitted one transitive dependency at 13.96 days under integer min-release-age=14. Use the repository npm configuration and an exact UTC npm BEFORE cutoff in the project-local Skill installation step, and verify the reviewed pinned version with exact archived bytes.

## Notes

Astra found that npx can reuse a previously resolved installer despite NPM_CONFIG_BEFORE. The revised checklist installs the reviewed skills 1.8.1 into a fresh npm prefix under the repository configuration, then invokes that prefix binary. Rehearsal verified nine registry signatures, three attestations, all nine dependency publication timestamps and byte-identical exported and installed Skill content. A dry-run refused a package published one second beyond the test cutoff. Close after the checklist lands in PR #972.
