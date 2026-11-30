---
type: is
id: is-01m8prfpfpdnhs7efxfnfjjw4w
title: Write native release notes and document independent CLI and app release histories
kind: task
status: closed
priority: 2
version: 6
spec_path: docs/project/specs/active/plan-2026-11-10-native-macos-app.md
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/990
    at: 2026-11-30T21:12:46.772Z
delegate: codex@spud10
labels: []
dependencies: []
parent_id: is-01m8mq08gc376p3yqgrgdtpp61
child_order_hints:
  - is-01m8pvngy31rq0d0qjghqehk0q
hold: null
hold_until: null
created_at: 2026-11-30T17:36:47.586Z
updated_at: 2026-11-30T21:29:48.414Z
started_at: 2026-11-30T17:37:47.026Z
closed_at: 2026-11-30T21:29:48.388Z
close_reason: "Merged in PR #990 after the full local gate, independent Astra review, guided review verification, and green GitHub CI and macOS checks."
resolution: null
duplicate_of: null
---
Prepare a concise first app release brief covering CLI and core, plugin framework, new built-ins, and the native app. Give each build product its own note baseline and explain CLI runtime floors, dependency updates, and product-specific compatibility. Keep approved 0.15.0 CLI notes fixed and avoid backporting unpublished native features into released CLI history.

## Notes

Drafted four clean app note sections, independent CLI/native fragment queues and version histories, and release-note/approval instructions about recorded compatibility, same-product comparisons and historical corrections. Corrected B1 shared footer validation and B2 documented hygiene invocation. Folded in the owner’s late requirement to qualify each desktop alpha on only the latest published CLI, tracked by mb-9k9g. Native gate against 0.15.0 and 97 focused tests passed. Final make verify and guided PR are next.
