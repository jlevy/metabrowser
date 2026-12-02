---
type: is
id: is-01m8tea5pgdemjy8yegfsy7chm
title: "Plan: the demo video as a release artifact and the README's lead"
kind: task
status: in_progress
priority: 2
version: 4
spec_path: docs/project/specs/active/plan-2026-12-01-readme-demo-video-release-artifact.md
delegate: claude-code@spud10.local
labels: []
dependencies: []
parent_id: is-01m8q4gntff7xgxwf2wddarzpg
hold: null
hold_until: null
created_at: 2026-12-02T03:55:58.543Z
updated_at: 2026-12-02T05:41:15.816Z
started_at: 2026-12-02T03:56:02.316Z
---
Spec under docs/project/specs/active/ for making the gui-demo quick video a release artifact (MP4 declared by digest, attached to a draft release) and embedding it at the top of README.md in place of images/screenshot-files.jpg, modelled on fdu's make release-demo. Deliverable: a draft plan PR; it waits for the implementation before merging.

## Notes

Draft plan PR: https://github.com/jlevy/metabrowser/pull/1011 (waits for the implementation before merging).

Phase 1, the publish path, stacked on it (GitHub stack #1013): https://github.com/jlevy/metabrowser/pull/1012. The README GIF and the MP4 are hosted only on a release; the tree holds images/metabrowser-demo.json (name, size, sha256 per asset). make release-demo attaches to a draft; make demo-check (lint) and make demo-check-release check. Nothing uploaded and no release created: publishing waits for the user. Left: Phase 2 (Safari check, toolkit move, make demo, shared hygiene, Markdown chapter) and Phase 3 (first recording on the first macOS app release).
