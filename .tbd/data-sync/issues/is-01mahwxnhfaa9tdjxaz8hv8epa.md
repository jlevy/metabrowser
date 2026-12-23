---
type: is
id: is-01mahwxnhfaa9tdjxaz8hv8epa
title: Make tests/test_notice_style.py self-discover all plugin CSS and .notice use sites
kind: task
status: in_progress
priority: 1
version: 2
spec_path: docs/project/specs/active/plan-2026-12-23-status-errors-and-compatibility-rigor.md
delegate: antigravity-d2790870@spud10.local
labels: []
dependencies: []
parent_id: is-01m87ky2a36j5yg4pf9827xxd6
hold: null
hold_until: null
created_at: 2026-12-23T16:49:31.182Z
updated_at: 2026-12-23T17:09:30.700Z
started_at: 2026-12-23T17:09:30.700Z
---
Fix two blind spots in tests/test_notice_style.py: glob builtin_plugins/**/*.css instead of */styles.css (which missed folder/pulse.css and folder/contributors.css) and auto-discover .notice use-site classes from JS/HTML instead of a stale hand-maintained USE_SITE_CLASSES tuple.
