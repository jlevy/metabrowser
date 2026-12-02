---
type: is
id: is-01m8n3w4gcjxh4k96ysc3pjqwp
title: Keep warmed filename search responsive in large repositories
kind: bug
status: closed
priority: 1
version: 4
spec_path: docs/project/specs/active/plan-2026-07-17-scalable-file-search.md
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/974
    at: 2026-11-30T02:35:25.584Z
delegate: codex@spud10.local
labels: []
dependencies: []
parent_id: is-01kxnx9waq2h69ey9kb0mcg5hq
hold: null
hold_until: null
created_at: 2026-11-30T02:17:20.651Z
updated_at: 2026-11-30T02:43:45.176Z
started_at: 2026-11-30T02:17:21.691Z
closed_at: 2026-11-30T02:43:45.174Z
close_reason: "Merged standalone PR #974 as 11e0d62e319ebd2f96beb71fa8306644b4a55f86 from exact head eb814aadfa994cb75f139696feb97510251e2d1a. Astra senior A and performance B had no findings. Standard PR CI 46341661911 was green and main CI 46338269704 was green before merge. The recurring filename-search loop measures first visible file rows and completed ranking separately. Exact installed-wheel public 50,000-file Chrome run: research- 1,339.4 to 47.5 ms first row, dense a 1,100.3 to 151 ms. Each uses five alternating runs and identical ranks/ranges/counts. Local representative warm 15,023-file UI 610 to 58 ms median. Full hosted verification 46341711262 and post-merge main 46342521553 are monitored separately."
resolution: null
duplicate_of: null
---
A common literal filename query can take multiple seconds to display file matches in a sizable repository while pull request matches arrive quickly. This is filename and path search, not content search. Reproduce separately with a warm and a cold file catalog, then identify the query, catalog readiness, scheduling and result-rendering costs. Preserve fuzzy match ordering, keyboard behavior and late-file/cap semantics while fixing the measured delay. Demonstrate the normal UI and exact production query path with a public large fixture.
