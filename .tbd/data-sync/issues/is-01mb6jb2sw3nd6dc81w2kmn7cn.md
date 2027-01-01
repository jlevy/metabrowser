---
type: is
id: is-01mb6jb2sw3nd6dc81w2kmn7cn
title: Add Tools MenuMeter channel (hue 195deg), per-tool Event Log tags/filtering, run_plugin_cli, and pluggable semantics
kind: feature
status: in_progress
priority: 2
version: 3
spec_path: docs/project/specs/active/plan-2026-12-31-external-cli-plugin-platform.md
delegate: antigravity-c7a72ff5@spud10.local
labels: []
dependencies: []
parent_id: is-01mb6hhb2cp9vt1g0jtyte8tg3
hold: null
hold_until: null
created_at: 2026-12-31T17:28:39.481Z
updated_at: 2027-01-01T22:01:20.654Z
started_at: 2027-01-01T22:01:20.652Z
---

## Notes

Design review (2027-01-01): align with #1395 (ACTIVITY_BUCKET_S=10, ACTIVITY_WINDOW_S=240 = 4m, headerBarCount=8); append tool_ok at index 6 of ActivityMeter 7-tuple + shift per-bucket tool maps; include inFlight.tool in nextDelayMs(); add local-folder wake-up past FOLDER_POLL_MS=30s; cap Light --meter-tool chroma <=0.085 at hue 195deg (sRGB gamut ceiling 0.088 at L=52%); fix describeHealth() local-vs-remote summary copy on mode==='folder'; keep git_process_started() alias + update test_server_timing.py regex.
