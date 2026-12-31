---
type: is
id: is-01mb5f1zx1kqdf98m1jc1mxvv5
title: "PR #1339: Exclude Git metadata from FDU reports and graph membership"
kind: bug
status: closed
priority: 1
version: 3
delegate: codex-tracking-1339
labels: []
dependencies: []
parent_id: is-01mb5cmtc6nn707ngscb1jfx6b
hold: null
hold_until: null
review: null
created_at: 2026-12-31T07:12:01.439Z
updated_at: 2026-12-31T07:14:18.096Z
started_at: 2026-12-31T07:12:08.068Z
closed_at: 2026-12-31T07:14:18.096Z
close_reason: "Fixed in https://github.com/jlevy/metabrowser/commit/e42cb0a9ce29c29a0866db266a63bd304d6d681a. Coordinator supplied evidence: live FDU regression failed before; all 16 backend tests and all 12 golden commands passed after. Actual Chrome plus FDU measured 1202 source lines in a new Git repository, then 1225 including 23 ignored lines after Retry, excluding .git metadata. Parent mb-pt56 remains in_progress; future vizz follow-up mb-dapb remains open."
resolution: null
duplicate_of: null
---
Final release testing of PR #1339 (https://github.com/jlevy/metabrowser/pull/1339) found FDU 0.8.1 counts .git sample hooks: a fresh Git repository with ignored=exclude reported 1602 code lines for 1202 lines of source, including 400 hook lines under .git. Exclude .git metadata from the report, file list and graph membership even with Show ignored enabled. Preserve .github source files and cover a nested repository. Coordinator owns code, git and GitHub work; close only after coordinator supplies fix SHA and verification evidence.
