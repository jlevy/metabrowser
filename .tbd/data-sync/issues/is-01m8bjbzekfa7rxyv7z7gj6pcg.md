---
type: is
id: is-01m8bjbzekfa7rxyv7z7gj6pcg
title: "Live updates: fall back to polling when FSEvents delivers nothing"
kind: bug
status: in_progress
priority: 1
version: 6
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/951
    at: 2026-11-28T23:44:35.076Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/46210553626
    at: 2026-11-29T01:28:32.732Z
delegate: codex@spud10.local
labels: []
dependencies: []
hold: null
hold_until: null
created_at: 2026-11-26T09:18:15.495Z
updated_at: 2026-11-29T01:28:32.733Z
started_at: 2026-11-28T18:12:47.186Z
---
Found under mb-em6e (#878): on the owner's Mac FSEvents delivers no file events (watchfiles.awatch saw none in 30 s; polling saw writes in 1-2 s; fseventsd at 4,654 CPU minutes over 8 days), so metab's watcher reports running in native mode while no live update ever arrives. Detect a native watcher that delivers nothing (e.g. a canary write it never sees) and fall back to polling, and surface it in metab's status.

## Notes

A fresh raw watcher control after the app restart reproduced the external APFS problem on a disposable directory. Native delivery reported no event in four seconds. Polling with a 500 ms interval reported the same normal file creation in 0.484 s. Existing architecture should account for a stalled native watch on roots the app never writes to.

The established polling opt-in landed in PR #951 at exact head dea078292e683e217808862b421276a78d43f993, merged as bebf84608ba123ad29b7f2fb5433cd26c1c062b9. Independent senior Review A (https://github.com/jlevy/metabrowser/pull/951#pullrequestreview-6100614948) and exact-head CI 46203038793 passed. The direct merge followed completed-success current main 46209616257 at e3e7da8da55ff4243938c437734f308bf4359ee7. Exact postmerge main CI 46210553626 completed success on attempt 1, with all 47 applicable checks and all 20 Chrome shards on four supported interpreters. Explicit watcher selection and immutable Git revisions keep their existing behavior. Automatic detection of stalled native notifications and fallback remain open in this bead; its status and existing measurement evidence are preserved.
