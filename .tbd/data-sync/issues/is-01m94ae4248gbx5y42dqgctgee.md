---
type: is
id: is-01m94ae4248gbx5y42dqgctgee
title: Use case 2 breathing placeholders for generic shell previews
kind: bug
status: in_progress
priority: 1
version: 4
spec_path: docs/design-system.md
delegate: codex@spud10.local
labels: []
dependencies: []
parent_id: is-01m93pj93vcgq2fyhr2k48afr4
hold: null
hold_until: null
created_at: 2026-12-06T00:00:37.954Z
updated_at: 2026-12-06T18:03:36.199Z
started_at: 2026-12-06T00:00:55.900Z
---
Follow up to PR #1106 at 8fbdd8a4cbffd2ea3fee99b115cfe1417bb034c7: replace the generic server preview spinner and browser empty/error selection fallback with shared case 2 breathing placeholders. Preserve ready-content replacement, prior-preview retention, aria, existing timings, Files scan spinner and the eager asset cap. Scope: server/browser generic shell preview path, focused tests, Loading Chrome paragraph, release fragment. Implement in an isolated worktree; coordinate full verification and publication with parent agent.

## Notes

Pre-SDK preview, Git landing, and Pulls landing share the existing breathing shape. Initial exact focused checks and lifecycle golden passed, startup script cap unchanged and 89 bytes of headroom on the measured revision. The separate runtime Git commit selection fallback at static/git-panel.js:3244 remains in the shell migration inventory.

Staged author validation: 164 focused tests and the exact lifecycle golden (3 commands) passed; format, browser types, Biome, Ruff, changelog and hygiene passed. 225702 startup bytes, 89 below unchanged cap. Astra verified the production delta and no functional blocker. Documentation now limits the preview claim to a selected file or folder and cold Commits/Pulls navigation. Remaining Files bootstrap spinner in server.py and runtime commit selection fallback stay with the existing shell inventory. Held for separate delivery; final staged patch SHA dedc05967f2ffa93bb34108a30fdd20dc1667aa48a1e73adea9b9fd3f9faf644.
