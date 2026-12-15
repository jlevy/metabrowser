---
type: is
id: is-01m9wr9jdv8nae6yggnt76hhnj
title: Speed up local pre-push and lint-check (path-aware gate, xdist deadlock fix, stamp-gated install, parallel parity/hygiene)
kind: task
status: open
priority: 2
version: 1
spec_path: docs/project/specs/active/plan-2026-11-16-fast-ci.md
labels: []
dependencies: []
parent_id: is-01m7wysgm9rg3fdch55nst1wrn
created_at: 2026-12-15T11:44:35.258Z
updated_at: 2026-12-15T11:44:35.258Z
---
Eliminate 35-42 min pushes and pytest-xdist 3.8.0 loadscope infinite hangs: add --max-worker-restart=0 and cap default local PYTEST_WORKERS, stamp-gate install prerequisite, parallelize check_parity (fixing mb-8kpf), optimize public_hygiene and check_goldens, run fast lint checks concurrently with basedpyright, narrow pytest collection in pyproject.toml, and add path-aware devtools/pre_push.py invoked by lefthook.yml.
