---
type: is
id: is-01mb3skf4reg2dzyb3479w9wwc
title: Extract shared external-CLI tool helpers in tool_install.py and bounded subprocess helpers in plugin_api.py
kind: task
status: open
priority: 2
version: 2
spec_path: docs/project/specs/active/plan-2026-12-29-fdu-code-analysis-extension.md
labels: []
dependencies:
  - type: blocks
    target: is-01mb3sme63w8bgmmhba3sv0m9s
parent_id: is-01mb2jv9c4cc8xg9kypn3khnfv
created_at: 2026-12-30T15:37:50.997Z
updated_at: 2026-12-30T15:38:22.780Z
---
PR 1.1: Extend tool_install.py with cargo/uv_tool install_method detection, shared parse_release_tuple/version_below_minimum, and TTL single-flight CliToolStatusCache reused by gh_status.py and fdu_status.py. Export PluginAvailability, run_bounded_tool, and stream_bounded_tool_lines from plugin_api.py wrapping git/process.py isolation, cancellation, and event_log spans.
