---
type: is
id: is-01marhna8v6m9y0eb8bvy86qh6
title: Do not call an aborted refresh superseded, which is asked again
kind: bug
status: in_progress
priority: 2
version: 2
labels: []
dependencies: []
parent_id: is-01mappv7gc272shfyqtxyqdfy0
created_at: 2026-12-26T06:47:24.187Z
updated_at: 2026-12-26T09:12:00.381Z
---
Re-review of https://github.com/jlevy/metabrowser/pull/1237, 2026-12-26. refreshRun answers superseded for an AbortError in the run's own epoch, which nothing overtook, and createIdentityAsk asks again at once. No product path aborts that way today; injected in a page it sent 593 asks in 5 s, so a future timeout made with controller.abort() would loop. Give that end its own name (also for a released handle) and leave the question asked, as for failed. Nits for the same change: end.run is written after armRevalidation and before applyProjectionSnapshot, so a throw there tells the wrong end; the handler in createIdentityAsk has no catch for a throwing revisit; the docs disagree on whether an abort is superseded. Being done on work/refresh-2.

## Notes

In https://github.com/jlevy/metabrowser/pull/1239 (draft, in review), 2026-12-26.
