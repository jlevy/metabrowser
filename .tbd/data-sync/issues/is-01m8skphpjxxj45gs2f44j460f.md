---
type: is
id: is-01m8skphpjxxj45gs2f44j460f
title: "Phase 1: a native, opt-in fdu provider"
kind: feature
status: in_progress
priority: 1
version: 6
spec_path: docs/project/specs/active/plan-2026-12-01-swappable-inventory-backend-on-fdu.md
delegate: claude-code@vm
labels: []
dependencies:
  - type: blocks
    target: is-01m8skpj7cgn1708rgy6an6djc
parent_id: is-01m8skp2883hjbds8e41zaknj1
child_order_hints:
  - is-01m1mv9zmvtf5nnr5kjs16vq6k
  - is-01m1mv9zzrzt294qxymy3bnhfh
hold: null
hold_until: null
created_at: 2026-12-01T20:10:52.498Z
updated_at: 2026-12-01T23:12:37.042Z
started_at: 2026-12-01T23:10:54.343Z
---
Phase 1 of docs/project/specs/active/plan-2026-12-01-swappable-inventory-backend-on-fdu.md. Starts when one fdu release carries exactly fdu's must-land list (plan #223 at 359e9474) plus the four the maintainer added on 2026-12-01: stack #228 through #220 (#219, #220); Q1 to Q9 taken, #230 stating Q7 and Q8; the public-types step (fdu-o7xt, #242); pinned reports (fdu-p7q1); G12 (fdu-q4qg); U1, U2, U6 (fdu-2lvx, fdu-ab6j, fdu-uan9); G9 (#235, fdu-lzxo); G1 (fdu-x510), bounded and impact-only polls (fdu-bxrr), G2 (fdu-toux), G7 (#232), G8 (#233); G19 and G20 (fdu-61o0); G16 (fdu-0gyj) and U8 (fdu-faqv); G35 (#231); added: U9 (fdu-ciw9), U4 (fdu-dkrn), G11 (fdu-u5x5), U3's strict half (fdu-15ie). Steps: 1.1 the fdu extra (uv.lock, uv.toml exclude-newer-package entry, Audited First-Party Exceptions row, vendor/fdu to the release tag); 1.2 the handle, with a failed root answering 503 inventory_unavailable (holds mb-6o0l's question); 1.3 resume by position (U9) for both providers, removing the host's assembly restart; 1.4 the report kinds; 1.5 conformance, goldens, and route tests under fdu with a per-command differences list; 1.6 engine doc and benchmark (records the reread cost, closing mb-l2eh).
