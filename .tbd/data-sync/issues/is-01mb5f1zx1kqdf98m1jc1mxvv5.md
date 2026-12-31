---
type: is
id: is-01mb5f1zx1kqdf98m1jc1mxvv5
title: "PR #1339: Exclude Git metadata from FDU reports and graph membership"
kind: bug
status: in_progress
priority: 1
version: 2
delegate: codex-tracking-1339
labels: []
dependencies: []
parent_id: is-01mb5cmtc6nn707ngscb1jfx6b
hold: null
hold_until: null
created_at: 2026-12-31T07:12:01.439Z
updated_at: 2026-12-31T07:12:08.069Z
started_at: 2026-12-31T07:12:08.068Z
---
Final release testing of PR #1339 (https://github.com/jlevy/metabrowser/pull/1339) found FDU 0.8.1 counts .git sample hooks: a fresh Git repository with ignored=exclude reported 1602 code lines for 1202 lines of source, including 400 hook lines under .git. Exclude .git metadata from the report, file list and graph membership even with Show ignored enabled. Preserve .github source files and cover a nested repository. Coordinator owns code, git and GitHub work; close only after coordinator supplies fix SHA and verification evidence.
