---
type: is
id: is-01m8t3q5rz2cqdzmdbdm65dqqc
title: Make copied native Doctor rerun commands safe for unusual executable paths
kind: bug
status: open
priority: 2
version: 1
spec_path: docs/project/specs/active/plan-2026-11-30-setup-doctor-and-agent-troubleshooting.md
labels: []
dependencies: []
parent_id: is-01m8pycdsqg2smy0x5w4q870fs
created_at: 2026-12-02T00:50:50.266Z
updated_at: 2026-12-02T00:50:50.266Z
---
Found during exact PR #1000 review. Copy Command and report context use LaunchSpec.commandLine for paths that can contain line breaks or control/format characters. Use the CLI Doctor hint’s copy-safety semantics so unsupported paths cannot produce a misleading shell-ready command. Preserve shell quoting and actual process launch.
