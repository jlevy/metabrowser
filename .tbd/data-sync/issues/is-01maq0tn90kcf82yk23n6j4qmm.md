---
type: is
id: is-01maq0tn90kcf82yk23n6j4qmm
title: Give the GitHub projections' refresh requests a deadline
kind: bug
status: open
priority: 3
version: 1
labels: []
dependencies: []
parent_id: is-01mappv7gc272shfyqtxyqdfy0
created_at: 2026-12-25T16:33:59.071Z
updated_at: 2026-12-25T16:33:59.071Z
---
Found in review of Stack 1230 at 720e4a2e, by reading. The projection sources' fetches in plugin-sdk-views.js (for example repo-metadata's postRefresh) carry an abort signal but no deadline, so a refresh that is never answered keeps its surface refreshing, and keeps savedGitHubData.reset() pending. The clear itself has a deadline since 82d958a3b. MetabrowserRequestErrors.withRequestDeadline is the existing helper.
