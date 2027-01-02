---
type: is
id: is-01mbaphjqxc9s69b6xzp39pbsb
title: "Layer 5: fail-closed DirLock trust registry and guardian-supervised loopback sidecar lifecycle"
kind: task
status: open
priority: 1
version: 2
spec_path: docs/project/specs/active/plan-2027-01-01-plugin-backend-protocol.md
labels: []
dependencies:
  - type: blocks
    target: is-01mbaphn3z2vrxv6r01kb40j03
parent_id: is-01mbaf85dfpvyevd21dbf0tvxt
created_at: 2027-01-02T07:59:04.443Z
updated_at: 2027-01-02T07:59:06.862Z
---
Implement src/metabrowser/backends/registry.py (DirLock read-modify-write, fail-closed on damage, clone token under .git/, revocation broadcast, pre-restart re-check) and src/metabrowser/backends/supervisor.py (generalized darwin_group.py session guardian on macOS, Linux PR_SET_PDEATHSIG + process-group teardown, --ready-file + env bearer token, redacted stderr ring buffer, stale-descriptor sweep).
