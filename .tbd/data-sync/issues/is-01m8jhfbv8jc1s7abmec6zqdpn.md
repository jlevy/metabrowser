---
type: is
id: is-01m8jhfbv8jc1s7abmec6zqdpn
title: Report the validation phase during a cold SoftSchema collection index
kind: bug
status: in_progress
priority: 2
version: 5
spec_path: docs/project/specs/active/plan-2026-11-26-softschema-collection-tables.md
delegate: codex@spud10
labels: []
dependencies: []
parent_id: is-01m8amwhv15ckjw7prckfmmggr
hold: null
hold_until: null
created_at: 2026-11-29T02:17:18.949Z
updated_at: 2026-12-01T00:23:20.771Z
started_at: 2026-11-30T21:32:58.989Z
---
The current path counter has accurate discovery semantics but stays at its final value while SoftSchema reads, binds, and validates records. In an empty external cache on macOS, the default branch of the Universe repository reported 5,472 paths by the two-second poll and remained in indexing until the 50-second poll. It validated 4,971 records across the shared kb root and returned 577 People rows. The previously populated index served the filtered table at the first three-second poll. This was a development CLI check of the unchanged 0.14.0 candidate runtime on the owner host, with other local work running.

Distinguish discovery from record processing and report real progress through the existing shared scan status. Measure each phase on the same collection and include cold and warm runs with and without the supported YAML accelerator. Keep the bounded discovery, schema-root semantics, cancellation, shared status styling, and incremental cache reuse. Use an optional scanner callback only if the current API cannot expose the phase honestly. Cover the state through the CLI/API and give the browser the same phase.

## Notes

Astra reproduced the pinned Git case on cached Universe main a8236792 with SoftSchema 0.11.0. The People route completed with 577 rows after validating 4,971 records and 18 schemas across kb. Its 20.3s wait response was pending, and paths_checked stayed zero even on completion. Pinned tasks omit progress and persist no result across process restarts. Add honest discovery/read progress to the existing route and keep parsing/binding instrumentation coordinated with mb-9qud. Preserve shared indexing per collection root.

Reviewed candidate 3b0a1bd9 and combined runtime 71c5ef90. The live cached Universe People route showed 5,478 paths and its read counter grew from 10 files at the 4-second poll to 4,992 by the 35-second poll. At the 44-second poll it was ready and complete with 577 People rows and 4,971 records, under concurrent host tests. Parser/binding completion remains uninstrumented until mb-9qud. Combined targeted and golden verification passed; standalone full gate is running.

Astra dedicated performance and correctness reviews approved a88d05b91265ca13bc337c884e5343af1153ff2a. The guide clarifies that eviction or restart rebuilds the in-memory index. Fourteen pinned-reader tests and the production DOM session passed. Independent in-memory read-bridge timings overlapped on base and head, and the actual Universe scan exposed progress without introducing another scan.
