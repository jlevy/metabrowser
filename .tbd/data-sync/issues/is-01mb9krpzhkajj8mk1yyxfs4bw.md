---
type: is
id: is-01mb9krpzhkajj8mk1yyxfs4bw
title: Disable code-analysis (fdu) plugin by default while in progress
kind: task
status: closed
priority: 2
version: 2
spec_path: docs/project/specs/active/plan-2027-01-01-unified-text-width-measure.md
labels: []
dependencies: []
parent_id: is-01mb9dv7q9ecbdxf4t65n6evfj
review: null
created_at: 2027-01-01T21:51:17.996Z
updated_at: 2027-01-01T23:30:02.947Z
closed_at: 2027-01-01T23:30:02.947Z
close_reason: "Merged PR #1427 to main (26/26 CI green)"
resolution: null
duplicate_of: null
---
Disable the built-in code-analysis (fdu) plugin by default via a simple in-code flag (CODE_ANALYSIS_ENABLED = False in fdu_status.py, no new env vars) so plugin_availability() returns PluginAvailability(enabled=False, doctor_state='info', summary='Disabled while in progress'), keeping all code and tests intact until the upcoming code-analysis PR stack lands.
