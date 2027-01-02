---
type: is
id: is-01mbaphjqxc9s69b6xzp39pbsb
title: "Layer 5: fail-closed DirLock trust registry and guardian-supervised loopback sidecar lifecycle"
kind: task
status: closed
priority: 1
version: 3
spec_path: docs/project/specs/active/plan-2027-01-01-plugin-backend-protocol.md
labels: []
dependencies:
  - type: blocks
    target: is-01mbaphn3z2vrxv6r01kb40j03
parent_id: is-01mbaf85dfpvyevd21dbf0tvxt
review: null
created_at: 2027-01-02T07:59:04.443Z
updated_at: 2027-01-02T18:07:34.088Z
closed_at: 2027-01-02T18:07:34.088Z
close_reason: "Implemented and verified in PR #1480 (Layer 5 of Stack #1482, Linux and macOS CI green)."
resolution: null
duplicate_of: null
---
Implement src/metabrowser/backends/registry.py (DirLock read-modify-write, fail-closed on damage, clone token under .git/, revocation broadcast, pre-restart re-check) and src/metabrowser/backends/supervisor.py (generalized darwin_group.py session guardian on macOS, Linux PR_SET_PDEATHSIG + process-group teardown, --ready-file + env bearer token, redacted stderr ring buffer, stale-descriptor sweep).
