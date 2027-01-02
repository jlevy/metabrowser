---
type: is
id: is-01mbaphf4wjkasztc82fbe07cw
title: "Layer 3: separate loopback admin control listener, metab backends ps|attach|detach|check CLI, and parity goldens"
kind: task
status: closed
priority: 1
version: 4
spec_path: docs/project/specs/active/plan-2027-01-01-plugin-backend-protocol.md
labels: []
dependencies:
  - type: blocks
    target: is-01mbaphgcn0j691f51qfn58gvb
  - type: blocks
    target: is-01mbaphhdkahkd3h1nhq45fwkt
parent_id: is-01mbaf7t3bp11bhmptync6d9mx
review: null
created_at: 2027-01-02T07:59:00.762Z
updated_at: 2027-01-02T18:07:33.246Z
closed_at: 2027-01-02T18:07:33.246Z
close_reason: "Implemented and verified in PR #1478 (Layer 3 of Stack #1482, CI green)."
resolution: null
duplicate_of: null
---
Implement src/metabrowser/backends/control.py (127.0.0.1:0 control listener + 0600 descriptor under 0700 state_directory()/run/), metab backends ps|attach|detach|check, --backend on serve/show/api/check, metab open flag + handoff refusal, Parity Registry, Route Map, Threat Model, and tryscript goldens.
