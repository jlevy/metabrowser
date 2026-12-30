---
type: is
id: is-01mb3skf4reg2dzyb3479w9wwc
title: Extract shared external-CLI tool helpers in tool_install.py and bounded subprocess helpers in plugin_api.py
kind: task
status: closed
priority: 2
version: 4
spec_path: docs/project/specs/active/plan-2026-12-29-fdu-code-analysis-extension.md
delegate: antigravity-c7a72ff5@spud10.local
labels: []
dependencies:
  - type: blocks
    target: is-01mb3sme63w8bgmmhba3sv0m9s
parent_id: is-01mb2jv9c4cc8xg9kypn3khnfv
hold: null
hold_until: null
review: null
created_at: 2026-12-30T15:37:50.997Z
updated_at: 2026-12-30T18:22:13.246Z
started_at: 2026-12-30T15:40:46.060Z
closed_at: 2026-12-30T18:22:13.246Z
close_reason: "Merged in Phase 1 stack #1326 (PRs #1323, #1324, #1325 -> main 31208f5)."
resolution: null
duplicate_of: null
---
PR 1.1: Extend tool_install.py with cargo/uv_tool install_method detection, shared parse_release_tuple/version_below_minimum, and TTL single-flight CliToolStatusCache reused by gh_status.py and fdu_status.py. Export PluginAvailability, run_bounded_tool, and stream_bounded_tool_lines from plugin_api.py wrapping git/process.py isolation, cancellation, and event_log spans.
