---
type: is
id: is-01m8np784sk3fb304qjkzhda64
title: Apply an exact cool-off cutoff to fresh CLI release Skill checks
kind: task
status: closed
priority: 2
version: 5
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/972
    at: 2026-11-30T12:05:47.429Z
delegate: codex@spud10
labels: []
dependencies: []
parent_id: is-01m8men4j995t96p5m3f8n64y3
hold: null
hold_until: null
created_at: 2026-11-30T07:37:59.192Z
updated_at: 2026-11-30T12:05:49.079Z
started_at: 2026-11-30T07:37:59.853Z
closed_at: 2026-11-30T12:05:49.078Z
close_reason: "PR #972 merged the fresh npm prefix with exact UTC cutoff and direct binary invocation. Rehearsal verified the isolated resolver, signatures, bytes, and cutoff refusal."
resolution: null
duplicate_of: null
---
The isolated release rehearsal found npm admitted one transitive dependency at 13.96 days under integer min-release-age=14. Use the repository npm configuration and an exact UTC npm BEFORE cutoff in the project-local Skill installation step, and verify the reviewed pinned version with exact archived bytes.

## Notes

Astra found that npx can reuse a previously resolved installer despite NPM_CONFIG_BEFORE. The revised checklist installs the reviewed skills 1.8.1 into a fresh npm prefix under the repository configuration, then invokes that prefix binary. Rehearsal verified nine registry signatures, three attestations, all nine dependency publication timestamps and byte-identical exported and installed Skill content. A dry-run refused a package published one second beyond the test cutoff. Close after the checklist lands in PR #972.
