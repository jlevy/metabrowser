---
type: is
id: is-01m8j6e58v78yc102fm4fqw6vr
title: Check path existence without building a second file preview
kind: bug
status: closed
priority: 2
version: 3
spec_path: docs/project/specs/done/plan-2026-12-24-navigation-history-stack-and-macos-polish.md
labels: []
dependencies: []
parent_id: is-01m8hsk0z0medz8myn1ftjdyyx
created_at: 2026-11-28T23:04:25.103Z
updated_at: 2026-12-25T01:49:45.077Z
closed_at: 2026-11-29T05:44:03.389Z
close_reason: "Resolved in #941 through 68b86833. Astra verified the exact final head in review L, and Linux and macOS CI passed. The guided reviews and disposition replies are published."
resolution: null
duplicate_of: null
---
Follow-up review of #941 found the source chooser renders and transfers a complete file preview to learn only whether the target path exists. Probe qualified path metadata instead.
