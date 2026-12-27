---
type: is
id: is-01masf1hd06dvjcb47tpcsg85a
title: "Offline work stack: pages do not recover by themselves after GitHub could not be reached at all"
kind: bug
status: open
priority: 1
version: 2
spec_path: docs/project/specs/active/plan-2026-12-25-cache-format-isolation-and-seamless-refetch.md
labels: []
dependencies: []
parent_id: is-01mappv7gc272shfyqtxyqdfy0
created_at: 2026-12-26T15:20:53.407Z
updated_at: 2026-12-27T15:41:44.352Z
---
Found while building layer 2 of the fixes stack (review of the offline work stack's top, 71b88c372).

While ConnectivityCoordinator holds api.github.com offline (connectivity_would_defer), snapshot_verdict
in repository_snapshot.py and the matching check in contributors.py answer not_due and name no wait, so
an open page has no time at which to ask again. Seen in Chromium: GitHub came back at about 126 s; main
recovered Contributors and Activity at 181.7 s, the offline work stack had sent nothing 80 s later.
A reload, a Retry, or a browser online event recovers it.

Likely fix: name the wait as a hold, retry_at the later of the failure's backoff and next_probe_at, no
time for manual offline, and put it in the ETag tokens of Activity and Releases. Overlaps mb-ggdp
(recovery after offline), so whoever does that one should take this with it.
