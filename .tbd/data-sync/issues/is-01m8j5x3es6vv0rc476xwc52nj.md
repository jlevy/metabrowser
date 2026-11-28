---
type: is
id: is-01m8j5x3es6vv0rc476xwc52nj
title: Extract the existing bounded plugin content-reader contract
kind: task
status: closed
priority: 1
version: 5
spec_path: docs/project/specs/active/plan-2026-11-12-plugin-sources.md
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/949
    at: 2026-11-28T22:56:57.869Z
labels: []
dependencies:
  - type: blocks
    target: is-01m78fvydw6w45j43phwjtsq5w
parent_id: is-01m78ftefp9ks9100ebsm7sm29
created_at: 2026-11-28T22:55:06.200Z
updated_at: 2026-11-28T23:26:44.587Z
closed_at: 2026-11-28T23:26:44.571Z
close_reason: "Implemented on #949, independently reviewed, and verified by focused chart and source tests, a CLI chart golden, and hosted CI at aa5565666."
resolution: null
duplicate_of: null
---
Move the existing ContentRef, ContentReader, ContentStat and ContentWindow, and bounded stat and window helpers, into a standard-library-only module used by the current Agents chart hook. Preserve exact source and plugin API imports and keep resolution and authority in the host. This is a small prerequisite of mb-3q4e without shipping a new SDK package, runtime binding, protocol or foreign execution.
