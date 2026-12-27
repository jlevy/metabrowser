---
type: is
id: is-01m9wr9jdv8nae6yggnt76hhnj
title: Speed up local pre-push and lint-check (path-aware gate, xdist deadlock fix, stamp-gated install, parallel parity/hygiene)
kind: task
status: closed
priority: 2
version: 5
spec_path: docs/project/specs/archive/plan-2026-11-16-fast-ci.md
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1123
    at: 2026-12-15T15:38:09.269Z
delegate: antigravity-99fbd0bc@spud10.local
labels: []
dependencies: []
parent_id: is-01m7wysgm9rg3fdch55nst1wrn
hold: null
hold_until: null
review: null
created_at: 2026-12-15T11:44:35.258Z
updated_at: 2026-12-27T15:55:33.066Z
started_at: 2026-12-15T11:46:25.930Z
closed_at: 2026-12-15T15:47:43.206Z
close_reason: "Merged PR #1123 (a4b7cacdcde6364fee5b86190b80f74ea730322d): path-aware pre-push gate, stamp-gated install, --max-worker-restart=0, PYTEST_WORKERS=4, local GOLDEN_JOBS cap, narrowed pytest collection, parallel check_parity/lint-check, and optimized public_hygiene/check_goldens."
resolution: null
duplicate_of: null
---
Eliminate 35-42 min pushes and pytest-xdist 3.8.0 loadscope infinite hangs: add --max-worker-restart=0 and cap default local PYTEST_WORKERS, stamp-gate install prerequisite, parallelize check_parity (fixing mb-8kpf), optimize public_hygiene and check_goldens, run fast lint checks concurrently with basedpyright, narrow pytest collection in pyproject.toml, and add path-aware devtools/pre_push.py invoked by lefthook.yml.
