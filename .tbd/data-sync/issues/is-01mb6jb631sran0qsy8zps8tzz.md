---
type: is
id: is-01mb6jb631sran0qsy8zps8tzz
title: Replace hardcoded macOS ToolPaths.fdu and CLISetupPane row with generic trusted tool-directory discovery
kind: feature
status: open
priority: 2
version: 2
spec_path: docs/project/specs/active/plan-2026-12-31-external-cli-plugin-platform.md
labels: []
dependencies: []
parent_id: is-01mb6hhb2cp9vt1g0jtyte8tg3
created_at: 2026-12-31T17:28:42.847Z
updated_at: 2027-01-01T20:29:04.542Z
---

## Notes

Design review (2027-01-01): add ExecutableTrust.directoryRefusal(_ path:) (refusal() rejects directories and Homebrew admin group-write); keep Homebrew git/gh dirs ahead of /usr/bin and append trusted user-tool dirs AFTER systemPath to prevent shadowing git/gh/ssh; also update RuntimeModel.refreshAdvice in Sources/Metabrowser/CLISetupPane.swift (#1409).
