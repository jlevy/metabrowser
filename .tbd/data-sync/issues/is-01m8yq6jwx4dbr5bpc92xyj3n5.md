---
type: is
id: is-01m8yq6jwx4dbr5bpc92xyj3n5
title: Read the actual raw-profile Chrome origin and preserve it across trust changes
kind: bug
status: in_progress
priority: 1
version: 2
delegate: codex@spud10
labels: []
dependencies: []
parent_id: is-01m8yn8wv95bhtc0414n5ba9wa
hold: null
hold_until: null
created_at: 2026-12-03T19:48:15.900Z
updated_at: 2026-12-03T19:48:31.920Z
started_at: 2026-12-03T19:48:31.919Z
---
Main CI run 47184454168 Chrome 3.13 shard 5/5 announced a normal Serving origin on port 44200 but tests/dom/raw-profile-cache-chrome.mjs waited for its earlier probed port. The beacon and Chrome bind before CLI, and CLI correctly scans past occupied ports. Parse the first actual origin, reuse that exact port for the untrusted restart, reject an origin change, and hold the requested port occupied in the existing Chrome regression while retaining the trust/cache payload and assertions.
