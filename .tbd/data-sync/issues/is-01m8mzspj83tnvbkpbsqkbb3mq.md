---
type: is
id: is-01m8mzspj83tnvbkpbsqkbb3mq
title: Recommend accelerated YAML in the standard Metabrowser install
kind: task
status: in_progress
priority: 2
version: 3
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/971
    at: 2026-11-30T01:11:49.607Z
delegate: codex@spud10.local
labels: []
dependencies: []
parent_id: is-01m8men4j995t96p5m3f8n64y3
hold: null
hold_until: null
created_at: 2026-11-30T01:06:06.528Z
updated_at: 2026-11-30T01:11:49.613Z
started_at: 2026-11-30T01:06:09.925Z
---
Update the README, installation guide, and macOS cask to recommend uv tool install with the released yaml-accelerator extra and GIL-enabled CPython on supported platforms. Preserve plain package installs for other runtimes and one-shot runs. The pinned accelerator has no free-threaded wheel and its source build fails on CPython 3.14.7t ARM64, so a generic dependency would break installation before SoftSchema can fall back. Revisit a package-wide default once upstream supports that ABI or standard dependency metadata can distinguish it.
