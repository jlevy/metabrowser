---
type: is
id: is-01m8ywz343abem9yryq260cdnr
title: Publish and verify the first README demo recording
kind: task
status: open
priority: 2
version: 8
spec_path: docs/project/specs/active/plan-2026-12-01-readme-demo-video-release-artifact.md
refs:
  - kind: other
    url: https://docs.github.com/en/code-security/how-tos/secure-your-supply-chain/establish-provenance-and-integrity/prevent-release-changes
    at: 2026-12-03T21:39:09.811Z
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1065
    at: 2026-12-04T08:25:09.285Z
  - kind: other
    url: https://github.com/jlevy/vidtk/releases/tag/v0.2.0
    at: 2026-12-04T08:25:09.286Z
delegate: codex@spud10
labels: []
dependencies: []
parent_id: is-01m8tea5pgdemjy8yegfsy7chm
hold: null
hold_until: null
created_at: 2026-12-03T21:29:01.826Z
updated_at: 2026-12-04T08:25:09.661Z
started_at: 2026-12-03T21:39:05.805Z
---
Phase 2 after stack #1013 lands. Make a fresh public-material take with the pinned vidtk, pass verification, publish the content-addressed set, and verify the embed on GitHub and for the PyPI package description before committing README and the declaration together. Preserve published sets. The recording is independent of CLI release readiness.

## Notes

The native alpha requires repository-wide release immutability (O5), which is currently off. The demo publishing design expects one mutable demos release and rejects an immutable destination. GitHub applies immutability only to future releases. Coordinate creation of the dedicated demos release before O5, or select an immutable-compatible host. Keep the native release security requirement independent of the recording schedule.

The public demo set a4049eccc24d is already live. PR #1065 verifies and embeds that archived recording. The recording shows older installation instructions, so this bead covers a fresh take on the release build. Show the Commits tab, a pull request’s Docs tab, and one representative structured-data view. Give viewers time to read each view. Use the released Vidtk 0.2.0 skill and test the camera and target map before capturing. Watch the exported copy at README display size, verify the content-addressed set, and render the README on GitHub. PyPI’s image proxy rejects the release asset’s content type, so verify the direct MP4 link independently.
