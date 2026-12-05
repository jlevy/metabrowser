---
type: is
id: is-01m8cs9cy23e067jm0gtwpeh1n
title: Repair performance documentation and refresh the post-load baseline
kind: task
status: in_progress
priority: 1
version: 11
spec_path: docs/project/specs/active/plan-2026-11-26-post-load-performance.md
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/894
    at: 2026-11-26T21:19:40.445Z
delegate: codex@spud10.local
labels: []
dependencies: []
parent_id: is-01m8cs8jdw8yh0hvdy6449jm9j
hold: null
hold_until: null
created_at: 2026-11-26T20:38:25.472Z
updated_at: 2026-12-05T23:12:55.654Z
started_at: 2026-11-26T20:41:36.385Z
---
Measurement docs and runners are updated. The pinned public corpus produced a valid first-visit Files smoke, golden-backed HTTP results for Git, file, and seeded PR routes, and standalone Chrome rendering samples. The strict paired baseline still needs a quiet host and a stable Pulls convergence check (mb-orxx). See the post-load survey.

## Notes

Executable Pulls admission staged offline, both exact installed-wheel inventories and pinned provider blobs verified. 67 stock browserless checks and 10 focused checks passed. Manifest bef7fd8e3ff999e838d50f0d2f50f05e01ab7d5c57797687f107bfd6b7fe504c. Independent review pending, then a live four-arm wiring feasibility run with observed revision/body/hunk joins. No timing or production implications yet.

An Astra review found V1 could ignore competing foreign or stale replies in the same apparent Pulls journey. V2 8d572079 passed 17 offline tests and refuses all three reproduced false admissions. Pending independent delta review and a single excluded feasibility host with controlled first-origin-warm and warm-server order. Neither version contributes new release timing.

Astra independently verified V2 and all 17 offline checks and exact installed wheels. Reproduced V2 falsely attaching an earlier GET when a same-document GET wait_full_after or POST pull-refresh 200/202 can paint a later revision. The frozen production controller browserless fixture paints core and full from these paths on both published and held. V3 classification/refusal and regression staged, no browser cell. The chosen Changes line remains narrower than byte-for-byte whole served patch proof.

New offline V3 0af92e2f proves one route-family entrance, and catches the three separate V2 stale-revision configurations at waiting GET or POST 200/202. All 21 tests passed. Both installed production controller versions demonstrate the ordinary core-to-full paint, which still deliberately refuses timing admission while material provenance is ambiguous. Independent delta review pending; no hosted/browser measurement.

Independent Astra V3 review reproduced all 13 manifests and 21 tests on Node 24.18.0, confirmed both exact wheels and core/full production render dependency, and confirmed equivalent requests retain IDs while actual competing generations refuse admission. Next unresolved dependency is accepted-generation to actual painted element, still no live trial or claimed timing.
