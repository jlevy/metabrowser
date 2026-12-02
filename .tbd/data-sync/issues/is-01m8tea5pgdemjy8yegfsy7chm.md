---
type: is
id: is-01m8tea5pgdemjy8yegfsy7chm
title: "Plan: the demo video as a release artifact and the README's lead"
kind: task
status: in_progress
priority: 2
version: 7
spec_path: docs/project/specs/active/plan-2026-12-01-readme-demo-video-release-artifact.md
delegate: claude-code@spud10.local
labels: []
dependencies: []
parent_id: is-01m8q4gntff7xgxwf2wddarzpg
hold: null
hold_until: null
created_at: 2026-12-02T03:55:58.543Z
updated_at: 2026-12-02T19:14:20.477Z
started_at: 2026-12-02T03:56:02.316Z
---
Spec under docs/project/specs/active/ for making the gui-demo quick video a release artifact (MP4 declared by digest, attached to a draft release) and embedding it at the top of README.md in place of images/screenshot-files.jpg, modelled on fdu's make release-demo. Deliverable: a draft plan PR; it waits for the implementation before merging.

## Notes

Draft plan PR: https://github.com/jlevy/metabrowser/pull/1011. Phase 1, the publish path, stacked on it (GitHub stack #1013): https://github.com/jlevy/metabrowser/pull/1012. Both carry guided reviews; #1012 carries the stack guide.

Decided 2026-12-02 by the user: the most modern format at the highest sensible frame rate. The README embeds a <picture>: a still PNG first under prefers-reduced-motion (first frame, 0.48 MB), then an animated WebP at the capture's 60 fps, q90 (9.5 MB, attic/gui-demo/quick-macos-frame.60fps-q90.webp), then the 50 fps GIF (15.4 MB) as fallback. The MP4 (11.8 MB) is linked on its own line below, not around the picture. All four go on the CLI's published v0.15.0. The take was filmed after v0.15.0 at 1cdb439fe; it passed verify's nine checks and a by-hand public-hygiene run. Chromium shows WebP/GIF served as octet-stream/attachment; Safari check handed to the user (local test page). PyPI's camo refuses octet-stream images: open question 5. The user asked that these defaults and a verified GitHub embedding guide live in vidtk's self-documenting CLI, with the skill wrapping it; relayed to the vidtk session.

Not yet done: Safari; then, with the user's own yes, delete the test upload's 50 fps metabrowser-demo.webp from v0.15.0 and run make release-demo with all four files; then a PR committing the declaration and README embed.
