---
type: is
id: is-01mbaphhdkahkd3h1nhq45fwkt
title: "Layer 5: passive discovery, canonical launch_digest separating exec_cwd from root, and exact entry-point invocation"
kind: task
status: closed
priority: 1
version: 3
spec_path: docs/project/specs/active/plan-2027-01-01-plugin-backend-protocol.md
labels: []
dependencies:
  - type: blocks
    target: is-01mbaphjqxc9s69b6xzp39pbsb
parent_id: is-01mbaf85dfpvyevd21dbf0tvxt
review: null
created_at: 2027-01-02T07:59:03.089Z
updated_at: 2027-01-02T18:07:34.078Z
closed_at: 2027-01-02T18:07:34.078Z
close_reason: "Implemented and verified in PR #1480 (Layer 5 of Stack #1482, Linux and macOS CI green)."
resolution: null
duplicate_of: null
---
Implement src/metabrowser/backends/discovery.py: bounded import-free scanner for .metabrowser/backends.toml and .venv dist-info entry_points.txt (metabrowser.backends), canonical launch_digest separating exec_cwd from --root <served_root>, Python -P -c importlib callable invocation, and linked-worktree conflicting-provider / env_passthrough-edit tests.
