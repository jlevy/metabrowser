---
type: is
id: is-01mb1gn38hah3b247k8deewv6m
title: Evaluate issue_route.py full_read_overdue catalog-vouch parity with ServedPull (mb-kuna)
kind: task
status: open
priority: 3
version: 1
labels: []
dependencies: []
created_at: 2026-12-29T18:22:58.320Z
updated_at: 2026-12-29T18:22:58.320Z
---
In src/metabrowser/builtin_plugins/github/issue_route.py:698, automatic issue-refresh checks 'kept.full_read_overdue(now) and freshness.verdict != "current"', skipping periodic FULL_REFRESH_S full reads whenever the Issues catalog vouches. By contrast, ServedPull.automatic_due (served_pull.py, mb-kuna) runs periodic FULL_REFRESH_S full reads even when catalog-vouched (gated by _full_attempt and BACKGROUND_FLOOR) so comment edits, reactions, and minimized state still surface on open pages. Decide whether Issues should match ServedPull or keep catalog-vouched suppression documented explicitly.
