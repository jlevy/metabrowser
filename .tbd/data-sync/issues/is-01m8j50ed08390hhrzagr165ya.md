---
type: is
id: is-01m8j50ed08390hhrzagr165ya
title: Share the existing PDF render and sandbox probe child lifecycle
kind: task
status: in_progress
priority: 1
version: 2
spec_path: docs/project/specs/active/plan-2026-11-12-plugin-sources.md
labels: []
dependencies: []
parent_id: is-01m78ftefp9ks9100ebsm7sm29
created_at: 2026-11-28T22:39:27.132Z
updated_at: 2026-11-28T22:40:50.811Z
---
Extract the existing POSIX pipe session launch and cleanup from the PDF render and real sandbox probe. Preserve PDF policy, limits, deadlines, and fail-closed behavior. No foreign plugin code or policy migration is included.
