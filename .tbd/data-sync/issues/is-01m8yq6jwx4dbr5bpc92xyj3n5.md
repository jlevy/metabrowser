---
type: is
id: is-01m8yq6jwx4dbr5bpc92xyj3n5
title: Read the actual raw-profile Chrome origin and preserve it across trust changes
kind: bug
status: closed
priority: 1
version: 4
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1054
    at: 2026-12-03T19:58:15.834Z
delegate: codex@spud10
labels: []
dependencies: []
parent_id: is-01m8yn8wv95bhtc0414n5ba9wa
hold: null
hold_until: null
review: null
created_at: 2026-12-03T19:48:15.900Z
updated_at: 2026-12-03T19:58:15.835Z
started_at: 2026-12-03T19:48:31.919Z
closed_at: 2026-12-03T19:54:51.371Z
close_reason: "Fixed locally in 40e163f5ad64224cab0d11292a1a2fdf5f344fe9: read first actual server origin, require same origin on untrusted restart, and hold requested port occupied in the existing Chrome regression. Exact Chrome plus CI planner/verdict/shard checks: 115 passed. Disposable restart-collision negative control confirms explicit origin-drift failure. Product runtime and security payload/assertions unchanged; parent owns #1054 publication and hosted CI."
resolution: null
duplicate_of: null
---
Main CI run 47184454168 Chrome 3.13 shard 5/5 announced a normal Serving origin on port 44200 but tests/dom/raw-profile-cache-chrome.mjs waited for its earlier probed port. The beacon and Chrome bind before CLI, and CLI correctly scans past occupied ports. Parse the first actual origin, reuse that exact port for the untrusted restart, reject an origin change, and hold the requested port occupied in the existing Chrome regression while retaining the trust/cache payload and assertions.
