---
type: is
id: is-01m8tea5pgdemjy8yegfsy7chm
title: "Plan: the demo video as a release artifact and the README's lead"
kind: task
status: in_progress
priority: 2
version: 6
spec_path: docs/project/specs/active/plan-2026-12-01-readme-demo-video-release-artifact.md
delegate: claude-code@spud10.local
labels: []
dependencies: []
parent_id: is-01m8q4gntff7xgxwf2wddarzpg
hold: null
hold_until: null
created_at: 2026-12-02T03:55:58.543Z
updated_at: 2026-12-02T07:10:56.769Z
started_at: 2026-12-02T03:56:02.316Z
---
Spec under docs/project/specs/active/ for making the gui-demo quick video a release artifact (MP4 declared by digest, attached to a draft release) and embedding it at the top of README.md in place of images/screenshot-files.jpg, modelled on fdu's make release-demo. Deliverable: a draft plan PR; it waits for the implementation before merging.

## Notes

Draft plan PR: https://github.com/jlevy/metabrowser/pull/1011. Phase 1, the publish path, stacked on it (GitHub stack #1013): https://github.com/jlevy/metabrowser/pull/1012. Both carry guided reviews; #1012 carries the stack guide; all read ready.

Decided 2026-12-02: the README embeds a <picture> of an animated WebP (q90, 8.4 MB) with the 50 fps GIF (15.4 MB) as fallback, linked to the MP4 (11.8 MB), all three on the CLI's published v0.15.0 (no macos-v release exists). The take was filmed after v0.15.0 at 1cdb439fe; it passed verify's nine checks and a by-hand public-hygiene run over its 79 text fields. Chromium shows the WebP served as octet-stream/attachment; Safari unchecked. Graduation dropped for vidtk (#1014).

Not yet done: the upload to v0.15.0 (waits for the user's own yes in this session), then a PR committing the declaration and README embed.
