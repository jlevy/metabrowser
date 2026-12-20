---
type: is
id: is-01ma8vcd5b2535qpfr47w0cngr
title: "Review A A11 (pull request #1134): Add local-folder cache-isolation test for /api/git/pulse and clarify changelog.d placement"
kind: task
status: closed
priority: 3
version: 3
spec_path: docs/project/specs/active/plan-2026-12-14-repository-pulse-and-overview.md
delegate: antigravity-0d950d62@192.168.2.128
labels: []
dependencies: []
parent_id: is-01ma8vc7ehe8fvc8a6w9z25c80
hold: null
hold_until: null
review: null
created_at: 2026-12-20T04:29:27.082Z
updated_at: 2026-12-20T04:47:00.206Z
started_at: 2026-12-20T04:36:49.291Z
closed_at: 2026-12-20T04:47:00.206Z
close_reason: "Fixed in 86bb5e488: added test_local_folder_pulse_never_touches_application_cache in tests/test_git_pulse.py; confirmed phase-level changelog fragment changelog.d/mb-8e71.md intentionally lives on Layer 3 (pull request #1136) and devtools.changelog check passes on Layer 1."
resolution: null
duplicate_of: null
---
Low suggestion. tests/test_git_pulse.py, changelog.d/. Test zero cache touch on local folder; verify changelog placement on stack. (Review: https://github.com/jlevy/metabrowser/pull/1134#pullrequestreview-6428299139)
