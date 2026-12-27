---
type: is
id: is-01mas92rz3rmxm97wk3s802htr
title: An open contributor page repeats its lookup through a backoff when the browser's clock is ahead
kind: bug
status: closed
priority: 2
version: 4
spec_path: docs/project/specs/active/plan-2026-12-25-cache-format-isolation-and-seamless-refetch.md
labels: []
dependencies: []
parent_id: is-01mappv7gc272shfyqtxyqdfy0
review: null
created_at: 2026-12-26T13:36:42.467Z
updated_at: 2026-12-27T16:05:44.549Z
closed_at: 2026-12-27T16:05:44.549Z
close_reason: "Merged to main in Stack #1245 (#1251, #1254, #1255, #1256, #1257) at ed1b6733b982e95287f29d5397ccd0e514464de5 with all 5 layers 24/24 CI green (ci-ok) and independent reviews addressed."
resolution: null
duplicate_of: null
---
Regression of https://github.com/jlevy/metabrowser/pull/1239, found 2026-12-26 (simulator: 101 asks in one schedule, 2 before that PR; session story: 20 jobs in 20 minutes where the backoff allows 7; not yet tried in a browser). When the browser's clock is more than the 60 s backoff ahead of the server's, so on another machine, the page takes the backoff for lifted and asks again with selected, which the server lets through a backoff. Fix on local branch work/profile-skew.
