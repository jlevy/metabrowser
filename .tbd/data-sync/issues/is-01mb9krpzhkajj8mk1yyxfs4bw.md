---
type: is
id: is-01mb9krpzhkajj8mk1yyxfs4bw
title: Disable code-analysis (fdu) plugin by default while in progress
kind: task
status: open
priority: 2
version: 1
spec_path: docs/project/specs/active/plan-2027-01-01-unified-text-width-measure.md
labels: []
dependencies: []
parent_id: is-01mb9dv7q9ecbdxf4t65n6evfj
created_at: 2027-01-01T21:51:17.996Z
updated_at: 2027-01-01T21:51:17.996Z
---
Disable the built-in code-analysis (fdu) plugin by default via a simple in-code flag (CODE_ANALYSIS_ENABLED = False in fdu_status.py, no new env vars) so plugin_availability() returns PluginAvailability(enabled=False, doctor_state='info', summary='Disabled while in progress'), keeping all code and tests intact until the upcoming code-analysis PR stack lands.
