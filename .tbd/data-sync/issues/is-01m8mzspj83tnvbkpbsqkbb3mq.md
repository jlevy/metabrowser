---
type: is
id: is-01m8mzspj83tnvbkpbsqkbb3mq
title: Recommend accelerated YAML in the standard Metabrowser install
kind: task
status: closed
priority: 2
version: 4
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
updated_at: 2026-11-30T01:49:37.862Z
started_at: 2026-11-30T01:06:09.925Z
closed_at: 2026-11-30T01:49:37.860Z
close_reason: "Merged PR #971 as c993be45d11ed64bfe9a509f0873493c24f49e0c from exact approved head cda10668713bd44d9f31ed7f2c386d16eddabe5a. Independent Astra Review A approved, normal CI 46333275271 and native CI 46333275249 passed. Published v0.14.0 accelerated uv install ran in isolation. Hard default portability remains on mb-j39d."
resolution: null
duplicate_of: null
---
Update the README, installation guide, and macOS cask to recommend uv tool install with the released yaml-accelerator extra and GIL-enabled CPython on supported platforms. Preserve plain package installs for other runtimes and one-shot runs. The pinned accelerator has no free-threaded wheel and its source build fails on CPython 3.14.7t ARM64, so a generic dependency would break installation before SoftSchema can fall back. Revisit a package-wide default once upstream supports that ABI or standard dependency metadata can distinguish it.
