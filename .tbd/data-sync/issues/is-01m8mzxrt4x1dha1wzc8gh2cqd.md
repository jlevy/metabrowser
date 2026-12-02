---
type: is
id: is-01m8mzxrt4x1dha1wzc8gh2cqd
title: Make native YAML parsing a safe package default
kind: task
status: in_progress
priority: 2
version: 3
spec_path: docs/project/specs/active/plan-2026-11-26-softschema-collection-tables.md
delegate: codex@spud10.local
labels: []
dependencies: []
parent_id: is-01m8amwjx1z7rpzb8emdknjxk1
hold: null
hold_until: null
created_at: 2026-11-30T01:08:19.869Z
updated_at: 2026-11-30T02:00:26.388Z
started_at: 2026-11-30T01:50:48.072Z
---
The normal Metabrowser package should select native YAML parsing on supported ordinary CPython without breaking the install on free-threaded or other Python builds. Universe People returned 577 rows in 23 seconds with the native parser and 52 seconds with the pure parser on the same machine.

Pinned ruamel.yaml.clib 0.2.15 has no free-threaded wheel. An isolated source build on macOS arm64 CPython 3.14.7t fails in _ruamel_yaml.c on __pyx_vectorcallfunc. Standard dependency environment markers cannot select the regular CPython ABI alone while PEP 780 is draft. An unconditional pin fails before SoftSchema can fall back.

Evaluate upstream ABI-compatible parser packaging and verify the supported Python and platform install matrix, parser semantics, and normal install acceleration on Universe before promoting a package dependency. Keep the supported accelerated uv install path available meanwhile.

## Notes

Astra research completed 2026-11-30. Clean ignored attic/softschema checkout: v0.10.0 and main resolve to 0cc1163fc07d1fcbaed589904ab81f516ba7dcb9; PR81 is 60e1202828ff1d0fa6537633297457a1d09e9eae. Portable parser source unchanged across all three.

Confirmed unmodified clib 0.2.15 compile fails on macOS arm64 CPython 3.14.7t: 49 warnings and four missing __pyx_vectorcallfunc errors. Its generated C comes from Cython 3.0.11 and its wheel config explicitly skips free-threaded builds. PyPI has no t wheels. A scratch-only Cython 3.2.9 regeneration builds successfully with no parser logic changes; importing it enables the GIL. Adding the freethreading_compatible compiler directive retains GIL-off. Prototype passed 319 focused parser/JSON/parity/doctor/collection tests, 12 exhaustive parser tests (forced GIL-off), 50,000 differential inputs with zero divergence, and an eight-thread 24,576-call SoftSchema plus frontmatter-format comparison.

Published clibz 0.3.7 builds and preserves GIL-off but ruamel YAML() does not select it, and both consumer gates reject it. Research-only explicit selection/admission passed the same 50,000-input differential search and concurrency smoke. Its .pyx differs only by the free-threading declaration, but installation compiles from source using Zig; upstream asks not to distribute wheels. Prefer upstream clib regeneration/free-threading support and platform wheel CI over changing consumers to clibz. Need maintained release, wider concurrency/race analysis, full platform/interpreter matrix, frontmatter fixtures/fuzz, and real collection benchmark before making the dependency compulsory. PEP780 remains Draft, so ABI markers are not a current portable workaround.

Durable ignored report, scripts, and logs: attic/softschema-parser-research/REPORT.txt and evidence/. No production edits, commit, push or publication. Keep bead open for implementation and upstream release.
