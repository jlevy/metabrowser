---
type: is
id: is-01m901y48afn27hg8hp057smdk
title: Replace the README screenshot with the Vidtk demo
kind: task
status: closed
priority: 2
version: 6
spec_path: docs/project/specs/active/plan-2026-12-01-shared-demo-toolkit.md
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1065
    at: 2026-12-04T08:24:52.333Z
delegate: codex@spud10
labels: []
dependencies: []
parent_id: is-01m8q4gntff7xgxwf2wddarzpg
hold: null
hold_until: null
review: null
created_at: 2026-12-04T08:15:07.528Z
updated_at: 2026-12-27T15:42:12.137Z
started_at: 2026-12-04T08:15:16.503Z
closed_at: 2026-12-04T08:30:48.048Z
close_reason: "README screenshot replaced and linked Vidtk credit added in #1065 at d8825b9f2. All 21 hosted checks passed. Verified GitHub rendering, six scenario checks, four public asset digests, and full MP4 decoding. A fresh release-build recording remains tracked in mb-3fy1."
resolution: null
duplicate_of: null
---
Use the verified Vidtk video in place of the main README screenshot, with a caption linking to jlevy/vidtk. Verify the release assets and check the current Vidtk workflow.

## Notes

The verified Vidtk recording replaces the Quick Start screenshot on #1065 head d8825b9f2. The caption links to jlevy/vidtk. Vidtk 0.2.0 checked all six scenarios, exact README binding, and all four published assets. The MP4 hash was independently verified. Compare with mb-3fy1 for the refreshed recording.
