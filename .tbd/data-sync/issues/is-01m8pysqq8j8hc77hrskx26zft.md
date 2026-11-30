---
type: is
id: is-01m8pysqq8j8hc77hrskx26zft
title: Document the troubleshooting handoff and verify Setup on the rebuilt native app
kind: task
status: in_progress
priority: 2
version: 3
spec_path: docs/project/specs/active/plan-2026-11-30-setup-doctor-and-agent-troubleshooting.md
delegate: codex@spud10
labels: []
dependencies: []
parent_id: is-01m8pycdsqg2smy0x5w4q870fs
hold: null
hold_until: null
created_at: 2026-11-30T19:27:08.007Z
updated_at: 2026-11-30T20:58:37.181Z
started_at: 2026-11-30T19:27:19.723Z
---
Document entry points in the CLI, agent skill, and app, then prove one end-to-end failure, diagnosis, remediation and rerun. Verify native Setup and Check Setup, log and built-in plugin navigation, and restart the rebuilt local app with the updated CLI.

## Notes

Local development preview d281ae33 built from the reviewed Setup, CLI settings, and alpha runtime-policy branches. Installed the preview runtime with uv and verified metab 0.16.0.dev11+d281ae3, the accelerated parser, and one restored app server. The published global CLI remains 0.15.0. Settings override and reset were verified in isolated config. Guided PR review and CI are still pending.
