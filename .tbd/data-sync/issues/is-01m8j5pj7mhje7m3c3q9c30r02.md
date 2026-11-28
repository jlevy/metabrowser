---
type: is
id: is-01m8j5pj7mhje7m3c3q9c30r02
title: Preserve ordinary file API dispatch alongside qualified paths
kind: bug
status: open
priority: 2
version: 1
spec_path: docs/project/specs/active/plan-2026-11-28-shared-navigation-history.md
labels: []
dependencies: []
parent_id: is-01m8hsk0bzwxtsfvqgkar9p35w
created_at: 2026-11-28T22:51:31.954Z
updated_at: 2026-11-28T22:51:31.954Z
---
Qualified file read collided with the original view parameter and changed plain file dispatch. Restore the normal API through middleware translation.
