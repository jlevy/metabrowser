---
type: is
id: is-01m7kp7rgntx2bzfsp2836gyw9
title: Thin fdu adapter with factory entry, flag, and extra (R10, R11, R14)
kind: feature
status: closed
priority: 1
version: 11
spec_path: docs/project/specs/archive/plan-2026-08-23-inventory-provider-refactor-and-fdu-adoption.md
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/985
    at: 2026-11-30T15:58:18.105Z
delegate: claude-code@vm
labels: []
dependencies:
  - type: blocks
    target: is-01m7kp7rwg98164mggx64spn2j
  - type: blocks
    target: is-01m7kp7s7mp21yntm16hx21cv6
parent_id: is-01m0r8xt95921dabcddjjm7csf
hold: null
hold_until: null
review: null
created_at: 2026-11-17T02:44:05.269Z
updated_at: 2026-12-27T15:40:37.888Z
started_at: 2026-11-30T15:58:21.527Z
closed_at: 2026-12-27T15:40:37.888Z
close_reason: "Superseded by rebuild epic mb-14ro (plan-2026-12-01-swappable-inventory-backend-on-fdu.md) and upstream jlevy/fdu #223/#228; independent Python/host/browser defects reparented to mb-8127."
resolution: null
duplicate_of: null
---
In one change: providers/fdu_inventory.py answering natively or failing typed per unsupported kind (D12), the fdu factory entry behind the selection surface from mb-d58g (adds only the enum member, a lazy import, and the 'known but not installed' typed error), the metabrowser[fdu] extra with exact pin, environment marker, and supply-chain review, and a Linux CI job running conformance, product suites and the digest differential. Moved-version route handling is done by mb-e19z (#520). Blocked upstream (2026-11-30 review): fdu refuses Metabrowser's schema-5 registry (F1), observed open fails with EACCES on any unreadable directory, and the open-time group mb-xd56. See docs/project/research/research-2026-11-17-fdu-backend-revisited.md, The Production Adapter, and docs/project/reviews/review-2026-11-30-fdu-integration.md.

## Notes

Deferred to the next release (user, 2026-11-18): the fdu-independent groundwork stack (mb-r75q) merges first on the Python provider; this adapter, its factory entry, the experimental --inventory-provider flag and the metabrowser[fdu] extra are the switchover and land in the next release, still blocked on fdu's open-time group (mb-xd56).
