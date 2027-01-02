---
type: is
id: is-01mbaphn3z2vrxv6r01kb40j03
title: "Layer 5: metab backends list|enable|disable|revoke|add|remove, loopback-only toggle routes, doctor mb-eazg, and macOS contract"
kind: task
status: closed
priority: 1
version: 3
spec_path: docs/project/specs/active/plan-2027-01-01-plugin-backend-protocol.md
labels: []
dependencies:
  - type: blocks
    target: is-01mbaphq9dmn037f67a5vrbjng
parent_id: is-01mbaf85dfpvyevd21dbf0tvxt
review: null
created_at: 2027-01-02T07:59:06.862Z
updated_at: 2027-01-02T18:07:34.095Z
closed_at: 2027-01-02T18:07:34.095Z
close_reason: "Implemented and verified in PR #1480 (Layer 5 of Stack #1482, Linux and macOS CI green)."
resolution: null
duplicate_of: null
---
Add CLI management commands, loopback-only POST /api/backends/{id}/{enable,disable,restart} (403 on undecided/changed/non-loopback), close mb-eazg in cli/doctor.py, wire apps/macos/metab-contract.toml + ShellCore contract tests, and update Parity Registry + goldens.
