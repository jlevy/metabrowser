---
type: is
id: is-01masmyhk8ge97bx4xwbh72d47
title: A filtered list can say '0 matching' when the saved and GitHub's counts agree but the sets differ
kind: bug
status: open
priority: 3
version: 2
spec_path: docs/project/specs/active/plan-2026-12-25-cache-format-isolation-and-seamless-refetch.md
labels: []
dependencies: []
parent_id: is-01mappv7gc272shfyqtxyqdfy0
created_at: 2026-12-26T17:04:06.760Z
updated_at: 2026-12-27T15:41:44.352Z
---
Pull request 1251, review B1; the Issues list follows the same rule (pull request 1255). A list whose scan is not complete counts as whole once as many rows of the state are saved as GitHub counts. When one was closed and another opened since the last scan of changes, the counts agree and one is missing, so a filter can say none match until the next refresh reads the change. Fix: the route says whether the window's own list was read to its end (done[name] or done['all']), and both lists use that instead of the counts. Waits on: pull requests 1251 and 1255 merged.
