---
type: is
id: is-01ma91byhtsp74tr2jvx5287jq
title: Optimize PulseIndex.first_parent_chain memory packing for 100k+ commit pins
kind: task
status: open
priority: 3
version: 1
spec_path: docs/project/specs/active/plan-2026-12-14-repository-pulse-and-overview.md
labels: []
dependencies: []
parent_id: is-01ma7gv78ny3xv6xck40tzbcge
created_at: 2026-12-20T06:14:03.577Z
updated_at: 2026-12-20T06:14:03.577Z
---
Follow-up from PR #1134 Review B suggestion B2: pack first_parent_chain in src/metabrowser/git/pulse.py (currently ~18.7 MB at N=100,000 linear commits vs 1.33 MB for columnar arrays) if serving many concurrent 100k-commit pins.
