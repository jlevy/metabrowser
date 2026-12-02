---
type: is
id: is-01m8tea5pgdemjy8yegfsy7chm
title: "Plan: the demo video as a release artifact and the README's lead"
kind: task
status: in_progress
priority: 2
version: 5
spec_path: docs/project/specs/active/plan-2026-12-01-readme-demo-video-release-artifact.md
delegate: claude-code@spud10.local
labels: []
dependencies: []
parent_id: is-01m8q4gntff7xgxwf2wddarzpg
hold: null
hold_until: null
created_at: 2026-12-02T03:55:58.543Z
updated_at: 2026-12-02T06:56:45.567Z
started_at: 2026-12-02T03:56:02.316Z
---
Spec under docs/project/specs/active/ for making the gui-demo quick video a release artifact (MP4 declared by digest, attached to a draft release) and embedding it at the top of README.md in place of images/screenshot-files.jpg, modelled on fdu's make release-demo. Deliverable: a draft plan PR; it waits for the implementation before merging.

## Notes

Draft plan PR: https://github.com/jlevy/metabrowser/pull/1011 (waits for the implementation before merging).

Phase 1, the publish path, stacked on it (GitHub stack #1013): https://github.com/jlevy/metabrowser/pull/1012. The README image (GIF or WebP, format under research) and the MP4 are hosted only on a release; the tree holds images/metabrowser-demo.json (name, size, sha256 per asset). make release-demo attaches to a draft or published release by tag (never clobbers); make demo-check (lint) and make demo-check-release (requires a published release) check.

2026-12-01: retargeted at the maintainer's word. Phase 2 = the first recording on the CLI's published v0.15.0 (no macos-v release exists), after the format decision and the owner's yes; Phase 3 = toolkit graduation before any re-record. Nothing uploaded and no release created. #1012 carries its guided review and the stack guide (both ready); #1011's guide waits for its review findings.
