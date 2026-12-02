---
type: is
id: is-01m8wbe5mv3wp9zf6ssaj7s1n1
title: Keep file link cards visible when optional metadata stalls
kind: bug
status: closed
priority: 2
version: 4
spec_path: docs/project/specs/active/plan-2026-11-10-native-macos-app.md
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1017
    at: 2026-12-02T21:45:46.925Z
delegate: codex@spud10
labels: []
dependencies: []
parent_id: is-01m8w94az7aw2ty1gz0qrcdnkx
hold: null
hold_until: null
review: null
created_at: 2026-12-02T21:44:12.697Z
updated_at: 2026-12-02T23:01:24.968Z
started_at: 2026-12-02T21:45:46.318Z
closed_at: 2026-12-02T23:01:24.968Z
close_reason: "Implemented and verified in Metabrowser PR #1017, merged into main at b4a96ca079ade9723a65853f00bd6816aff7a36e."
resolution: null
duplicate_of: null
---
In PR #1017, the file card waits for optional metadata before showing any destination. A slow or stalled read, including one ahead in the shared read slot, can hide a known destination for the whole pointer rest. Start the shared tooltip's appear delay at intent, give metadata a chance to enrich the pending card, and keep the same destination in view when the read finishes after it appears.
