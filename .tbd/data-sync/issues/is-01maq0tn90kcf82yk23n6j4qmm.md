---
type: is
id: is-01maq0tn90kcf82yk23n6j4qmm
title: Give the GitHub projections' refresh requests a deadline
kind: bug
status: closed
priority: 3
version: 5
spec_path: docs/project/specs/active/plan-2026-12-25-cache-format-isolation-and-seamless-refetch.md
delegate: claude-code@vm
labels: []
dependencies: []
parent_id: is-01mappv7gc272shfyqtxyqdfy0
hold: null
hold_until: null
created_at: 2026-12-25T16:33:59.071Z
updated_at: 2026-12-27T15:41:44.352Z
started_at: 2026-12-26T01:07:51.260Z
closed_at: 2026-12-26T12:05:41.491Z
close_reason: Merged in https://github.com/jlevy/metabrowser/pull/1239
resolution: null
duplicate_of: null
---
Found in review of Stack 1230 at 720e4a2e, by reading. The projection sources' fetches in plugin-sdk-views.js (for example repo-metadata's postRefresh) carry an abort signal but no deadline, so a refresh that is never answered keeps its surface refreshing, and keeps savedGitHubData.reset() pending. The clear itself has a deadline since 82d958a3b. MetabrowserRequestErrors.withRequestDeadline is the existing helper.

## Notes

In https://github.com/jlevy/metabrowser/pull/1239 (draft, in review), 2026-12-26.
