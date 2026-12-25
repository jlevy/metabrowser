---
type: is
id: is-01mapwy86vey1h01vmqcnrehgn
title: "Decision (tentative): cache format isolation choices T1 to T10"
kind: task
status: open
priority: 2
version: 1
labels: []
dependencies: []
parent_id: is-01mappvhtynwrbzqhjn1kw2nwr
created_at: 2026-12-25T15:26:02.459Z
updated_at: 2026-12-25T15:26:02.459Z
---
For the maintainer to review; the implementation follows each recommendation until then. See Tentative Decisions in docs/project/specs/active/plan-2026-12-25-cache-format-isolation-and-seamless-refetch.md: T1 what the format id covers; T2 id computed at run time; T3 seed the catalog first, blobs before the first keyed release; T4 30-day retention by age; T5 legacy store removed only on request; T6 cache command names; T7 bound of three damage replacements; T8 read-only caches; T9 seed only on list reads and writes; T10 leave store-side banks alone.
