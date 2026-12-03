---
type: is
id: is-01m0w0k1ssnxxzvz9qrnqdg2rt
title: "PR #74 scope audit S5: replace generic diagnostics map and delete unused metadata query"
kind: task
status: closed
priority: 1
version: 3
spec_path: docs/project/specs/archive/plan-2026-08-23-inventory-provider-refactor-and-fdu-adoption.md
labels:
  - pr74-review
dependencies: []
parent_id: is-01m0w0bedsm82j3dxvv3148s7c
created_at: 2026-08-25T08:29:03.671Z
updated_at: 2026-12-03T08:07:51.283Z
closed_at: 2026-08-25T09:57:00.987Z
close_reason: "Completed in 0577bb125c4a607719befa3f213362f5522d5724. Exact-head make format, make lint-check, two make verify runs, pre-commit, pre-push, and all five GitHub checks pass. Full issue-comment, formal-review, inline-comment, and review-thread sweep is clean. Per-finding disposition: https://github.com/jlevy/metabrowser/pull/74#issuecomment-5408540376"
resolution: null
duplicate_of: null
---
The sealed query algebra currently has an arbitrary DiagnosticsProjection.counters mapping, despite the no-generic-escape-hatch rule, while MetadataQuery/MetadataProjection have no production consumer and duplicate provider identity. Replace diagnostics with one frozen, constant-size typed payload containing the actually consumed identity, index counts, watcher summary, read count, and cumulative WorkCounters; delete the unused metadata kind and duplicate/unconsumed diagnostic fields; update routes, conformance registry, architecture, and FDU handoff.
