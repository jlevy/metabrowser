---
type: is
id: is-01m8skphpjxxj45gs2f44j460f
title: "Phase 1: a native, opt-in fdu provider"
kind: feature
status: open
priority: 1
version: 11
spec_path: docs/project/specs/active/plan-2026-12-01-swappable-inventory-backend-on-fdu.md
delegate: null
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
updated_at: 2026-12-02T00:31:24.109Z
started_at: 2026-12-01T23:10:54.343Z
---
Phase 1 of docs/project/specs/active/plan-2026-12-01-swappable-inventory-backend-on-fdu.md. Starts when one fdu release carries every item on fdu's Must Land list at plan #223's dab2c3cb, which fdu's Q24 extended with U9, U4's view level, G11, and U3's strict fix at Metabrowser's request (counted once): 1 stack #228 through #220 (#219, #220); 2 Q1 to Q9 taken, #230 stating Q7 and Q8; 3 the public-types step (fdu-o7xt, #242), which brings every layer below it, #234 (G26) among them, since fdu merges the stack through #242, never #235 alone; 4 pinned reports (fdu-p7q1); 5 G12 (fdu-q4qg); 6 U1, U2, U6 (fdu-2lvx, fdu-ab6j, fdu-uan9); 7 G9 (#235, fdu-lzxo); 8 G1 (fdu-x510), bounded and impact-only polls (fdu-bxrr), G2 (fdu-toux), G7 (#232), G8 (#233); 9 G19 and G20 (fdu-61o0); 10 G16 (fdu-0gyj), U8 (fdu-faqv), U3's strict fix (fdu-15ie); 11 G35 (#231); 12 U9 (fdu-ciw9); 13 U4's view level (fdu-dkrn); 14 G11 (fdu-u5x5).
Steps: 1.1 the fdu extra (uv.lock, uv.toml exclude-newer-package entry, Audited First-Party Exceptions row, vendor/fdu to the release tag), and the release review confirms fdu.opened.OpenedIndexPanicError exists; 1.2 the handle, a failed root per the plan's A Failed Root (no phase reported: every read and changes() raise an InventoryContractError, every route answers 503 inventory_unavailable, and the event bus resyncs attached connections when changes() raises; holds mb-6o0l's question); 1.3 resume by position (U9) for both providers, removing the host's assembly restart; 1.4 the report kinds; 1.5 conformance, goldens, and route tests under fdu with a per-command differences list, plus the golden-name half moved from 0.2 (provider selection, [PROVIDER], per-provider pin golden, test_ci_selects_every_provider_but_the_default, from f3b17e199 alone); 1.6 engine doc and benchmark (records the reread cost, closing mb-l2eh). Structural tests include one that the fdu provider's projection count per consumer request equals the contract's count (step 0.5).
