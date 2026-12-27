---
type: is
id: is-01mas92rz3rmxm97wk3s802htr
title: An open contributor page repeats its lookup through a backoff when the browser's clock is ahead
kind: bug
status: in_progress
priority: 2
version: 3
spec_path: docs/project/specs/active/plan-2026-12-25-cache-format-isolation-and-seamless-refetch.md
labels: []
dependencies: []
parent_id: is-01mappv7gc272shfyqtxyqdfy0
created_at: 2026-12-26T13:36:42.467Z
updated_at: 2026-12-27T15:41:44.352Z
---
Regression of https://github.com/jlevy/metabrowser/pull/1239, found 2026-12-26 (simulator: 101 asks in one schedule, 2 before that PR; session story: 20 jobs in 20 minutes where the backoff allows 7; not yet tried in a browser). When the browser's clock is more than the 60 s backoff ahead of the server's, so on another machine, the page takes the backoff for lifted and asks again with selected, which the server lets through a backoff. Fix on local branch work/profile-skew.
