---
type: is
id: is-01m8qb5rxba9z6xscfsj9vkx7s
title: Make the macOS Settings window larger and resizable
kind: bug
status: in_progress
priority: 2
version: 5
spec_path: docs/project/specs/active/plan-2026-11-30-setup-doctor-and-agent-troubleshooting.md
refs:
  - kind: other
    url: https://github.com/jlevy/metabrowser/pull/1000#issuecomment-7333614094
    title: Syntax-checked Doctor and resize integration patch
    at: 2026-12-02T03:11:23.140Z
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1029
    at: 2026-12-03T01:14:26.358Z
delegate: codex@spud10
labels: []
dependencies: []
parent_id: is-01m8pycdsqg2smy0x5w4q870fs
hold: null
hold_until: null
created_at: 2026-11-30T23:03:25.350Z
updated_at: 2026-12-03T01:14:26.359Z
started_at: 2026-11-30T23:03:38.515Z
---
Open the native Settings window at a modestly larger size, allow dragging its edge, and keep the user’s chosen size while switching between Setup, Plugins, and Check Setup. Preserve usable minimums and fit on smaller displays.

## Notes

Implemented and independently reviewed at 6abf839f. All 13 native Settings tests passed, including viewport bounds and frame preservation across tabs and reopening. Deployed the integrated development app d7d8eb09, preserving the already selected preview runtime 6d50a92 and its Contents update. Guide ready for the dependent PR after Setup publishes.
