---
type: is
id: is-01m93xdhy99qqj2fadky8w2awg
title: Make corpus mutation tests independent of filesystem timestamp granularity
kind: bug
status: closed
priority: 2
version: 6
spec_path: docs/project/specs/active/plan-2026-11-10-native-macos-app.md
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1107
    at: 2026-12-05T20:20:11.986Z
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1107#pullrequestreview-6205746254
    at: 2026-12-05T20:30:02.302Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/47564622458/job/145814738044
    at: 2026-12-05T20:30:02.306Z
delegate: codex@spud10.local
labels: []
dependencies: []
parent_id: is-01m93n1c9qfmw0bq70wx9548n4
hold: null
hold_until: null
review: null
created_at: 2026-12-05T20:13:07.912Z
updated_at: 2026-12-06T18:07:46.058Z
started_at: 2026-12-05T20:16:26.197Z
closed_at: 2026-12-06T18:07:46.058Z
close_reason: "Merged PR #1107 into main"
resolution: null
duplicate_of: null
---
The unchanged tests/test_performance_loop_gate.py::test_record_rejects_a_stale_profile_and_changed_corpus failed intermittently on HFS+ during local #1106 verification. A same-size 7-byte replacement inside one timestamp tick produced identical st_mtime_ns and the same cheap corpus launch marker. The single case passed on external-backed APFS and hosted CI passed. Make the fixture exercise a guaranteed stat-visible mutation, and document or separately improve the launch marker’s best-effort scope on coarse timestamp filesystems without adding a prelaunch corpus traversal.

## Notes

PR #1107 exact b5bda0b91c3dbe625a3f86618b59ad126b60bc13 is ready for review, unmerged. 459 targeted HFS+ suite checks, both guided-review steps, independent Astra review A, and exact-head hosted ci-ok 47564622458 passed.
