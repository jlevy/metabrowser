---
type: is
id: is-01m8j5pj7mhje7m3c3q9c30r02
title: Preserve ordinary file API dispatch alongside qualified paths
kind: bug
status: closed
priority: 2
version: 3
spec_path: docs/project/specs/done/plan-2026-12-24-navigation-history-stack-and-macos-polish.md
labels: []
dependencies: []
parent_id: is-01m8hsk0bzwxtsfvqgkar9p35w
created_at: 2026-11-28T22:51:31.954Z
updated_at: 2026-12-25T01:49:28.183Z
closed_at: 2026-11-29T05:04:12.623Z
close_reason: "Verified on #940 at 0bf6150b. Independent follow-up I, posted tbd dispositions, exact Linux CI and macOS CI passed."
resolution: null
duplicate_of: null
---
Qualified file read collided with the original view parameter and changed plain file dispatch. Restore the normal API through middleware translation.
