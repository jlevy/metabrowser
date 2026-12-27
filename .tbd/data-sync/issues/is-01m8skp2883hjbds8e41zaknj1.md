---
type: is
id: is-01m8skp2883hjbds8e41zaknj1
title: Rebuild the swappable inventory backend on fdu from first principles
kind: epic
status: in_progress
priority: 1
version: 11
spec_path: docs/project/specs/active/plan-2026-12-01-swappable-inventory-backend-on-fdu.md
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1003
    at: 2026-12-01T20:27:58.615Z
delegate: claude-code@vm
labels: []
dependencies: []
parent_id: is-01m0r7eg6f4a4xee33ryv8sjfs
child_order_hints:
  - is-01m8skpep7z3e0y8nk1skbdct6
  - is-01m8skpf742kp874gwbn3yf6qf
  - is-01m8skphpjxxj45gs2f44j460f
  - is-01m8skpj7cgn1708rgy6an6djc
  - is-01m8skpjqyjskcaj0bbpbkxse0
  - is-01m7kp7s7mp21yntm16hx21cv6
hold: null
hold_until: null
created_at: 2026-12-01T20:10:36.680Z
updated_at: 2026-12-27T15:40:11.939Z
started_at: 2026-12-01T23:10:54.354Z
---
Rebuild the second inventory provider on fdu after the focused fdu fixes land, per docs/project/specs/active/plan-2026-12-01-swappable-inventory-backend-on-fdu.md. Supersedes the 2026-08-23 plans for everything not yet built and the old fdu-swap stack's 17 pull requests (#498, #501, #502, #503, #507, #508, #518, #519, #520, #975, #976, #981 to #986). Phases: 0 align the contract with fdu's rules on the Python provider (starts now), then vendor fdu at stack #228's merge; 1 a native, opt-in fdu provider gated on fdu's must-land list plus U9, U4, G11, and U3's strict half; 2 close each expected difference as its fdu item ships; 3 decide the default. No compatibility layers and no workarounds for fdu gaps.
