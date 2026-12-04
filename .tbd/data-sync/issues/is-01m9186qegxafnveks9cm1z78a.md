---
type: is
id: is-01m9186qegxafnveks9cm1z78a
title: Rebuild and restart the native development preview for the latest reviewed changes
kind: task
status: in_progress
priority: 2
version: 3
delegate: codex@spud10
labels: []
dependencies: []
hold: null
hold_until: null
created_at: 2026-12-04T19:23:55.215Z
updated_at: 2026-12-04T19:31:35.393Z
started_at: 2026-12-04T19:31:34.252Z
---
Once the requested changes are ready for review, rebuild the development app and its exact matching metab runtime. Quit normally to preserve saved windows, restart the app and its supervised servers, verify installed bundle/source/runtime identity, and check a representative page in the reopened preview. Keep published release acceptance separate.

## Notes

Resolved the running app and its two supervised processes to an old development checkout, 7d342d7. The saved environment-sourced runtime takes priority at startup, so a new app launch alone would reuse it. Prepare all reviewed changes together, verify the matching new executable and bundle, quit normally, update the runtime selection, and confirm saved sessions return on new processes.
