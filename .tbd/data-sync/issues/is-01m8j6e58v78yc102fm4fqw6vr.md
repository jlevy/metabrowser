---
type: is
id: is-01m8j6e58v78yc102fm4fqw6vr
title: Check path existence without building a second file preview
kind: bug
status: open
priority: 2
version: 1
spec_path: docs/project/specs/active/plan-2026-11-28-shared-navigation-history.md
labels: []
dependencies: []
parent_id: is-01m8hsk0z0medz8myn1ftjdyyx
created_at: 2026-11-28T23:04:25.103Z
updated_at: 2026-11-28T23:04:25.103Z
---
Follow-up review of #941 found the source chooser renders and transfers a complete file preview to learn only whether the target path exists. Probe qualified path metadata instead.
