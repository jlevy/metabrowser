---
type: is
id: is-01maphq3m7gphffd6x7han056c
title: Harden mb.objects cross-projection settlement, pagination recovery, and view handle guards
kind: task
status: open
priority: 2
version: 1
spec_path: docs/project/specs/active/plan-2026-11-14-object-data-model-and-views.md
labels: []
dependencies: []
parent_id: is-01m7f2vek3t6sca32adhd4gq33
created_at: 2026-12-25T12:09:54.051Z
updated_at: 2026-12-25T12:09:54.051Z
---
Structural follow-up from the mb-05s5 race postmortem across mb.objects and sibling folder views: (1) Move github-activity -> updates settlement invalidation into mb.objects (src/metabrowser/static/plugin-sdk-views.js) or add level-triggered binding so views cannot miss pre-settled projections on mount — also closing the gap where Overview's Recent Activity panel (src/metabrowser/builtin_plugins/folder/repo-pulse-panel.js:3209) consumes updates while idle preload warms github-activity (repo-pulse-panel.js:2852) without triggering an updates refresh; (2) Absorb one-shot 409 updates_stale page-2 recovery under one runToken inside the updates projection refreshOrPage() (plugin-sdk-views.js:8136) or return a typed discriminated outcome from refresh() so callers never infer supersession vs restart from undefined / generation heuristics; (3) Capture handle identity (const handle = baseDirHandle) in src/metabrowser/builtin_plugins/folder/contributors-view.js:loadNextPage() so a filter/sort switch mid-pagination cannot let an older finally block clobber loadingMore.
