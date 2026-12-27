---
type: is
id: is-01m7kp7rwg98164mggx64spn2j
title: Fallback measurement harness and per-kind native CI report (R17, R29)
kind: task
status: closed
priority: 2
version: 3
spec_path: docs/project/specs/archive/plan-2026-08-23-inventory-provider-refactor-and-fdu-adoption.md
labels: []
dependencies: []
parent_id: is-01m0r8xt95921dabcddjjm7csf
review: null
created_at: 2026-11-17T02:44:05.648Z
updated_at: 2026-12-27T15:40:37.939Z
closed_at: 2026-12-27T15:40:37.939Z
close_reason: "Superseded by rebuild epic mb-14ro (plan-2026-12-01-swappable-inventory-backend-on-fdu.md) and upstream jlevy/fdu #223/#228; independent Python/host/browser defects reparented to mb-8127."
resolution: null
duplicate_of: null
---
Keep the fallback composite outside src/ as a maintained harness injected at the composition root; register fdu in bench_serving with wheel attestation; CI reports per query kind whether fdu answered natively. See docs/project/research/research-2026-11-17-fdu-backend-revisited.md, D12.
